#pragma once
#include "ooo_cpu.h"
#include "pim_pipeline.h"
#include "shared_hierarchy.h"
#include <nlohmann/json.hpp>

namespace pim::ooo {
int oracle_self_test();
int bounded_self_test();
using json = nlohmann::json;
struct CoreConfig {
  unsigned rob = 192, registers = 512, width = 4, scheduler = 64, buffer = 64;
};
struct Workload {
  std::vector<mmu::Entry> mappings;
  std::vector<ooo_model_instr> instructions;
};
struct Run {
  json summary;
  json prefetch_events = json::array();
  std::vector<std::shared_ptr<Record>> records;
};
ooo_model_instr instruction(u64 id, Kind kind, std::vector<int> src = {}, std::vector<int> dst = {});
Run simulate(Workload workload, Config config = {}, mmu::Config mmu_config = {}, CoreConfig core_config = {}, MemoryConfig memory_config = {});
Run simulate_trace(const std::string& path, Config config = {}, mmu::Config mmu_config = {},
                   CoreConfig core_config = {}, MemoryConfig memory_config = {},
                   bool summary_only = true, u64 max_cycles = 1000000000ULL,
                   unsigned measured_decode_tokens = 0);
Workload load_trace(const std::string& path);
json serialize(const Run& run);
int self_test();
int amx_self_test();
int wide_trace_self_test();
} // namespace pim::ooo
