#pragma once
#include "mmu.h"
#include <nlohmann/json.hpp>

namespace pim::ooo::stage518 {
using json = nlohmann::json;
inline json time_delta(const mmu::BoundedTime& a, const mmu::BoundedTime& b) {
  auto bins = a.bins;
  for (unsigned i = 0; i < bins.size(); ++i) bins[i] -= b.bins[i];
  return {{"count", a.count - b.count}, {"sum", a.sum - b.sum}, {"log2_bins", bins}};
}
inline json rootcause(const mmu::RootCauseStats& a, const mmu::RootCauseStats& b = {}) {
  constexpr const char* origins[] = {"cpu", "pim", "prefetch"};
  constexpr const char* paths[] = {"l1", "stlb", "pb", "walk", "fault_or_other"};
  constexpr const char* stages[] = {"l1_port_wait", "l1_lookup", "l1_mshr_wait", "pb_port_wait",
    "pb_lookup", "stlb_port_wait", "stlb_lookup", "stlb_mshr_wait", "ptw_admission_wait",
    "walker_wait", "psc_lookup", "pte_issue_wait", "pte_pending", "fill_wait"};
  json result = {{"schema", "stage518-rootcause-v1"},
    {"semantics", "observational residency, not lost program cycles; stage integrals require drained boundary; operation origin is immutable; requests include merged waiters; holder path is final path; post-STLB-miss means miss already completed"},
    {"histogram", "bin 0 = zero; bin b>0 = [2^(b-1), 2^b-1] cycles"}};
  for (unsigned o = 0; o < 3; ++o) {
    for (unsigned s = 0; s < 14; ++s) {
      result["operation_stage_cycles"][origins[o]][stages[s]] = a.stage_cycles[o][s] - b.stage_cycles[o][s];
      result["operation_stage_cycles_during_l1_congestion"][origins[o]][stages[s]] =
        a.congested_stage_cycles[o][s] - b.congested_stage_cycles[o][s];
    }
    for (unsigned p = 0; p < 5; ++p) {
      result["holders_by_origin_and_final_path"][origins[o]][paths[p]] = {
        {"hold_cycles", time_delta(a.holder_time[o][p], b.holder_time[o][p])},
        {"hold_cycles_during_l1_congestion", time_delta(a.holder_congested_time[o][p], b.holder_congested_time[o][p])}};
      const auto& x = a.requests[o][p]; const auto& y = b.requests[o][p];
      result["requests_by_origin_and_final_path"][origins[o]][paths[p]] = {
        {"completed", x.completed - y.completed}, {"merged", x.merged - y.merged},
        {"service_sum", x.service_sum - y.service_sum},
        {"before_l1_miss", time_delta(x.before_l1_miss, y.before_l1_miss)},
        {"l1_miss_wait", time_delta(x.l1_miss_wait, y.l1_miss_wait)},
        {"after_acquire_or_merge", time_delta(x.after_acquire_or_merge, y.after_acquire_or_merge)}};
    }
  }
  auto mix = a.congested_post_stlb_miss_holders;
  for (unsigned i = 0; i < mix.size(); ++i) mix[i] -= b.congested_post_stlb_miss_holders[i];
  result["congested_cycles_by_post_stlb_miss_holder_count"] = mix;
  result["congested_holder_age_sum"] = a.congested_holder_age_sum - b.congested_holder_age_sum;
  return result;
}
} // namespace pim::ooo::stage518
