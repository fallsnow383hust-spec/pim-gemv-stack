#pragma once
#include "mmu.h"
#include <nlohmann/json.hpp>

namespace pim::ooo::accounting {
using Json = nlohmann::json;
using mmu::u64;
inline Json report(const mmu::TranslationAccounting& a, const mmu::TranslationAccounting& b, u64 retired) {
  const char* owners[] = {"cpu", "pim_matrix", "pim_vector", "pim_other", "prefetch"};
  const char* levels[] = {"dram", "l1d", "l2", "llc", "unattributed_or_fixed_backing", "legacy_timer_oracle"};
  const auto delta = [](u64 x, u64 y) { if (x < y) throw std::logic_error("accounting counter regressed"); return x-y; };
  const auto mpki = [retired](u64 n) -> Json { return retired ? Json(1000.0 * n / retired) : Json(nullptr); };
  Json out = {{"schema", "stage534-translation-accounting-v1"}, {"retired_architectural_instructions", retired},
    {"ownership", "disjoint original operation/transaction owner; merges and demand promotion do not relabel owners"},
    {"pte_consumers", "nonexclusive CPU/PIM cohorts present when each PTE line returns; later waiters are not retroactively counted"},
    {"legacy_stlb_misses", "response-path counter including merged waiters and PB hits; not actual STLB tag misses"},
    {"mpki_denominator", "same-window retired CPU plus architectural PIM instructions; internal compute/add stages are not new instructions"}};
  for (unsigned owner=0; owner<5; ++owner) {
    auto& row = out["by_owner"][owners[owner]];
#define DIFF(field) row[#field] = delta(a.field[owner], b.field[owner])
    DIFF(requests); DIFF(completed); DIFF(merged); DIFF(walk_path); DIFF(merged_walk_path);
    DIFF(completed_walks); DIFF(walk_cycles);
#undef DIFF
    const u64 walks=delta(a.completed_walks[owner],b.completed_walks[owner]);
    row["mean_walk_cycles"] = walks ? Json(double(delta(a.walk_cycles[owner],b.walk_cycles[owner]))/walks) : Json(nullptr);
    row["independent_walk_pki"] = mpki(walks);
    row["walk_path_request_mpki"] = mpki(delta(a.walk_path[owner],b.walk_path[owner]));
    for (unsigned stage=0; stage<2; ++stage) {
      const auto& x=a.lookups[owner][stage]; const auto& y=b.lookups[owner][stage];
      auto& lookup=row[stage==0 ? "l1" : "stlb"];
#define DIFF(field) lookup[#field] = delta(x.field,y.field)
      DIFF(probes); DIFF(tag_lookups); DIFF(tag_hits); DIFF(effective_hits);
      DIFF(oracle_bypasses); DIFF(oracle_resolved_misses);
#undef DIFF
      const u64 misses=delta(x.tag_lookups,y.tag_lookups)-delta(x.tag_hits,y.tag_hits);
      lookup["tag_misses"]=misses; lookup["tag_miss_mpki"]=mpki(misses);
      lookup["effective_misses"]=delta(x.probes,y.probes)-delta(x.effective_hits,y.effective_hits);
    }
    for (unsigned level=0; level<6; ++level) {
      row["pte_transactions"][levels[level]]=delta(a.pte_transactions[owner][level],b.pte_transactions[owner][level]);
      row["pte_references"][levels[level]]=delta(a.pte_references[owner][level],b.pte_references[owner][level]);
    }
  }
  for (unsigned level=0; level<6; ++level) {
    auto& row=out["pte_line_return_cohorts"][levels[level]];
    row["cpu"]=delta(a.pte_cpu_consumers[level],b.pte_cpu_consumers[level]);
    row["pim"]=delta(a.pte_pim_consumers[level],b.pte_pim_consumers[level]);
    row["shared_cpu_pim"]=delta(a.pte_shared_consumers[level],b.pte_shared_consumers[level]);
    row["forced"]=delta(a.forced_transactions[level],b.forced_transactions[level]);
  }
  return out;
}
}
