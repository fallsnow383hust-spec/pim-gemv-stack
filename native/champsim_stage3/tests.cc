#include "runner.h"
#include <functional>
#include <iostream>
#include <stdexcept>

namespace pim::ooo {
namespace {
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
Workload base_workload() {
  Workload w; w.mappings.push_back({0, 0x200000, 0x800000, 21}); return w;
}
ooo_model_instr pim(u64 id, unsigned pair = 0, unsigned cols = 32) {
  auto instr = instruction(id, Kind::Pim, {128, 129, 130, 64 + static_cast<int>(2 * pair), 65 + static_cast<int>(2 * pair)},
                           {64 + static_cast<int>(2 * pair), 65 + static_cast<int>(2 * pair)});
  auto& r = *instr.pim_record; r.address_sources = 3; r.matrix = 0x200000; r.vector = 0x210000; r.stride = 4096; r.valid_k = cols;
  return instr;
}
Config ideal(unsigned latency = 32) { Config c; c.ideal_translation = true; c.latency = latency; c.translation_ports = 64; return c; }
}
int self_test() {
  std::vector<std::pair<std::string, std::function<void()>>> tests;
  auto test = [&](std::string name, std::function<void()> body) { tests.emplace_back(std::move(name), std::move(body)); };
  test("one_macro_33_translations_two_atomic_zmm", [] {
    auto w = base_workload(); w.instructions.push_back(pim(1)); auto r = simulate(std::move(w));
    check(r.summary["retired"] == 1 && r.summary["peak_rob"] == 1 && r.summary["peak_stock_lq"] == 0, "PIM expanded into architectural loads");
    auto& p = *r.records[0]; check(p.addresses.size() == 33 && p.physical_destinations.size() == 2, "macro/fanout");
    check(p.issued > p.translations_done && p.completed == p.issued + 32 && p.retired > p.completed, "translation/execute/retire ordering");
    for (auto& a : p.addresses) check(a.returned && !a.fault && a.pa == a.va + 0x600000, "retained PA");
  });
  test("same_pair_true_RAW_both_halves", [] {
    auto w = base_workload(); w.instructions = {pim(1), pim(2)}; auto r = simulate(std::move(w), ideal());
    check(r.records[1]->producers[3] == 1 && r.records[1]->producers[4] == 1, "source physical versions");
    check(r.records[1]->issued >= r.records[0]->completed && r.records[1]->translations_done < r.records[0]->completed, "RAW or early address gate");
  });
  test("independent_pairs_overlap", [] {
    auto w = base_workload(); w.instructions = {pim(1, 0), pim(2, 1)}; auto r = simulate(std::move(w), ideal(100));
    check(r.records[1]->issued < r.records[0]->completed && r.summary["peak_pim_inflight"].get<u64>() >= 2, "independent blocks serialized");
  });
  test("address_GPR_dependency_not_ignored", [] {
    auto w = base_workload(); auto producer = instruction(1, Kind::Alu, {}, {128}); producer.pim_record->alu_latency = 100;
    w.instructions = {producer, pim(2)}; auto r = simulate(std::move(w), ideal());
    check(r.records[1]->address_ready >= r.records[0]->completed, "GPR readiness bypass");
    for (auto& a : r.records[1]->addresses) check(a.submitted >= r.records[0]->completed, "early address leak");
  });
  test("two_zmm_source_versions_may_have_different_producers", [] {
    auto w = base_workload(); auto lo = instruction(1, Kind::Alu, {}, {64}); lo.pim_record->alu_latency = 80;
    auto hi = instruction(2, Kind::Alu, {}, {65}); hi.pim_record->alu_latency = 120;
    w.instructions = {lo, hi, pim(3)}; auto r = simulate(std::move(w), ideal());
    check(r.records[2]->producers[3] == 1 && r.records[2]->producers[4] == 2, "halves incorrectly bound to one producer");
    check(r.records[2]->issued >= r.records[1]->completed, "second-half dependency ignored");
  });
  test("WAW_WAR_rename_and_in_order_retirement", [] {
    auto w = base_workload(); auto slow = instruction(1, Kind::Alu, {}, {64}); slow.pim_record->alu_latency = 100;
    auto read = instruction(2, Kind::Alu, {64}, {80}); auto overwrite = instruction(3, Kind::Alu, {}, {64});
    w.instructions = {slow, read, overwrite}; auto r = simulate(std::move(w), ideal());
    check(r.records[2]->issued < r.records[1]->issued && r.records[1]->producers[0] == 1, "false WAW/WAR serialization or RAW lost");
    check(r.records[2]->retired >= r.records[1]->retired, "out-of-order architectural commit");
  });
  test("II_and_execution_capacity_are_separate", [] {
    auto make = [] { auto w = base_workload(); for (unsigned i = 0; i < 6; ++i) w.instructions.push_back(pim(i + 1, i)); return w; };
    auto c = ideal(100); c.initiation_interval = 7;
    auto r = simulate(make(), c);
    for (unsigned i = 1; i < 6; ++i) check(r.records[i]->issued >= r.records[i - 1]->issued + 7, "II violation");
    check(r.summary["peak_pim_inflight"].get<u64>() > 1, "II mistaken for latency");
    c.inflight = 1; auto serial = simulate(make(), c);
    for (unsigned i = 1; i < 6; ++i) check(serial.records[i]->issued >= serial.records[i - 1]->completed, "inflight cap violation");
    check(serial.summary["cycles"].get<u64>() > r.summary["cycles"].get<u64>(), "serial capacity has no effect");
  });
  test("multiple_engines_independent_II", [] {
    auto w = base_workload(); for (unsigned i = 0; i < 6; ++i) w.instructions.push_back(pim(i + 1, i, 1));
    auto c = ideal(100); c.initiation_interval = 50; c.engines = 2; auto r = simulate(std::move(w), c);
    std::map<unsigned, u64> last;
    for (auto& p : r.records) { if (last.count(p->engine)) check(p->issued >= last[p->engine] + 50, "per-engine II"); last[p->engine] = p->issued; }
    check(last.size() == 2 && r.records[1]->issued < r.records[0]->issued + 50, "engine parallelism lost");
  });
  test("finite_translation_ready_queues_no_dependency_deadlock", [] {
    auto w = base_workload(); for (unsigned i = 0; i < 100; ++i) w.instructions.push_back(pim(i + 1, i % 4, 1));
    auto c = ideal(10); c.translation_queue = 3; c.ready_queue = 1; c.inflight = 1;
    auto r = simulate(std::move(w), c);
    check(r.summary["retired"] == 100 && r.summary["peak_translation_queue"].get<u64>() <= 3 && r.summary["peak_ready_queue"].get<u64>() <= 1, "queue bound/drain");
    check(r.summary["tq_full_cycles"].get<u64>() > 0, "admission backpressure missing");
  });
  test("PAs_survive_TLB_eviction_before_issue", [] {
    Workload w;
    for (u64 i = 0; i < 33; ++i) w.mappings.push_back({0, 0x200000 + i * 4096, 0x10000000 + i * 8192, 12});
    auto slow = instruction(1, Kind::Alu, {}, {64}); slow.pim_record->alu_latency = 1000;
    auto p = pim(2); p.pim_record->vector = 0x220000; w.instructions = {slow, p};
    mmu::Config m; m.l1 = {1, 1, 1}; m.stlb = {1, 1, 1}; m.memory_latency = 1;
    auto r = simulate(std::move(w), {}, m); auto& record = *r.records[1];
    check(record.translations_done < r.records[0]->completed && record.issued >= r.records[0]->completed, "test lacks eviction-before-RAW interval");
    for (const auto& a : record.addresses) check(a.pa == 0x10000000 + ((a.va - 0x200000) / 4096) * 8192, "PA retention failed");
    check(r.summary["translation_requests"] == 33, "retranslation required at issue");
  });
  test("faulting_PIM_never_issues_or_commits", [] {
    auto w = base_workload(); auto p = pim(2); p.pim_record->vector = 0x900000;
    w.instructions = {instruction(1, Kind::Alu, {}, {64}), p, instruction(3, Kind::Alu, {}, {80})};
    auto r = simulate(std::move(w)); check(r.summary["status"] == "precise_fault_stop" && r.summary["retired"] == 1, "fault retirement boundary");
    check(r.records[1]->issued == NEVER && r.records[1]->completed == NEVER && r.records[2]->retired == NEVER, "fault side effects");
  });
  test("tail_and_cross_page_expansion", [] {
    auto w = base_workload(); auto p = pim(1, 0, 1); p.pim_record->valid_m = 3; p.pim_record->matrix = 0x200fe0;
    w.instructions = {p}; auto r = simulate(std::move(w));
    check(r.records[0]->addresses.size() == 3 && r.records[0]->addresses[0].bytes == 32 && r.records[0]->addresses[1].bytes == 32, "tail/cross-page split");
  });
  test("store_order_and_shared_CPU_PIM_MMU", [] {
    auto w = base_workload(); auto load = instruction(1, Kind::Load, {131}, {64}); load.pim_record->address_sources = 1;
    load.pim_record->cpu_va = 0x200000; load.pim_record->cpu_bytes = 32;
    auto store = instruction(2, Kind::Store, {131, 64}, {}); store.pim_record->address_sources = 1;
    store.pim_record->cpu_va = 0x200040; store.pim_record->cpu_bytes = 64;
    w.instructions = {load, store, pim(3, 1, 1)};
    auto c = ideal(); c.ready_queue = 1;
    auto r = simulate(std::move(w), c);
    check(r.records[2]->issued >= r.records[1]->retired && r.records[1]->issued >= r.records[0]->completed, "store ordering");
    check(r.summary["translation_requests"] == 4 && r.summary["peak_stock_lq"] == 0, "CPU/PIM shared path");
  });
  test("long_trace_physical_ID_above_255_and_recycling", [] {
    auto w = base_workload();
    for (u64 n = 1; n <= 3000; ++n) w.instructions.push_back(instruction(n, Kind::Alu, {64}, {64}));
    auto r = simulate(std::move(w), ideal()); bool large = false;
    for (auto& p : r.records) { for (auto v : p->physical_sources) large = large || v > 255; if (p->id > 1) check(p->producers[0] == p->id - 1, "source version after recycling"); }
    check(large && r.summary["retired"] == 3000, "did not exercise old RAT-index bug");
  });
  test("bounded_ROB_and_register_backpressure", [] {
    auto w = base_workload(); for (u64 n = 1; n <= 300; ++n) w.instructions.push_back(instruction(n, Kind::Alu, {64}, {64}));
    CoreConfig core; core.rob = 8; core.registers = 8; auto r = simulate(std::move(w), ideal(), {}, core);
    check(r.summary["peak_rob"].get<u64>() <= 8 && r.summary["retired"] == 300, "core resource bound/recycle");
  });
  test("counterfactuals_and_mutually_exclusive_cycle_partition", [] {
    auto make = [] { auto w = base_workload(); w.instructions = {pim(1), pim(2), pim(3, 1)}; return w; };
    Config perfect_config; perfect_config.ideal_translation = true;
    auto measured = simulate(make()); auto perfect = simulate(make(), perfect_config);
    Config late; late.early_translation = false; auto gated = simulate(make(), late);
    check(perfect.summary["cycles"].get<u64>() < measured.summary["cycles"].get<u64>(), "ideal translation ineffective");
    check(gated.records[1]->addresses[0].submitted >= gated.records[0]->completed, "late-address ablation bypassed");
    u64 sum = 0; for (const auto& value : measured.summary["cycle_partition"].items()) sum += value.value().get<u64>();
    check(sum == measured.summary["cycles"].get<u64>(), "CPU stall buckets overlap or omit cycles");
  });
  unsigned failed = 0;
  for (auto& [name, body] : tests) {
    try { body(); std::cout << "PASS\t" << name << '\n'; }
    catch (const std::exception& e) { ++failed; std::cout << "FAIL\t" << name << '\t' << e.what() << '\n'; }
  }
  std::cout << "SUMMARY\t" << tests.size() << '\t' << failed << '\n';
  return failed ? 1 : 0;
}
} // namespace pim::ooo
