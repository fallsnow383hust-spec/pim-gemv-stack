#pragma once
#include "stage518_metrics.h"

namespace pim::ooo::stage522 {
using json = nlohmann::json;
inline json waits(const mmu::Stats& a, const mmu::Stats& b = {}) {
  json out = {{"semantics", "observational queue residency, not causal program-cycle loss; L1 includes merged requests, STLB counts independent operations by immutable owner; capacity and noncapacity split is post-allocation sampling, noncapacity includes one-per-cycle allocation/arbitration"}};
  constexpr const char* origins[] = {"cpu", "pim", "prefetch"};
  for (unsigned o = 0; o < 3; ++o) {
    const auto& x = a.stage522_waits[o]; const auto& y = b.stage522_waits[o];
    for (unsigned i = 0; i < 4; ++i)
      out[origins[o]]["actual_tag_probes_l1_lookup_hit_stlb_lookup_hit"].push_back(
        a.stage522_probes[o][i] - b.stage522_probes[o][i]);
#define TIME(field) out[origins[o]][#field] = stage518::time_delta(x.field, y.field)
    TIME(l1_request_wait); TIME(l1_request_capacity_wait); TIME(l1_request_noncapacity_wait);
    TIME(stlb_operation_wait); TIME(stlb_operation_capacity_wait); TIME(stlb_operation_noncapacity_wait);
    TIME(stlb_holder_time);
#undef TIME
  }
  for (unsigned i = 0; i < 3; ++i)
    out["pim_all_pte_hit_transactions"].push_back(a.pim_all_pte_hit_transactions[i] - b.pim_all_pte_hit_transactions[i]);
  return out;
}
inline json prefetch_roles(const std::deque<mmu::PrefetchAudit>& audits, mmu::u64 boundary = 0) {
  json out = json::object();
  constexpr const char* roles[] = {"cpu", "matrix", "vector"};
  for (const auto& a : audits) if (a.instruction > boundary) {
    auto& role = out[roles[a.operand_role <= 2 ? a.operand_role : 0]];
    if (role.is_null()) role = json::object();
    const std::string key = a.outcome;
    role[key] = role.value(key, mmu::u64{0}) + 1;
    if (a.issued != ~mmu::u64{0}) role["issued"] = role.value("issued", mmu::u64{0}) + 1;
  }
  return out;
}
} // namespace pim::ooo::stage522
