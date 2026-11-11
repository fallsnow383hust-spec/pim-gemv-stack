#pragma once
#include "mmu.h"
#include "exact_latency.h"
#include <nlohmann/json.hpp>

namespace pim::ooo {
namespace stage511 {
using json = nlohmann::json;
using u64 = std::uint64_t;
constexpr u64 never = ~u64{0};
inline json ratio(u64 n, u64 d) { return d ? json(static_cast<double>(n) / d) : json(nullptr); }
inline json distribution(const ExactLatency& h) {
  return {{"count", h.count}, {"sum", h.sum}, {"avg", h.count ? static_cast<double>(h.sum) / h.count : 0.0},
          {"p50", h.percentile(50)}, {"p95", h.percentile(95)}, {"max", h.bins.empty() ? 0 : h.bins.rbegin()->first}};
}
inline json samples(const std::vector<u64>& all, const std::vector<u64>& warm) {
  return distribution(latency_suffix(all, warm.size()));
}
inline json samples(const ExactLatency& all, const ExactLatency& warm) { return distribution(all.after(warm)); }
inline json empty_outcomes() {
  return {{"timely", 0}, {"late", 0}, {"redundant", 0}, {"fault", 0}, {"evicted", 0},
          {"resident", 0}, {"cancelled", 0}, {"not_admitted", 0}};
}
inline void increment(json& object, const std::string& key) { object[key] = object.value(key, u64{0}) + 1; }

// Cohort by triggering dynamic instruction, not a subtraction of mutable
// warmup outcomes: a warmup-resident entry can first be used in measurement.
inline json prefetch_cohort(const std::deque<mmu::PrefetchAudit>& audits, u64 boundary, u64 start_tick) {
  const json empty = empty_outcomes();
  json result = {{"cohort_rule", "trigger instruction id > measurement_begin_event_seq; final outcomes include drain"},
    {"audited", 0}, {"issued", 0}, {"outcomes", empty},
    {"outcomes_by_trigger", {{"cpu", empty}, {"pim", empty}}},
    {"issued_by_trigger", {{"cpu", 0}, {"pim", 0}}},
    {"outcomes_by_source", json::object()},
    {"outcomes_by_target_footprint", {{"cpu_trigger", empty}, {"pim_known_instruction_page", empty}, {"pim_outside_instruction_page", empty}}},
    {"issued_by_target_footprint", {{"cpu_trigger", 0}, {"pim_known_instruction_page", 0}, {"pim_outside_instruction_page", 0}}},
    {"useful_by_consumer", {{"same_pim_instruction", {{"timely", 0}, {"late", 0}}},
                            {"other_pim_instruction", {{"timely", 0}, {"late", 0}}}, {"cpu", {{"timely", 0}, {"late", 0}}}}},
    {"warmup_trigger_first_used_during_measurement", {{"timely", 0}, {"late", 0}}},
    {"semantic_outcomes", json::object()}};
  ExactLatency queue, lead, remaining;
  for (const auto& a : audits) {
    if (!empty.contains(a.outcome)) throw std::logic_error("undrained prefetch cohort");
    if (a.instruction <= boundary) {
      if ((a.outcome == "timely" || a.outcome == "late") && a.first_use != never && a.first_use + 1 > start_tick)
        increment(result["warmup_trigger_first_used_during_measurement"], a.outcome);
      continue;
    }
    increment(result, "audited"); increment(result["outcomes"], a.outcome);
    const std::string trigger = a.trigger_pim ? "pim" : "cpu";
    const std::string footprint = !a.trigger_pim ? "cpu_trigger" :
      a.target_known_pim_page ? "pim_known_instruction_page" : "pim_outside_instruction_page";
    increment(result["outcomes_by_trigger"][trigger], a.outcome);
    increment(result["outcomes_by_target_footprint"][footprint], a.outcome);
    if (!result["outcomes_by_source"].contains(a.source)) result["outcomes_by_source"][a.source] = empty;
    increment(result["outcomes_by_source"][a.source], a.outcome);
    if (a.issued != never) {
      increment(result, "issued"); increment(result["issued_by_trigger"], trigger);
      increment(result["issued_by_target_footprint"], footprint);
      queue.push_back(a.issued - a.generated);
    }
    if (a.outcome == "timely" || a.outcome == "late") {
      if (a.first_use_same_pim_instruction) increment(result["useful_by_consumer"]["same_pim_instruction"], a.outcome);
      if (a.first_use_other_pim_instruction) increment(result["useful_by_consumer"]["other_pim_instruction"], a.outcome);
      if (a.first_use_cpu) increment(result["useful_by_consumer"]["cpu"], a.outcome);
    }
    if (a.outcome == "timely" && a.first_use != never && a.filled != never) lead.push_back(a.first_use - a.filled);
    if (a.outcome == "late" && a.first_use != never && a.demand_arrived != never) remaining.push_back(a.first_use - a.demand_arrived);
    increment(result["semantic_outcomes"], a.semantic_outcome);
  }
  const u64 timely = result["outcomes"]["timely"], late = result["outcomes"]["late"], issued = result["issued"];
  result["useful_translation_accuracy"] = ratio(timely + late, issued);
  result["timely_per_issued"] = ratio(timely, issued);
  result["timeliness_among_useful"] = ratio(timely, timely + late);
  result["candidate_queue_wait_cycles"] = distribution(queue);
  result["timely_lead_cycles"] = distribution(lead);
  result["late_remaining_cycles"] = distribution(remaining);
  result["consumer_rule"] = "first useful completion; consumer groups nonexclusive; not a program-cycle savings estimate";
  result["accuracy_rule"] = "translation reuse, not exact future matrix-base prediction; resident is right-censored";
  return result;
}
inline json prefetch_delta(const mmu::PrefetchStats& a, const mmu::PrefetchStats& b) {
  json result;
#define DELTA(field) result[#field] = a.field - b.field
  DELTA(candidates); DELTA(duplicate); DELTA(known_demand_duplicate); DELTA(queue_dropped); DELTA(invalid);
  DELTA(issued); DELTA(walk_requests); DELTA(adjacent_installs);
  DELTA(atp_tlb_misses); DELTA(atp_enabled); DELTA(atp_disabled);
  DELTA(sbfp_lines); DELTA(sbfp_free_considered); DELTA(sbfp_to_pq); DELTA(sbfp_to_sampler); DELTA(sbfp_installs);
  DELTA(sbfp_sampler_hits); DELTA(sbfp_pq_hits); DELTA(sbfp_decays);
  DELTA(base_observations); DELTA(base_raw_predictions); DELTA(base_queued_predictions);
  DELTA(base_evaluated); DELTA(base_correct); DELTA(base_wrong); DELTA(base_timely); DELTA(base_late);
#undef DELTA
  for (unsigned i = 0; i < 3; ++i) {
    result["atp_selected"].push_back(a.atp_selected[i] - b.atp_selected[i]);
    result["atp_fpq_hits"].push_back(a.atp_fpq_hits[i] - b.atp_fpq_hits[i]);
    result["atp_component_candidates"].push_back(a.atp_component_candidates[i] - b.atp_component_candidates[i]);
  }
  result["window_rule"] = "event counters after drained warmup boundary, through final prefetch drain";
  return result;
}
} // namespace stage511
} // namespace pim::ooo
