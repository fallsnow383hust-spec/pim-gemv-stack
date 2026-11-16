#pragma once
#include "bounded_pim.h"
#include <nlohmann/json.hpp>
#include <limits>
#include <stdexcept>

namespace pim::ooo::bounded {
using Json = nlohmann::json;
inline Json configuration(const Config& c) {
  Json result = {{"groups", c.groups}, {"queue_per_group", c.queue_per_group}, {"result_slots_per_group", c.result_slots_per_group},
    {"max_inflight", c.max_inflight}, {"admission_interval", c.admission_interval}, {"data_cycles", c.data_cycles},
    {"compute_cycles", c.compute_cycles}, {"return_lanes", c.return_lanes}, {"result_bytes", c.result_bytes},
    {"return_beat_bytes", c.return_beat_bytes}, {"return_beat_cycles", c.return_beat_cycles},
    {"merge_cycles", c.merge_cycles}, {"merge_interval", c.merge_interval}};
  if (c.split_accumulator) {
    result["compute_interval"] = c.compute_interval;
    result["compute_slots_per_group"] = c.compute_slots_per_group;
  }
  return result;
}
inline Config parse(const Json& j, unsigned max_inflight, bool split = false) {
  if (!j.is_object()) throw std::invalid_argument("bounded_backend must be an object");
  Config c; c.max_inflight = max_inflight; c.split_accumulator = split;
  std::map<std::string, unsigned*> fields = {
    {"groups", &c.groups}, {"queue_per_group", &c.queue_per_group}, {"result_slots_per_group", &c.result_slots_per_group},
    {"admission_interval", &c.admission_interval}, {"data_cycles", &c.data_cycles}, {"compute_cycles", &c.compute_cycles},
    {"return_lanes", &c.return_lanes}, {"result_bytes", &c.result_bytes}, {"return_beat_bytes", &c.return_beat_bytes},
    {"return_beat_cycles", &c.return_beat_cycles}, {"merge_cycles", &c.merge_cycles}, {"merge_interval", &c.merge_interval}};
  if (split) { fields["compute_interval"] = &c.compute_interval; fields["compute_slots_per_group"] = &c.compute_slots_per_group; }
  for (const auto& item : j.items()) if (!fields.count(item.key())) throw std::invalid_argument("unknown bounded_backend field: " + item.key());
  for (const auto& [key, dest] : fields) {
    const auto& v = j.at(key);
    if (!v.is_number_integer() || (v.is_number_integer() && !v.is_number_unsigned() && v.get<std::int64_t>() < 0) ||
        v.get<std::uint64_t>() > std::numeric_limits<unsigned>::max()) throw std::invalid_argument("invalid bounded_backend integer: " + key);
    *dest = v.get<unsigned>();
  }
  c.validate(); return c;
}
inline Json counters(const Stats& s, const Stats& warm = {}, bool split = false) {
  Json j;
#define PIM_COUNTER(x) j[#x] = s.x - warm.x
  PIM_COUNTER(accepted); PIM_COUNTER(started); PIM_COUNTER(completed); PIM_COUNTER(returned_bytes);
  PIM_COUNTER(queue_wait); PIM_COUNTER(data_service); PIM_COUNTER(compute_service); PIM_COUNTER(result_buffer_wait);
  PIM_COUNTER(return_wait); PIM_COUNTER(return_service); PIM_COUNTER(merge_wait); PIM_COUNTER(merge_service); PIM_COUNTER(core_wait);
  PIM_COUNTER(admission_block_cycles); PIM_COUNTER(queue_block_cycles); PIM_COUNTER(inflight_block_cycles);
#undef PIM_COUNTER
  if (split) {
    j["accumulator_wait"] = s.accumulator_wait - warm.accumulator_wait;
    j["merge_resource_wait"] = s.merge_resource_wait - warm.merge_resource_wait;
  }
  const auto vector_delta = [](const auto& a, const auto& b) {
    Json out = Json::array(); for (std::size_t i = 0; i < a.size(); ++i) out.push_back(a[i] - (b.empty() ? 0 : b.at(i))); return out;
  };
  j["group_started"] = vector_delta(s.group_started, warm.group_started);
  j["group_completed"] = vector_delta(s.group_completed, warm.group_completed);
  j["lane_returned_bytes"] = vector_delta(s.lane_returned_bytes, warm.lane_returned_bytes);
  j["lane_busy_cycles"] = vector_delta(s.lane_busy_cycles, warm.lane_busy_cycles);
  j["cycles_by_computing"] = Json::object();
  for (const auto& [active, cycles] : s.cycles_by_computing) {
    const auto previous = warm.cycles_by_computing.find(active);
    j["cycles_by_computing"][std::to_string(active)] = cycles -
      (previous == warm.cycles_by_computing.end() ? 0 : previous->second);
  }
  return j;
}
inline Json timeline(const Ticket& t) {
  Json j = {{"group", t.group}, {"return_lane", t.lane}};
  const auto stamp = [](Cycle c) -> Json { return c == unset ? Json(nullptr) : Json(c); };
#define PIM_STAMP(x) j[#x] = stamp(t.x)
  PIM_STAMP(accepted); PIM_STAMP(service_start); PIM_STAMP(compute_start); PIM_STAMP(compute_done);
  PIM_STAMP(buffered); PIM_STAMP(return_start); PIM_STAMP(return_done); PIM_STAMP(merge_start); PIM_STAMP(merge_done); PIM_STAMP(core_completed);
  if (t.split_accumulator) PIM_STAMP(accumulator_ready);
#undef PIM_STAMP
  return j;
}
} // namespace pim::ooo::bounded
