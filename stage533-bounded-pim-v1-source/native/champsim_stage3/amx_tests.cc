#include "runner.h"
#include <algorithm>
#include <functional>
#include <iostream>
#include <stdexcept>

namespace pim::ooo {
namespace {
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
Config amx_profile() {
  Config config;
  config.ideal_translation = true;
  config.amx_timing = {{"TDPBF16PS", {17, 4, "amx_compute"}},
                       {"TILEZERO", {3, 2, "amx_control"}},
                       {"TILELOADD", {7, 3, "amx_load"}},
                       {"TILESTORED", {5, 3, "amx_store"}}};
  return config;
}
ooo_model_instr dot(u64 id, int accumulator = 64) {
  auto op = instruction(id, Kind::Alu, {accumulator, 80, 81}, {accumulator});
  op.pim_record->cpu_opcode = "TDPBF16PS";
  op.pim_record->amx_rows = 16;
  op.pim_record->amx_col_bytes = 64;
  op.pim_record->amx_reduction_pairs = 16;
  return op;
}
MemoryConfig hierarchy() {
  MemoryConfig config;
  config.enabled = true;
  config.l1d = {16, 4, 8, 2, 1, 2, 2};
  config.l2 = {32, 4, 16, 4, 1, 2, 2};
  config.llc = {64, 8, 32, 8, 1, 2, 2};
  config.rows = 1024; config.columns = 1024; config.ranks = 1;
  config.bankgroups = config.banks = 4; config.refreshes = 1024;
  config.trp = config.trcd = config.tcas = 4; config.tras = 8;
  return config;
}
void memory_tile(bool write) {
  Workload workload;
  workload.mappings.push_back({0, 0x200000, 0x800000, 21});
  auto op = instruction(1, write ? Kind::Store : Kind::Load, write ? std::vector<int>{64} : std::vector<int>{},
                        write ? std::vector<int>{} : std::vector<int>{64});
  op.pim_record->cpu_opcode = write ? "TILESTORED" : "TILELOADD";
  op.pim_record->amx_rows = 16; op.pim_record->amx_col_bytes = 64;
  for (unsigned row = 0; row < 16; ++row)
    op.pim_record->cpu_operands.push_back({0x200fe0 + row * 4096, 64, write});
  workload.instructions.push_back(op);
  const auto result = simulate(std::move(workload), amx_profile(), {}, {}, hierarchy());
  const auto& record = *result.records.at(0);
  check(record.addresses.size() == 32, "AMX cross-page rows not split individually");
  check(record.data_accesses.size() == 32, "AMX row cache-line traffic collapsed");
  u64 translated_bytes = 0, cache_bytes = 0, last_data = 0;
  for (const auto& access : record.addresses) {
    translated_bytes += access.bytes;
    check(access.bytes == 32 && access.write == write && access.pa == access.va + 0x600000,
          "AMX translated row width/direction/physical address changed");
  }
  for (const auto& access : record.data_accesses) {
    cache_bytes += access.bytes;
    check(access.bytes == 32 && access.write == write && access.completed != NEVER,
          "AMX data path lacks completed full row traffic");
    last_data = std::max(last_data, access.completed);
  }
  check(translated_bytes == 1024 && cache_bytes == 1024, "AMX tile not exactly 1 KiB");
  check(record.issued >= last_data, "AMX issued before final data row completed");
  check(record.completed == record.issued + (write ? 5 : 7), "AMX memory overhead not separate from data latency");
}
} // namespace

// Separate suite so legacy tests.cc remains unchanged. Runner should execute
// both self_test() and amx_self_test() for --self-test (without short-circuit).
int amx_self_test() {
  std::vector<std::pair<std::string, std::function<void()>>> tests;
  auto test = [&](std::string name, std::function<void()> body) { tests.emplace_back(std::move(name), std::move(body)); };
  test("stage510_AMX_requires_explicit_profile", [] {
    Workload workload; workload.instructions.push_back(dot(1));
    bool rejected = false;
    try { simulate(std::move(workload)); } catch (const std::invalid_argument&) { rejected = true; }
    check(rejected, "AMX silently used generic one-cycle ALU timing");
  });
  test("stage510_AMX_shape_and_profile_fail_closed", [] {
    auto config = amx_profile(); config.amx_timing.at("TDPBF16PS").initiation_interval = 0;
    bool rejected = false;
    try { config.validate(); } catch (const std::invalid_argument&) { rejected = true; }
    check(rejected, "zero AMX II accepted");
    Workload workload; auto op = dot(1); op.pim_record->amx_reduction_pairs = 0;
    workload.instructions.push_back(op); rejected = false;
    try { simulate(std::move(workload), amx_profile()); } catch (const std::invalid_argument&) { rejected = true; }
    check(rejected, "AMX unknown reduction shape accepted");
    Record wide; wide.kind = Kind::Load; wide.cpu_operands = {{0x200000, (1u << 20) + 1, false}};
    rejected = false;
    try { wide.expand(); } catch (const std::invalid_argument&) { rejected = true; }
    check(rejected, "unbounded CPU operand accepted");
  });
  test("stage510_AMX_true_TMM_RAW_uses_configured_latency", [] {
    Workload workload; workload.instructions = {dot(1), dot(2), dot(3)};
    const auto result = simulate(std::move(workload), amx_profile());
    for (size_t i = 0; i < result.records.size(); ++i) {
      const auto& record = *result.records[i];
      check(record.completed == record.issued + 17, "AMX compute latency lost");
      if (i) check(record.issued >= result.records[i - 1]->completed && record.producers[0] == i,
                   "AMX accumulator dependency lost");
    }
  });
  test("stage510_AMX_independent_TMMs_obey_finite_II", [] {
    Workload workload; workload.instructions = {dot(1, 64), dot(2, 65), dot(3, 66), dot(4, 67)};
    const auto result = simulate(std::move(workload), amx_profile());
    for (size_t i = 1; i < result.records.size(); ++i)
      check(result.records[i]->issued >= result.records[i - 1]->issued + 4, "AMX compute II ignored");
    check(result.records.back()->issued < result.records.front()->completed, "independent AMX tile accumulators serialized");
  });
  test("stage510_AMX_units_are_distinct", [] {
    Workload workload;
    auto zero = instruction(2, Kind::Alu, {}, {65}); zero.pim_record->cpu_opcode = "TILEZERO";
    workload.instructions = {dot(1), zero};
    auto config = amx_profile(); config.amx_timing.at("TDPBF16PS").initiation_interval = 50;
    const auto result = simulate(std::move(workload), config);
    check(result.records[1]->issued < result.records[0]->issued + 50, "compute resource blocks separate control unit");
    check(result.records[1]->completed == result.records[1]->issued + 3, "control latency lost");
  });
  test("stage510_AMX_full_tile_load_crosses_16_pages", [] { memory_tile(false); });
  test("stage510_AMX_full_tile_store_crosses_16_pages", [] { memory_tile(true); });
  test("stage510_CPU_actual_wide_operand_splits_pages", [] {
    Record record; record.kind = Kind::Load; record.cpu_operands = {{0x200fff, 4098, false}};
    record.expand();
    check(record.addresses.size() == 3 && record.addresses[0].bytes == 1 &&
          record.addresses[1].bytes == 4096 && record.addresses[2].bytes == 1,
          "actual CPU operand width not preserved through page splitting");
  });
  test("stage510_non_AMX_timing_remains_legacy", [] {
    const auto make = [] {
      Workload workload; auto op = instruction(1, Kind::Alu, {}, {64});
      op.pim_record->alu_latency = 7; workload.instructions.push_back(op); return workload;
    };
    Config baseline; baseline.ideal_translation = true;
    const auto old = simulate(make(), baseline);
    const auto explicit_amx = simulate(make(), amx_profile());
    check(old.records[0]->issued == explicit_amx.records[0]->issued &&
          old.records[0]->completed == explicit_amx.records[0]->completed &&
          old.records[0]->retired == explicit_amx.records[0]->retired,
          "unused AMX configuration changed non-AMX instruction timing");
  });
  unsigned failures = 0;
  for (const auto& [name, body] : tests) {
    try { body(); std::cout << "PASS\t" << name << '\n'; }
    catch (const std::exception& error) { ++failures; std::cout << "FAIL\t" << name << '\t' << error.what() << '\n'; }
  }
  std::cout << "AMX_SUMMARY\t" << tests.size() << '\t' << failures << '\n';
  return failures ? 1 : 0;
}
} // namespace pim::ooo
