#include "shared_hierarchy.h"

#include "lru.h"
#include "no.h"

#include <algorithm>
#include <array>
#include <stdexcept>

namespace pim::ooo {
namespace {
void require(bool value, const char* message) { if (!value) throw std::invalid_argument(message); }
bool power_of_two(u64 value) { return value && !(value & (value - 1)); }
u64 line_base(u64 address) { return address & ~u64{63}; }

auto cache_builder(const char* name, const CacheLevelConfig& cfg, champsim::channel* lower,
                   std::vector<champsim::channel*> upper, u64 clock_ps) {
  using builder_type = champsim::cache_builder<champsim::cache_builder_module_type_holder<no>,
                                               champsim::cache_builder_module_type_holder<lru>>;
  return builder_type{}
    .name(name).clock_period(champsim::chrono::picoseconds{clock_ps})
    .sets(cfg.sets).ways(cfg.ways).mshr_size(cfg.mshrs)
    .hit_latency(cfg.hit_latency).fill_latency(cfg.fill_latency)
    .tag_bandwidth(champsim::bandwidth::maximum_type{cfg.tag_ports})
    .fill_bandwidth(champsim::bandwidth::maximum_type{cfg.fill_ports})
    .upper_levels(std::move(upper)).lower_level(lower)
    .reset_prefetch_as_load().reset_virtual_prefetch().set_wq_checks_full_addr();
}

CacheTrafficStats cache_stats(const CACHE& cache) {
  const auto count = [&](const auto& counter, access_type type) {
    return static_cast<u64>(counter.value_or(std::pair{type, std::size_t{0}}, 0));
  };
  CacheTrafficStats result;
  result.oracle_natural_hits = cache.pte_oracle_natural_hits;
  result.oracle_forced_hits = cache.pte_oracle_forced_hits;
  result.oracle_forwards = cache.pte_oracle_forwards;
  result.oracle_merges = cache.pte_oracle_merges;
  result.translation_hits = count(cache.sim_stats.hits, access_type::TRANSLATION);
  result.translation_misses = count(cache.sim_stats.misses, access_type::TRANSLATION);
  result.data_hits = count(cache.sim_stats.hits, access_type::LOAD) + count(cache.sim_stats.hits, access_type::WRITE) + count(cache.sim_stats.hits, access_type::RFO);
  result.data_misses = count(cache.sim_stats.misses, access_type::LOAD) + count(cache.sim_stats.misses, access_type::WRITE) + count(cache.sim_stats.misses, access_type::RFO);
  result.miss_merges = static_cast<u64>(cache.sim_stats.miss_merge.total());
  result.total_miss_latency = static_cast<u64>(std::max(cache.sim_stats.total_miss_latency_cycles, 0L));
  return result;
}

bool channel_idle(const champsim::channel& channel) {
  return channel.RQ.empty() && channel.PQ.empty() && channel.WQ.empty() && channel.returned.empty();
}
}

void MemoryConfig::validate() const {
  for (const auto& level : {l1d, l2, llc}) {
    require(power_of_two(level.sets) && level.ways && level.mshrs && level.hit_latency && level.fill_latency,
            "cache geometry and latency must be positive; sets must be a power of two");
    require(level.tag_ports && level.fill_ports, "cache bandwidth must be positive");
  }
  for (u64 value : std::array<u64, 21>{upper_rq, upper_wq, interconnect_rq, interconnect_wq, dram_rq, dram_wq,
                                      channels, channel_width, rows, columns, ranks, bankgroups, banks, trp, trcd,
                                      tcas, tras, refreshes, clock_ps, data_bus_ps, refresh_us})
    require(value, "memory hierarchy fields must be positive");
  for (u64 value : {channels, channel_width, rows, columns, ranks, bankgroups, banks})
    require(power_of_two(value), "DRAM geometry fields must be powers of two");
  require(columns >= 64 / channel_width && rows >= refreshes, "invalid DRAM burst/refresh geometry");
}

SharedHierarchy::SharedHierarchy(MemoryConfig config)
    : config_(config),
      pte_upper_(config.upper_rq, 0, 0, champsim::data::bits{6}, false),
      data_upper_(config.upper_rq, 0, config.upper_wq, champsim::data::bits{6}, false),
      l1d_l2_(config.interconnect_rq, 0, config.interconnect_wq, champsim::data::bits{6}, false),
      l2_llc_(config.interconnect_rq, 0, config.interconnect_wq, champsim::data::bits{6}, false),
      llc_dram_(config.interconnect_rq, 0, config.interconnect_wq, champsim::data::bits{6}, false),
      l1d_(cache_builder("PIM_SHARED_L1D", config.l1d, &l1d_l2_, {&pte_upper_, &data_upper_}, config.clock_ps)),
      l2_(cache_builder("PIM_SHARED_L2", config.l2, &l2_llc_, {&l1d_l2_}, config.clock_ps)),
      llc_(cache_builder("PIM_SHARED_LLC", config.llc, &llc_dram_, {&l2_llc_}, config.clock_ps)),
      dram_(champsim::chrono::picoseconds{config.data_bus_ps}, champsim::chrono::picoseconds{config.clock_ps},
            config.trp, config.trcd, config.tcas, config.tras, champsim::chrono::microseconds{config.refresh_us},
            {&llc_dram_}, config.dram_rq, config.dram_wq, config.channels, champsim::data::bytes{config.channel_width},
            config.rows, config.columns, config.ranks, config.bankgroups, config.banks, config.refreshes) {
  config_.validate();
  l1d_.pte_cache_level = 1; l2_.pte_cache_level = 2; llc_.pte_cache_level = 3;
  for (champsim::operable* component : {static_cast<champsim::operable*>(&l1d_), static_cast<champsim::operable*>(&l2_),
                                        static_cast<champsim::operable*>(&llc_), static_cast<champsim::operable*>(&dram_)}) {
    component->warmup = false; component->initialize(); component->begin_phase();
  }
}

bool SharedHierarchy::issue(u64 line) {
  return issue_oracle(line, 0);
}

bool SharedHierarchy::issue_oracle(u64 line, unsigned target) {
  require(target <= 3, "invalid PTE oracle target");
  require(!(line & 63), "page-table memory port requires a 64B-aligned line");
  require(!pte_issue_cycle_.count(line), "duplicate PTE line must be coalesced by the MMU");
  champsim::channel::request_type request;
  request.address = champsim::address{line}; request.v_address = request.address;
  request.type = access_type::TRANSLATION; request.cpu = 0; request.is_translated = true;
  request.pte_oracle_target = target;
  if (!pte_upper_.add_rq(request)) { ++stats_.pte_rejected; return false; }
  pte_issue_cycle_[line] = cycle_; ++stats_.pte_issued;
  if (target) { pte_oracle_targets_[line] = target; ++stats_.oracle_issued; }
  return true;
}

std::vector<u64> SharedHierarchy::take_completed() {
  std::vector<u64> result;
  for (const auto& reply : take_completed_detailed()) result.push_back(reply.line);
  return result;
}
std::vector<mmu::MemoryCompletion> SharedHierarchy::take_completed_detailed() {
  std::vector<mmu::MemoryCompletion> result;
  while (!pte_upper_.returned.empty()) {
    const auto& response = pte_upper_.returned.front();
    require(response.pte_service_level <= 3, "invalid PTE return level");
    const u64 line = line_base(pte_upper_.returned.front().address.to<u64>());
    auto it = pte_issue_cycle_.find(line); require(it != pte_issue_cycle_.end(), "unowned PTE hierarchy response");
    const u64 latency = cycle_ - it->second;
    if (pte_oracle_targets_.erase(line)) {
      const auto& response = pte_upper_.returned.front();
      require(response.pte_service_level <= 3, "invalid PTE return level");
      ++stats_.oracle_completed; ++stats_.oracle_return_levels[response.pte_service_level];
      stats_.oracle_forced_returns += response.pte_oracle_forced;
    }
    stats_.pte_latency_sum += latency; stats_.pte_latency_max = std::max(stats_.pte_latency_max, latency);
    stats_.pte_latency_samples.push_back(latency);
    ++stats_.pte_completed; result.push_back({line, response.pte_service_level, response.pte_oracle_forced});
    pte_issue_cycle_.erase(it); pte_upper_.returned.pop_front();
  }
  return result;
}

bool SharedHierarchy::issue_data(const DataRequest& request) {
  require(request.bytes && request.bytes <= 64 && (request.pa & 63) + request.bytes <= 64, "data request must fit one cache line");
  const u64 line = line_base(request.pa);
  auto found = data_transactions_.find(line);
  if (found != data_transactions_.end()) {
    // ChampSim's upper queues cannot merge a load and a write transaction in
    // this standalone harness. Preserve their program-order submission by
    // applying ordinary backpressure until the older transaction returns.
    if (found->second.write != request.write) { ++stats_.data_rejected; return false; }
    found->second.tokens.push_back(request.token); ++stats_.data_merges; return true;
  }
  champsim::channel::request_type packet;
  packet.address = champsim::address{request.pa}; packet.v_address = champsim::address{request.token};
  packet.ip = champsim::address{request.pc}; packet.instr_id = request.instruction; packet.cpu = 0;
  packet.type = request.write ? access_type::WRITE : access_type::LOAD; packet.is_translated = true;
  const bool accepted = request.write ? data_upper_.add_wq(packet) : data_upper_.add_rq(packet);
  if (!accepted) { ++stats_.data_rejected; return false; }
  data_transactions_.emplace(line, DataTransaction{request.write, cycle_, {request.token}});
  ++stats_.data_issued; return true;
}

std::vector<u64> SharedHierarchy::take_data_completed() {
  std::vector<u64> result;
  while (!data_upper_.returned.empty()) {
    const u64 line = line_base(data_upper_.returned.front().address.to<u64>());
    auto it = data_transactions_.find(line); require(it != data_transactions_.end(), "unowned data hierarchy response");
    const u64 latency = cycle_ - it->second.issued;
    stats_.data_latency_sum += latency; stats_.data_latency_max = std::max(stats_.data_latency_max, latency);
    stats_.data_latency_samples.push_back(latency);
    stats_.data_completed += it->second.tokens.size();
    result.insert(result.end(), it->second.tokens.begin(), it->second.tokens.end());
    data_transactions_.erase(it); data_upper_.returned.pop_front();
  }
  return result;
}

void SharedHierarchy::tick() {
  // Lower-to-upper order makes a newly issued request cross at most one
  // component boundary per hierarchy tick while allowing returned fills to be
  // observed by the next upper component.
  dram_._operate(); llc_._operate(); l2_._operate(); l1d_._operate();
  ++cycle_; stats_.cycles = cycle_;
}

PimLocation SharedHierarchy::pim_location(u64 pa) const {
  const auto& mapping = dram_.channels.front().address_mapping;
  const champsim::address address{pa};
  return {static_cast<unsigned>(mapping.get_channel(address)), static_cast<unsigned>(mapping.get_bankgroup(address)),
          static_cast<unsigned>(mapping.channels())};
}

bool SharedHierarchy::idle() const {
  const bool cache_empty = l1d_.MSHR.empty() && l1d_.inflight_fills.empty() && l2_.MSHR.empty() && l2_.inflight_fills.empty() &&
    llc_.MSHR.empty() && llc_.inflight_fills.empty();
  bool dram_empty = true;
  for (const auto& channel : dram_.channels) {
    dram_empty = dram_empty && std::none_of(channel.RQ.begin(), channel.RQ.end(), [](const auto& entry) { return entry.has_value(); }) &&
      std::none_of(channel.WQ.begin(), channel.WQ.end(), [](const auto& entry) { return entry.has_value(); });
  }
  return pte_issue_cycle_.empty() && data_transactions_.empty() && cache_empty && dram_empty &&
    channel_idle(pte_upper_) && channel_idle(data_upper_) && channel_idle(l1d_l2_) && channel_idle(l2_llc_) && channel_idle(llc_dram_);
}

CacheTrafficStats SharedHierarchy::l1d_stats() const { return cache_stats(l1d_); }
void SharedHierarchy::invalidate_for_test(unsigned level, u64 line) {
  require(idle(), "test invalidation requires drained hierarchy");
  require(level >= 1 && level <= 3, "invalid cache level");
  (level == 1 ? l1d_ : level == 2 ? l2_ : llc_).invalidate_entry(champsim::address{line});
}
CacheTrafficStats SharedHierarchy::l2_stats() const { return cache_stats(l2_); }
CacheTrafficStats SharedHierarchy::llc_stats() const { return cache_stats(llc_); }
DramTrafficStats SharedHierarchy::dram_stats() const {
  DramTrafficStats result;
  for (const auto& channel : dram_.channels) {
    result.read_row_hits += channel.sim_stats.RQ_ROW_BUFFER_HIT; result.read_row_misses += channel.sim_stats.RQ_ROW_BUFFER_MISS;
    result.write_row_hits += channel.sim_stats.WQ_ROW_BUFFER_HIT; result.write_row_misses += channel.sim_stats.WQ_ROW_BUFFER_MISS;
    result.congested_cycles += static_cast<u64>(std::max(channel.sim_stats.dbus_cycle_congested, 0L));
    result.congested_events += channel.sim_stats.dbus_count_congested; result.write_queue_full += channel.sim_stats.WQ_FULL;
  }
  return result;
}

} // namespace pim::ooo
