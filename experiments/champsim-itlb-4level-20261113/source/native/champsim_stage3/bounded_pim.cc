#include "bounded_pim.h"
#include <algorithm>
#include <limits>
#include <stdexcept>
#include <tuple>

namespace pim::ooo::bounded {
namespace {
void require(bool condition, const char* message) { if (!condition) throw std::invalid_argument(message); }
Cycle later(Cycle now, Cycle delay) {
  require(delay < unset - now, "PIM timestamp overflow"); return now + delay;
}
}
void Config::validate() const {
  for (auto x : {groups, queue_per_group, result_slots_per_group, max_inflight,
                 admission_interval, compute_cycles, return_lanes, result_bytes,
                 return_beat_bytes, return_beat_cycles, merge_cycles, merge_interval})
    require(x > 0, "bounded PIM capacities/timings must be positive (data_cycles may be zero)");
  require(groups <= 64 && return_lanes <= 64, "bounded PIM topology exceeds supported 64 groups/lanes");
  require(compute_slots_per_group > 0 && compute_slots_per_group <= max_inflight, "invalid compute pipeline capacity");
  require(split_accumulator ? compute_interval > 0 : (compute_interval == 0 && compute_slots_per_group == 1),
          "compute pipeline fields require bounded_v2 with a positive interval");
  require(result_bytes == 128, "PIM ABI requires the full 128-byte dual-ZMM result, including tails");
  require(Cycle(data_cycles) + compute_cycles < std::numeric_limits<unsigned>::max(), "PIM service time overflow");
  (void)return_cycles();
}
unsigned Config::return_cycles() const {
  require(return_beat_bytes && return_beat_cycles, "zero return bandwidth");
  const Cycle beats = (Cycle(result_bytes) + return_beat_bytes - 1) / return_beat_bytes;
  require(beats && beats * return_beat_cycles <= std::numeric_limits<unsigned>::max(), "PIM return time overflow");
  return static_cast<unsigned>(beats * return_beat_cycles);
}
unsigned route_group(unsigned channel, unsigned bankgroup, unsigned channels, unsigned groups) {
  require(channels && groups && channel < channels, "invalid PIM route");
  require(groups % channels == 0 || channels % groups == 0, "groups and channels must divide one another");
  if (groups < channels) return channel % groups;
  const unsigned per_channel = groups / channels;
  return channel * per_channel + bankgroup % per_channel;
}
Backend::Backend(Config config) : config_(config) {
  config_.validate(); groups_.resize(config_.groups); lane_available_.resize(config_.return_lanes);
  stats_.group_started.resize(config_.groups); stats_.group_completed.resize(config_.groups);
  stats_.lane_returned_bytes.resize(config_.return_lanes); stats_.lane_busy_cycles.resize(config_.return_lanes);
}
bool Backend::can_accept(unsigned group) const {
  require(group < groups_.size(), "PIM group out of range");
  const auto blocked = [&](bool value, Cycle& last, Cycle& count) {
    if (value && last != now_) { last = now_; ++count; }
    return value;
  };
  // Counts are per cycle and may overlap; never sum them as a cycle partition.
  const bool ingress = blocked(now_ < next_accept_, admission_block_at_, stats_.admission_block_cycles);
  const bool inflight = blocked(entries_.size() >= config_.max_inflight, inflight_block_at_, stats_.inflight_block_cycles);
  const bool queue = blocked(groups_[group].queue.size() >= config_.queue_per_group, queue_block_at_, stats_.queue_block_cycles);
  return !ingress && !inflight && !queue;
}
std::shared_ptr<Ticket> Backend::accept(Cycle id, unsigned group, unsigned lane, Cycle accumulator_ready) {
  require(now_ > 0 && lane < lane_available_.size() && !entries_.count(id) && can_accept(group), "illegal PIM acceptance");
  auto t = std::make_shared<Ticket>();
  t->id = id; t->order = order_++; t->group = group; t->lane = lane; t->accepted = now_;
  t->split_accumulator = config_.split_accumulator;
  require(accumulator_ready == unset || accumulator_ready <= now_, "future accumulator readiness");
  t->accumulator_ready = config_.split_accumulator ? accumulator_ready : now_;
  entries_.emplace(id, t); groups_[group].queue.push_back(t);
  next_accept_ = later(now_, config_.admission_interval); ++stats_.accepted; peaks(); return t;
}
void Backend::mark_accumulator_ready(const std::shared_ptr<Ticket>& t) {
  require(t && entries_.count(t->id) && entries_.at(t->id) == t, "unowned accumulator notification");
  if (t->accumulator_ready == unset) t->accumulator_ready = now_;
}
unsigned Backend::peaks() {
  Cycle queued = 0, results = 0;
  unsigned computing = 0;
  for (const auto& g : groups_) {
    queued += g.queue.size();
    results += g.results;
    for (const auto& ticket : g.active)
      computing += ticket->compute_start <= now_ && now_ < ticket->compute_done;
  }
  stats_.peak_inflight = std::max(stats_.peak_inflight, Cycle(entries_.size()));
  stats_.peak_queued = std::max(stats_.peak_queued, queued); stats_.peak_results = std::max(stats_.peak_results, results);
  stats_.peak_computing = std::max(stats_.peak_computing, Cycle(computing));
  return computing;
}
void Backend::tick(Cycle now) {
  require(now == now_ + 1, "bounded PIM must tick exactly once per CPU cycle"); now_ = now;
  for (auto& [id, t] : entries_) {
    (void)id;
    if (t->state == State::Returning && t->return_done <= now_) {
      require(groups_[t->group].results > 0, "PIM result slot underflow");
      --groups_[t->group].results; t->state = State::MergeWait;
      stats_.returned_bytes += config_.result_bytes;
      stats_.lane_returned_bytes[t->lane] += config_.result_bytes;
    }
    if (t->state == State::Merging && t->merge_done <= now_) t->state = State::Ready;
  }
  // A full result buffer holds the finished computation in its execution group.
  for (auto& g : groups_) while (!g.active.empty() && g.active.front()->compute_done <= now_ && g.results < config_.result_slots_per_group) {
    auto t = g.active.front(); g.active.pop_front();
    t->buffered = now_; t->state = State::ReturnWait; ++g.results;
  }
  // Oldest eligible result wins within each lane; lanes are independent.
  for (unsigned lane = 0; lane < lane_available_.size(); ++lane) if (lane_available_[lane] <= now_) {
    std::shared_ptr<Ticket> oldest;
    for (const auto& [id, t] : entries_) {
      (void)id;
      if (t->state == State::ReturnWait && t->lane == lane &&
          (!oldest || std::tie(t->buffered, t->order) < std::tie(oldest->buffered, oldest->order))) oldest = t;
    }
    if (oldest) {
      oldest->return_start = now_; oldest->return_done = later(now_, config_.return_cycles());
      oldest->state = State::Returning; lane_available_[lane] = oldest->return_done;
      stats_.lane_busy_cycles[lane] += config_.return_cycles();
    }
  }
  if (next_merge_ <= now_) {
    std::shared_ptr<Ticket> oldest;
    for (const auto& [id, t] : entries_) {
      (void)id;
      if (t->state == State::MergeWait && t->accumulator_ready != unset && (!oldest ||
          std::tie(t->return_done, t->order) < std::tie(oldest->return_done, oldest->order))) oldest = t;
    }
    if (oldest) {
      oldest->merge_start = now_; oldest->merge_done = later(now_, config_.merge_cycles);
      oldest->state = State::Merging; next_merge_ = later(now_, config_.merge_interval);
    }
  }
  for (unsigned i = 0; i < groups_.size(); ++i) {
    auto& g = groups_[i];
    if (g.active.size() < config_.compute_slots_per_group && now_ >= g.next_start && !g.queue.empty()) {
      g.active.push_back(g.queue.front()); g.queue.pop_front(); auto& t = *g.active.back();
      t.service_start = now_; t.compute_start = later(now_, config_.data_cycles);
      t.compute_done = later(t.compute_start, config_.compute_cycles); t.state = State::Computing;
      // Data preparation occupies this group's input path. It cannot overlap
      // another preparation; compute may overlap only within declared slots.
      g.next_start = config_.split_accumulator ? later(t.compute_start, config_.compute_interval) : t.compute_done;
      ++stats_.started; ++stats_.group_started[i];
    }
  }
  ++stats_.cycles_by_computing[peaks()];
}
void Backend::complete(const std::shared_ptr<Ticket>& t) {
  require(t && ready(*t) && t->core_completed == unset && entries_.count(t->id) && entries_.at(t->id) == t,
          "premature or duplicate bounded PIM completion");
  t->core_completed = now_; ++stats_.completed; ++stats_.group_completed[t->group];
  stats_.queue_wait += t->service_start - t->accepted;
  stats_.data_service += t->compute_start - t->service_start;
  stats_.compute_service += t->compute_done - t->compute_start;
  stats_.result_buffer_wait += t->buffered - t->compute_done;
  stats_.return_wait += t->return_start - t->buffered;
  stats_.return_service += t->return_done - t->return_start;
  stats_.merge_wait += t->merge_start - t->return_done;
  if (config_.split_accumulator) {
    const Cycle operands = std::max(t->return_done, t->accumulator_ready);
    require(t->merge_start >= operands, "CPU addition before both operands ready");
    stats_.accumulator_wait += operands - t->return_done;
    stats_.merge_resource_wait += t->merge_start - operands;
  }
  stats_.merge_service += t->merge_done - t->merge_start;
  stats_.core_wait += t->core_completed - t->merge_done;
  entries_.erase(t->id);
}
std::string Backend::reason(const Ticket& t) const {
  switch (t.state) {
    case State::Queued: return "pim_group_queue";
    case State::Computing: return now_ < t.compute_start ? "pim_abstract_data_service" :
      now_ < t.compute_done ? "pim_compute" : "pim_result_buffer";
    case State::ReturnWait: return "pim_return_queue";
    case State::Returning: return "pim_return_transfer";
    case State::MergeWait: return t.accumulator_ready == unset ? "pim_accumulator_RAW" : "pim_merge_queue";
    case State::Merging: return "pim_cpu_merge";
    case State::Ready: return "pim_core_completion";
  }
  throw std::logic_error("unknown bounded PIM state");
}
} // namespace pim::ooo::bounded
