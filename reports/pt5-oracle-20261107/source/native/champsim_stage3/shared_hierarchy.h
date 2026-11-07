#pragma once

#include "cache.h"
#include "dram_controller.h"
#include "layout_config.h"
#include "pim_pipeline.h"
#include "exact_latency.h"

#include <map>
#include <vector>

namespace pim::ooo {

struct CacheLevelConfig {
  unsigned sets, ways, mshrs, hit_latency, fill_latency, tag_ports, fill_ports;
};

struct MemoryConfig {
  LayoutConfig layout;
  bool enabled = false;
  bool pte_shared = true;
  CacheLevelConfig l1d{64, 12, 16, 4, 1, 2, 2};
  CacheLevelConfig l2{2048, 16, 32, 14, 1, 2, 2};
  CacheLevelConfig llc{16384, 16, 64, 40, 1, 2, 2};
  unsigned upper_rq = 64, upper_wq = 64, interconnect_rq = 64, interconnect_wq = 64;
  unsigned dram_rq = 64, dram_wq = 64, channels = 2, channel_width = 8;
  unsigned rows = 32768, columns = 1024, ranks = 2, bankgroups = 8, banks = 4;
  unsigned trp = 30, trcd = 30, tcas = 30, tras = 64, refreshes = 8192;
  u64 clock_ps = 500, data_bus_ps = 500, refresh_us = 64000;
  void validate() const;
};

struct HierarchyStats {
  u64 oracle_issued = 0, oracle_completed = 0, oracle_forced_returns = 0;
  std::array<u64, 4> oracle_return_levels{}; // 0 DRAM, 1 L1D, 2 L2, 3 LLC.
  u64 cycles = 0, pte_issued = 0, pte_completed = 0, pte_rejected = 0;
  u64 data_issued = 0, data_completed = 0, data_rejected = 0, data_merges = 0;
  u64 pte_latency_sum = 0, pte_latency_max = 0, data_latency_sum = 0, data_latency_max = 0;
  ExactLatency pte_latency_samples, data_latency_samples;
};

struct CacheTrafficStats {
  u64 oracle_natural_hits = 0, oracle_forced_hits = 0, oracle_forwards = 0, oracle_merges = 0;
  u64 translation_hits = 0, translation_misses = 0;
  u64 data_hits = 0, data_misses = 0, miss_merges = 0;
  u64 total_miss_latency = 0;
};

struct DramTrafficStats {
  u64 read_row_hits = 0, read_row_misses = 0, write_row_hits = 0, write_row_misses = 0;
  u64 congested_cycles = 0, congested_events = 0, write_queue_full = 0;
};

// A real ChampSim CACHE/MEMORY_CONTROLLER chain used by the Stage 3.5
// compute-slice harness. Page-table and ordinary CPU-data requests use
// independent finite input channels but share every cache and DRAM resource.
class SharedHierarchy final : public mmu::MemoryPort, public DataPort {
 public:
  explicit SharedHierarchy(MemoryConfig config);
  bool issue(u64 line) final;
  bool issue_oracle(u64 line, unsigned target) final;
  std::vector<u64> take_completed() final;
  std::vector<mmu::MemoryCompletion> take_completed_detailed() final;
  bool issue_data(const DataRequest& request) final;
  std::vector<u64> take_data_completed() final;
  PimLocation pim_location(u64 pa) const final;
  void tick();
  bool idle() const;
  const HierarchyStats& stats() const { return stats_; }
  CacheTrafficStats l1d_stats() const;
  CacheTrafficStats l2_stats() const;
  CacheTrafficStats llc_stats() const;
  DramTrafficStats dram_stats() const;
  void invalidate_for_test(unsigned level, u64 line);
  MEMORY_CONTROLLER& layout_memory() { return dram_; }

 private:
  struct DataTransaction {
    bool write = false;
    u64 issued = 0;
    std::vector<u64> tokens;
  };

  MemoryConfig config_;
  champsim::channel pte_upper_, data_upper_, l1d_l2_, l2_llc_, llc_dram_;
  CACHE l1d_, l2_, llc_;
  MEMORY_CONTROLLER dram_;
  u64 cycle_ = 0;
  std::map<u64, u64> pte_issue_cycle_;
  std::map<u64, unsigned> pte_oracle_targets_;
  std::map<u64, DataTransaction> data_transactions_;
  HierarchyStats stats_;
};

} // namespace pim::ooo
