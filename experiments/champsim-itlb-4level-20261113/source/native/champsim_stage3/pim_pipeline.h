#pragma once
#include "mmu.h"
#include "exact_latency.h"
#include "bounded_pim.h"
#include <stdexcept>
#include <array>
#include <map>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

namespace pim::ooo {
using mmu::u64;
constexpr u64 NEVER = ~u64{0};
enum class Kind { Alu, Load, Store, Pim };
bool is_amx_opcode(const std::string& opcode);
struct AmxTiming {
  unsigned latency = 1, initiation_interval = 1;
  std::string unit;
};
struct Config {
  std::string execution_model = "legacy_fixed";
  bounded::Config bounded_backend;
  unsigned translation_queue = 32, ready_queue = 32, data_ports = 1;
  unsigned latency = 32, initiation_interval = 1, engines = 1, inflight = 64;
  unsigned cpu_memory_latency = 1;
  bool early_translation = true, ideal_translation = false;
  bool perfect_l1 = false;
  bool pim_perfect_l1 = false;
  bool pim_perfect_stlb = false;
  bool tlb_oracle_normal_lookup = false;
  bool stage524_diagnostics = false;
  std::string pim_pte_cache_hit = "none";
  std::string pim_address_mode = "expanded"; // matrix_base_vector or matrix_base_only
  bool stage522_diagnostics = false;
  std::string pim_all_pte_hit = "none"; // l1d, l2, llc; all required descriptors
  unsigned pim_all_pte_hit_latency = 4;
  bool pim_perfect_pwc = false;
  bool pim_leaf_pte_l1_hit = false;
  bool pim_leaf_pte_l2_hit = false;
  bool pim_leaf_pte_llc_hit = false;
  unsigned pim_leaf_pte_l1_hit_latency = 4;
  unsigned pim_leaf_pte_l2_hit_latency = 14;
  unsigned pim_leaf_pte_llc_hit_latency = 40;
  // Ideal-coherence timing is separate from a real cache-flush protocol.
  std::string memory_ordering = "legacy_conservative";
  // Empty for legacy traces. Memory AMX latency is post-cache/DRAM overhead.
  std::map<std::string, AmxTiming> amx_timing;
  mmu::PrefetchConfig prefetch;
  mmu::NeighborhoodConfig neighborhood;
  bool bounded() const { return execution_model == "bounded_v1" || execution_model == "bounded_v2"; }
  bool split_pim() const { return execution_model == "bounded_v2"; }
  void validate() const;
};
struct DataRequest { u64 token, pa, pc, instruction; unsigned bytes; bool write; };
struct PimLocation { unsigned channel, bankgroup, channels; };
class DataPort {
 public:
  virtual ~DataPort() = default;
  virtual bool issue_data(const DataRequest& request) = 0;
  virtual std::vector<u64> take_data_completed() = 0;
  virtual PimLocation pim_location(u64) const { throw std::logic_error("PIM backend requires a DRAM address decoder"); }
};
struct Access {
  u64 va, pa = 0;
  unsigned bytes;
  bool write = false, returned = false, fault = false;
  u64 submitted = NEVER, completed = NEVER, submission_order = NEVER;
  unsigned page_shift = 0;
  std::string path;
  int column = -1;
  unsigned stride_member = 64;
};
struct DataAccess {
  u64 token = 0, pa = 0;
  unsigned bytes = 0;
  bool write = false;
  u64 submitted = NEVER, completed = NEVER;
};
struct CpuOperand {
  u64 va = 0;
  unsigned bytes = 1;
  bool write = false;
};
struct CrossPimHint {
  u64 id, pc, asid, matrix, vector, stride;
  unsigned rows, columns;
};

struct Record {
  std::shared_ptr<bounded::Ticket> bounded_ticket;
  u64 id = 0, pc = 0, asid = 0;
  Kind kind = Kind::Alu;
  u64 matrix = 0, vector = 0, stride = 0, cpu_va = 0;
  bool matrix_row_major = false;
  u64 matrix_row_stride = 0; // layout config; r10 in the row-major extension
  unsigned valid_m = 32, valid_k = 32, cpu_bytes = 0, address_sources = 0;
  unsigned alu_latency = 1; // only overridden by explicitly synthetic unit tests
  std::string cpu_opcode;
  unsigned amx_rows = 0, amx_col_bytes = 0, amx_reduction_pairs = 0;
  std::vector<CpuOperand> cpu_operands;
  std::vector<Access> addresses;
  // Complete operand footprint for ordering ONLY in base-address experiments.
  // These are not MMU requests and never train/fill a TLB or a prefetcher.
  std::vector<Access> ordering_addresses;
  // Stage537: bounded per-instruction 4KiB mapping reuse, no global oracle.
  std::vector<unsigned> footprint_translation;
  bool full_page_translation = false;
  mmu::SharedVpns known_vpns;
  std::shared_ptr<const mmu::StrideDescriptor> stride_descriptor;
  std::vector<DataAccess> data_accesses;
  std::vector<int> physical_sources, physical_destinations;
  std::vector<u64> producers;
  u64 dispatched = NEVER, renamed = NEVER, address_ready = NEVER, data_ready = NEVER;
  u64 translation_issue_start = NEVER, translation_issue_done = NEVER;
  u64 translations_done = NEVER, ready_queued = NEVER, issued = NEVER, completed = NEVER, retired = NEVER;
  u64 translation_only_wait = 0, raw_only_wait = 0, joint_wait = 0;
  unsigned next_address = 0, returned = 0, next_data = 0, data_returned = 0, engine = 0;
  u64 exact_targets = 0;
  unsigned exact_adaptive_depth = 0;
  std::optional<CrossPimHint> cross_hint;
  bool tq = false, rq = false, running = false, fault = false;
  bool memory() const { return kind != Kind::Alu; }
  bool amx() const { return is_amx_opcode(cpu_opcode); }
  void expand(const std::string& mode = "expanded");
};
struct TranslationSourceStats {
  u64 requests = 0, completed = 0;
  u64 l1_hits = 0, pb_hits = 0, stlb_hits = 0, stlb_misses = 0;
  u64 service_cycles_sum = 0, service_cycles_max = 0;
};
struct TranslationRoleStats {
  u64 requests = 0, completed = 0;
  u64 l1_hits = 0, pb_hits = 0, stlb_hits = 0, stlb_misses = 0;
  u64 service_cycles_sum = 0, service_cycles_max = 0;
  ExactLatency service_samples;
};
struct PimCriticalStats {
  u64 instructions = 0, matrix = 0, vector = 0, matrix_base = 0, matrix_base_unique = 0;
  u64 matrix_base_slowest_gap_sum = 0, matrix_base_slowest_gap_max = 0;
  std::array<u64, 32> matrix_columns{};
  u64 submission_wait_sum = 0, submission_wait_max = 0;
  u64 service_sum = 0, service_max = 0;
  u64 all_translation_sum = 0, all_translation_max = 0;
  u64 slowest_gap_sum = 0, slowest_gap_max = 0;
  ExactLatency submission_wait_samples, service_samples;
  ExactLatency all_translation_samples, slowest_gap_samples;
  std::map<std::string, u64> paths;
};
struct PimInstructionStats {
  u64 completed = 0;
  u64 address_to_complete_sum = 0, address_to_complete_max = 0;
  u64 translation_to_issue_sum = 0, translation_to_issue_max = 0;
  u64 translation_to_complete_sum = 0, translation_to_complete_max = 0;
  ExactLatency address_to_complete_samples, translation_to_issue_samples, translation_to_complete_samples;
};
struct Stats {
  u64 peak_product_reservations = 0, product_capacity_block_cycles = 0;
  u64 stage522_ordering_ranges = 0;
  u64 admitted = 0, issued_pim = 0, translation_requests = 0, translation_responses = 0;
  u64 data_requests = 0, data_responses = 0, data_port_rejections = 0;
  u64 peak_tq = 0, peak_rq = 0, peak_inflight = 0;
  u64 tq_full_cycles = 0, rq_full_cycles = 0, engine_blocked_cycles = 0;
  u64 dtlb_request_slots = 0, dtlb_ingress_block_cycles = 0, translation_groups_started = 0;
  u64 cross_demand_groups = 0, cross_same_page_skips = 0, cross_submitted_target_skips = 0;
  u64 cross_repeated_target_skips = 0;
  std::map<std::string, u64> tq_entry_cycles, tq_blocked_entry_cycles;
  std::map<std::string, u64> cpu_tq_entry_cycles, pim_tq_entry_cycles;
  u64 cpu_instructions = 0, cpu_memory_instructions = 0, pim_instructions = 0;
  std::map<std::string, u64> amx_opcode_issues;
  u64 amx_resource_blocked_cycles = 0;
  TranslationSourceStats cpu_translation, pim_translation;
  TranslationRoleStats pim_matrix_base_translation;
  PimCriticalStats pim_critical;
  PimInstructionStats pim_isa;
};
class Pipeline {
 public:
  Pipeline(Config config = {}, mmu::Config mmu_config = {}, mmu::MemoryPort* pte_memory = nullptr, DataPort* data_memory = nullptr);
  Pipeline(const Pipeline&) = delete;
  Pipeline& operator=(const Pipeline&) = delete;
  void map(const mmu::Entry& entry);
  void map_at(const mmu::Entry& entry, const std::array<u64,mmu::page_table_levels>& ptes);
  void begin_cycle(u64 now);
  bool submit_ifetch(u64 tag, u64 asid, u64 pc);
  std::vector<mmu::Response> take_ifetch_responses();
  void finish_cycle();
  bool can_admit(const Record& record) const;
  void admit(const std::shared_ptr<Record>& record);
  void observe(Record& record, bool address_ready, bool all_sources_ready);
  bool sources_ready_for_issue(const Record& record, bool addresses, bool all) const;
  bool can_issue(const Record& record) const;
  unsigned issue(Record& record);
  bool can_complete(const Record& record) const;
  void complete(Record& record);
  void retire(Record& record);
  void dispatch_blocked() { dispatch_blocked_ = true; }
  std::string head_reason(const Record& record) const;
  const Stats& stats() const { return stats_; }
  const mmu::Stats& mmu_stats() const { return mmu_.stats(); }
  const mmu::NeighborhoodStats& neighborhood_stats() const { return mmu_.neighborhood_stats(); }
  std::array<u64,5> mmu_occupancy() const { return mmu_.occupancy(); }
  std::size_t ptw_mshr_occupancy() const { return mmu_.ptw_mshr_occupancy(); }
  u64 itlb_occupancy() const { return mmu_.itlb_occupancy(); }
  const mmu::PrefetchStats& prefetch_stats() const { return mmu_.prefetch_stats(); }
  const std::deque<mmu::PrefetchAudit>& prefetch_audit() const { return mmu_.prefetch_audit(); }
  void stop_prefetch() { mmu_.stop_prefetch(); }
  bool drained() const;
  bool ideal() const { return config_.ideal_translation; }
  const bounded::Stats& bounded_stats() const { return bounded_backend_->stats(); }
 private:
  Config config_;
  std::unique_ptr<bounded::Backend> bounded_backend_;
  unsigned dtlb_request_width_ = 1;
  mmu::Model mmu_;
  std::vector<mmu::Response> fetch_responses_;
  DataPort* data_memory_ = nullptr;
  mmu::PageTable ideal_table_;
  std::map<u64, std::shared_ptr<Record>> records_;
  std::map<u64, u64> cross_targets_;
  std::unordered_map<u64, std::pair<u64, unsigned>> pending_;
  std::unordered_map<u64, std::pair<u64, unsigned>> pending_data_;
  std::vector<std::pair<u64, unsigned>> perfect_pending_;
  std::vector<u64> next_engine_issue_;
  std::map<std::string, u64> next_amx_issue_;
  u64 now_ = 0, next_tag_ = 0, next_data_tag_ = 1, next_submission_order_ = 0;
  u64 tq_ = 0, rq_ = 0, running_ = 0, translation_owner_ = 0, last_data_record_ = 0;
  u64 product_reservations_ = 0;
  mutable bool product_capacity_blocked_ = false;
  bool dispatch_blocked_ = false, rq_blocked_ = false, engine_blocked_ = false;
  mutable bool amx_blocked_ = false;
  Stats stats_;
  // Pointers cache stable std::map values; lazy insertion preserves absent keys.
  bool fast_stats_ = true;
  std::array<std::array<u64*, 8>, 4> tq_counter_cache_{};
  void count_tq(unsigned bank, unsigned reason);
  void response(Record& record, unsigned index, const mmu::Response& response);
  void predict_cross(const Record& trigger, const CrossPimHint& future);
  void prepare_data(Record& record);
  bool data_done(const Record& record) const;
  bool store_visible(const Record& record) const;
  mmu::Response ideal_response(const Record& record, const Access& address) const;
  bool store_order_ready(const Record& record) const;
  const AmxTiming* amx_timing(const Record& record) const;
  std::pair<unsigned, unsigned> bounded_route(const Record& record) const;
};
} // namespace pim::ooo
