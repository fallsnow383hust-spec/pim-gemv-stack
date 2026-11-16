#pragma once
#include <cstdint>
#include <deque>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace pim::ooo::bounded {
using Cycle = std::uint64_t;
constexpr Cycle unset = ~Cycle{0};
// All times are CPU cycles (500 ps in the existing harness). This is an
// abstract service model, NOT a second DRAM controller or DDR5 emulation.
struct Config {
  bool split_accumulator = false; // bounded_v2 only; old profiles keep their timing.
  unsigned compute_interval = 0, compute_slots_per_group = 1;
  unsigned groups = 2, queue_per_group = 16, result_slots_per_group = 2;
  unsigned max_inflight = 64, admission_interval = 1;
  unsigned data_cycles = 0, compute_cycles = 96;
  unsigned return_lanes = 2, result_bytes = 128;
  unsigned return_beat_bytes = 128, return_beat_cycles = 10;
  unsigned merge_cycles = 4, merge_interval = 1;
  void validate() const;
  unsigned return_cycles() const;
};
enum class State { Queued, Computing, ReturnWait, Returning, MergeWait, Merging, Ready };
struct Ticket {
  Cycle id = 0, order = 0;
  unsigned group = 0, lane = 0;
  State state = State::Queued;
  Cycle accepted = unset, service_start = unset, compute_start = unset, compute_done = unset;
  Cycle buffered = unset, return_start = unset, return_done = unset;
  Cycle merge_start = unset, merge_done = unset, core_completed = unset;
  Cycle accumulator_ready = unset;
  bool split_accumulator = false;
};
struct Stats {
  Cycle accepted = 0, started = 0, completed = 0, returned_bytes = 0;
  Cycle queue_wait = 0, data_service = 0, compute_service = 0, result_buffer_wait = 0;
  Cycle return_wait = 0, return_service = 0, merge_wait = 0, merge_service = 0, core_wait = 0;
  Cycle accumulator_wait = 0, merge_resource_wait = 0;
  Cycle peak_inflight = 0, peak_queued = 0, peak_results = 0;
  Cycle peak_computing = 0;
  std::map<unsigned, Cycle> cycles_by_computing;
  Cycle admission_block_cycles = 0, queue_block_cycles = 0, inflight_block_cycles = 0;
  std::vector<Cycle> group_started, group_completed, lane_returned_bytes, lane_busy_cycles;
};
// Route is derived from the real DRAM decoder by the caller. No free-engine
// selection. One/two/four groups change compute only, not return-lane count.
unsigned route_group(unsigned channel, unsigned bankgroup, unsigned channels, unsigned groups);
class Backend {
 public:
  explicit Backend(Config config);
  void tick(Cycle now);
  bool can_accept(unsigned group) const;
  std::shared_ptr<Ticket> accept(Cycle id, unsigned group, unsigned lane, Cycle accumulator_ready = unset);
  void mark_accumulator_ready(const std::shared_ptr<Ticket>& ticket);
  bool ready(const Ticket& ticket) const { return ticket.state == State::Ready; }
  void complete(const std::shared_ptr<Ticket>& ticket);
  bool idle() const { return entries_.empty(); }
  std::string reason(const Ticket& ticket) const;
  const Stats& stats() const { return stats_; }
  const Config& config() const { return config_; }
 private:
  struct Group {
    std::deque<std::shared_ptr<Ticket>> queue;
    std::deque<std::shared_ptr<Ticket>> active;
    Cycle next_start = 0;
    unsigned results = 0;
  };
  Config config_;
  std::vector<Group> groups_;
  std::vector<Cycle> lane_available_;
  std::map<Cycle, std::shared_ptr<Ticket>> entries_;
  Cycle now_ = 0, next_accept_ = 0, next_merge_ = 0, order_ = 0;
  mutable Stats stats_;
  mutable Cycle admission_block_at_ = unset, queue_block_at_ = unset, inflight_block_at_ = unset;
  unsigned peaks();
};
} // namespace pim::ooo::bounded
