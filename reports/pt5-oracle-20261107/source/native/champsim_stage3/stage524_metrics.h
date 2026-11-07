#pragma once
#include "runner.h"

namespace pim::ooo::stage524 {
inline json metrics(const Config& config, const HierarchyStats& a, const std::array<CacheTrafficStats, 3>& caches,
                    const HierarchyStats& b = {}, const std::array<CacheTrafficStats, 3>& before = {}) {
  json levels = json::array();
  for (unsigned i = 0; i < 3; ++i) {
    const auto& x = caches[i]; const auto& y = before[i];
    levels.push_back({{"level", i + 1}, {"natural_hits", x.oracle_natural_hits - y.oracle_natural_hits},
      {"forced_hits", x.oracle_forced_hits - y.oracle_forced_hits},
      {"forwarded_reads", x.oracle_forwards - y.oracle_forwards},
      {"merged_with_older", x.oracle_merges - y.oracle_merges}});
  }
  std::array<u64, 4> returns{};
  for (unsigned i = 0; i < 4; ++i) returns[i] = a.oracle_return_levels[i] - b.oracle_return_levels[i];
  return {{"pte_cache_hit", config.pim_pte_cache_hit}, {"tlb_normal_lookup", config.tlb_oracle_normal_lookup},
    {"pte_reads_issued", a.pte_issued - b.pte_issued}, {"pte_reads_completed", a.pte_completed - b.pte_completed},
    {"oracle_issued", a.oracle_issued - b.oracle_issued}, {"oracle_completed", a.oracle_completed - b.oracle_completed},
    {"oracle_forced_returns", a.oracle_forced_returns - b.oracle_forced_returns},
    {"return_levels_dram_l1d_l2_llc", returns}, {"cache_levels", levels},
    {"definition", "PIM-bearing at physical issue; older in-flight reads never upgraded; real upper lookups and fills; complete walk fills L1 TLB and STLB"}};
}
}
