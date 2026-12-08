#pragma once

#include "latency_histogram.h"
#include <array>
#include <cstdint>
#include <deque>
#include <functional>
#include <initializer_list>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <stdexcept>
#include <tuple>
#include <utility>
#include <vector>

namespace pim::mmu {
using u64 = std::uint64_t;
#ifndef PIM_PAGE_TABLE_LEVELS
#define PIM_PAGE_TABLE_LEVELS 4
#endif
inline constexpr unsigned page_table_levels = PIM_PAGE_TABLE_LEVELS;
static_assert(page_table_levels == 4 || page_table_levels == 5);
inline constexpr unsigned psc_levels = page_table_levels - 1;
inline constexpr unsigned virtual_address_bits = 12 + 9 * page_table_levels;

// Immutable, shared instruction footprint. A multi-address PIM instruction
// sends the same page set with every translation request, so owning a fresh
// vector in each request creates millions of redundant allocations and copies.
class SharedVpns {
 public:
  using Container = std::vector<u64>;
  using const_iterator = Container::const_iterator;
  SharedVpns() = default;
  SharedVpns(std::initializer_list<u64> values) { assign(Container(values)); }
  explicit SharedVpns(Container values) { assign(std::move(values)); }
  SharedVpns& operator=(std::initializer_list<u64> values) { assign(Container(values)); return *this; }
  SharedVpns& operator=(const Container& values) { assign(Container(values)); return *this; }
  SharedVpns& operator=(Container&& values) { assign(std::move(values)); return *this; }
  const_iterator begin() const { return get().begin(); }
  const_iterator end() const { return get().end(); }
  bool empty() const { return get().empty(); }
  std::size_t size() const { return get().size(); }
 private:
  std::shared_ptr<const Container> values_;
  static const Container& empty_values() { static const Container empty; return empty; }
  const Container& get() const { return values_ ? *values_ : empty_values(); }
  void assign(Container values) {
    values_ = values.empty() ? std::shared_ptr<const Container>{} :
                               std::make_shared<const Container>(std::move(values));
  }
};

struct CacheConfig { unsigned entries, ways, latency; };
struct Config {
  CacheConfig l1{64, 4, 1}, stlb{1536, 6, 8}, pb{64, 64, 2};
  bool model_itlb = false;
  CacheConfig itlb{128, 8, 1};
  unsigned itlb_mshrs = 4, itlb_ports = 1;
  #if PIM_PAGE_TABLE_LEVELS == 5
  std::array<CacheConfig, psc_levels> psc{{{1, 1, 2}, {2, 2, 2}, {4, 4, 2}, {32, 4, 2}}};
#else
  std::array<CacheConfig, psc_levels> psc{{{2, 2, 2}, {4, 4, 2}, {32, 4, 2}}};
#endif
  unsigned l1_mshrs = 4, stlb_mshrs = 4, ptw_queue_entries = 4, walkers = 4;
  // In shared-PTW mode, walkers counts engines and the two limits count
  // accepted walk contexts and outstanding per-walk step records.
  unsigned ptw_concurrent_walks = 0, ptw_mshr_size = 0;
  unsigned ingress = 32, max_waiters = 32, demand_quota = 8;
  // Zero disables the MMU's independent limit on outstanding PTE lines.
  unsigned psc_latency = 2, memory_latency = 50, memory_slots = 4;
  unsigned l1_ports = 1, pb_ports = 1, stlb_ports = 1;
  unsigned walk_ports = 1, memory_ports = 1, fill_ports = 1;
  bool merge_memory_lines = true;
  bool pwc_leaf_wait_release = false;
  bool l1_stride_compression = false;
  // Counterfactual only: mapped PIM demands hit after real L1 arbitration and
  // lookup latency. CPU demands and shared finite ports remain unchanged.
  bool pim_perfect_l1 = false;
  bool pim_matrix_l1_hit = false; // PIM matrix-only demand, preserving the L1 probe.
  bool pim_perfect_stlb = false;
  bool tlb_oracle_normal_lookup = false;
  bool all_demand_l1_hit = false; // Mapped CPU fetch, CPU data and PIM demand use their normal L1 port.
  std::string pim_pte_cache_hit = "none"; // Actual cache path; never the legacy timer.
  bool stage522_diagnostics = false;
  std::string pim_all_pte_hit = "none";
  unsigned pim_all_pte_hit_latency = 4;
  // Counterfactuals below apply only after a real PIM demand misses the TLBs.
  // PWC means all available non-leaf paging-structure pointers hit, so only
  // the leaf descriptor is read. Real finite-PWC hits still update LRU; only
  // missing depth is synthesized, without inserting synthetic PWC entries.
  // Leaf-PTE hit counterfactuals preserve
  // walker/MMU queues while replacing only the final descriptor's
  // shared-hierarchy service with the selected real cache hit latency.
  bool pim_perfect_pwc = false;
  bool pim_leaf_pte_l1_hit = false;
  bool pim_leaf_pte_l2_hit = false;
  bool pim_leaf_pte_llc_hit = false;
  unsigned pim_leaf_pte_l1_hit_latency = 4;
  unsigned pim_leaf_pte_l2_hit_latency = 14;
  unsigned pim_leaf_pte_llc_hit_latency = 40;
  unsigned walk_context_limit() const { return ptw_concurrent_walks ? ptw_concurrent_walks : walkers; }
  void validate() const;
  static Config read(const std::string& path);
};

struct Entry {
  u64 asid = 0, va = 0, pa = 0;
  unsigned shift = 12;
  bool readable = true, writable = true;
  u64 prefetch_ticket = 0; // audit provenance; not part of the translation tag
  u64 cross_prefetch_ready = ~u64{0};
};

// Shared capacity across page sizes. Probe the candidate set for each supported
// size in parallel. ASID is tagged, not hashed. This is an explicit model choice.
class Cache {
 public:
  explicit Cache(CacheConfig config);
  std::optional<Entry> find(u64 asid, u64 va, bool refresh = true);
  std::optional<Entry> insert(const Entry& entry);
  void erase(const Entry& entry);
  void clear();
  std::size_t size() const;
 private:
  struct Slot { Entry entry; u64 age; };
  CacheConfig config_;
  u64 age_ = 0;
  std::vector<std::vector<Slot>> sets_;
};

struct Descriptor {
  bool present = false, leaf = false;
  u64 address = 0;
  unsigned shift = 0;
  bool readable = true, writable = true;
};

// Real compile-time four/five-level descriptor tree: the walker discovers leaves on PTE returns.
// No page-size oracle is exposed to the request/front-end path.
class PageTable {
 public:
  void map(const Entry& entry);
  void map_at(const Entry& entry, const std::array<u64,page_table_levels>& ptes);
  bool has_root(u64 asid) const { return roots_.count(asid) != 0; }
  u64 root(u64 asid) const;
  Descriptor read(u64 pte_pa) const;
  void freeze() { frozen_ = true; }
  static bool canonical(u64 va);
 private:
  u64 allocate_table();
  // Reserve top 1/16 of the modeled 52-bit PA space for synthetic page tables.
  u64 next_table_ = 0x000F000000000000ULL;
  bool explicit_layout_ = false;
  std::map<u64, u64> roots_;
  std::map<u64, Descriptor> entries_;
  bool frozen_ = false;
};

enum class Kind { Demand, Prefetch };

// Optional asynchronous physical-memory path for page-table cache lines.
// The MMU owns descriptor consumption and same-line coalescing. With no port
// attached, the Stage 2 fixed-latency memory model remains unchanged.
struct MemoryCompletion { u64 line; unsigned service_level = 4; bool forced = false; };
class MemoryPort {
 public:
  virtual ~MemoryPort() = default;
  virtual bool issue(u64 line) = 0;
  virtual bool issue_oracle(u64, unsigned) { throw std::logic_error("PTE oracle requires a capable cache hierarchy"); }
  virtual std::vector<u64> take_completed() = 0;
  virtual std::vector<MemoryCompletion> take_completed_detailed() {
    std::vector<MemoryCompletion> result;
    for (u64 line : take_completed()) result.push_back({line, 4, false});
    return result;
  }
};

struct StrideDescriptor {
  u64 base, stride;
  unsigned count, bytes;
  u64 address(unsigned member) const;
};

struct Request {
  u64 tag, asid, va; Kind kind = Kind::Demand; bool write = false;
  u64 pc = 0, instruction = 0;
  bool pim = false;
  bool ifetch = false;
  // True only for the first address generated from a PIM matrix operand.  It
  // is architectural address-generator metadata, not an inferred oracle.
  bool pim_matrix_base = false;
  unsigned operand_role = 0; // 0 CPU, 1 PIM matrix, 2 PIM vector; ISA metadata
  std::shared_ptr<const StrideDescriptor> stride_descriptor;
  unsigned stride_member = 64; // 2 * source lane + split-page part
  // All 4KB VPNs known from this multi-address instruction. Membership says
  // nothing about translation readiness; suppression is an explicit policy.
  SharedVpns known_instruction_vpns;
  u64 prefetch_ticket = 0;
  Request(u64 tag_ = 0, u64 asid_ = 0, u64 va_ = 0,
          Kind kind_ = Kind::Demand, bool write_ = false)
      : tag(tag_), asid(asid_), va(va_), kind(kind_), write(write_) {}
};
struct PrefetchConfig {
  std::string policy = "none";
  std::string exact_timing = "fixed";
  unsigned cross_distance = 1;
  bool cross_loop_only = false;
  bool cross_disjoint = false;
  std::string scope = "all"; // "pim" excludes CPU training and triggering.
  unsigned distance = 4, queue = 32, outstanding = 4, issue_ports = 1;
  unsigned history = 64, adjacent_latency = 2;
  unsigned fpq_entries = 16, sampler_entries = 64, fdt_threshold = 100;
  unsigned atp_enable_init = 0, atp_select1_init = 0, atp_select2_init = 0;
  bool suppress_known_pim_pages = true;
  // Diagnostic fixtures only. The retention oracle assumes static 4 KiB mappings.
  bool audit_prefetch_lifecycle = false;
  bool retain_evicted_4k = false;
  void validate() const;
};
struct PrefetchAudit {
  u64 ticket = 0, asid = 0, pc = 0, instruction = 0, trigger_va = 0, va = 0;
  u64 generated = 0, issued = ~u64{0}, filled = ~u64{0}, ready = ~u64{0};
  u64 demand_arrived = ~u64{0}, first_use = ~u64{0}, target_occurrence = ~u64{0};
  unsigned shift = 12;
  bool trigger_pim = false;
  unsigned operand_role = 0;
  bool target_known_pim_page = false;
  // Nonexclusive valid demand consumers at the first useful completion. A
  // merged group can contain both the trigger instruction and other demands.
  bool first_use_same_pim_instruction = false, first_use_other_pim_instruction = false;
  bool first_use_cpu = false;
  int free_distance = 0;
  std::string source, outcome = "queued", semantic_outcome = "not_applicable";
  SharedVpns known_instruction_vpns;
};
struct PrefetchTimeline {
  u64 ptw_wait = ~u64{0}, ptw_admitted = ~u64{0}, walk_started = ~u64{0};
  u64 capacity_evicted = ~u64{0};
};

struct PrefetchStats {
  u64 candidates = 0, duplicate = 0, known_demand_duplicate = 0, queue_dropped = 0, invalid = 0;
  u64 issued = 0, walk_requests = 0, adjacent_installs = 0, peak_queue = 0, peak_outstanding = 0;
  u64 atp_tlb_misses = 0, atp_enabled = 0, atp_disabled = 0;
  std::array<u64, 3> atp_selected{}, atp_fpq_hits{}, atp_component_candidates{};
  unsigned atp_enable_counter = 0, atp_select1_counter = 0, atp_select2_counter = 0;
  u64 sbfp_lines = 0, sbfp_free_considered = 0, sbfp_to_pq = 0, sbfp_to_sampler = 0, sbfp_installs = 0;
  u64 sbfp_sampler_hits = 0, sbfp_pq_hits = 0, sbfp_decays = 0;
  std::array<unsigned, 14> sbfp_fdt{};
  u64 base_observations = 0, base_raw_predictions = 0, base_queued_predictions = 0;
  u64 base_evaluated = 0, base_correct = 0, base_wrong = 0;
  u64 base_timely = 0, base_late = 0, base_unresolved = 0;
  u64 exact_confirmed = 0, exact_completed = 0, exact_faults = 0;
  u64 exact_cancelled = 0;
  std::array<u64, 3> exact_batches_at_depth{};
  u64 cross_batches = 0, cross_pb_before_demand = 0, cross_pb_after_submit = 0;
  u64 cross_resident_skips = 0, ideal_pb_fills = 0, ideal_pb_fill_blocked = 0;
};
struct Response {
  u64 tag, va, pa, submitted, completed;
  unsigned page_shift;
  Kind kind;
  bool fault;
  std::string path;
  bool ifetch = false;
};
// One lookup means one actual walker launch, not one merged request. Each
// level is probed once in parallel; level_hits can overlap, deepest_hits cannot.
struct PscStats {
  u64 queries = 0, all_misses = 0;
  std::array<u64, psc_levels> level_hits{}, deepest_hits{}; // root through PD
  void record(unsigned mask) {
    ++queries;
    if (!mask) { ++all_misses; return; }
    unsigned deepest = 0;
    for (unsigned i = 0; i < psc_levels; ++i) if (mask & (1u << i)) {
      ++level_hits[i]; deepest = i;
    }
    ++deepest_hits[deepest];
  }
};
// Output-only, bounded Stage 5.18 diagnostics. No per-event storage. Time
// histograms use bin 0 for zero and bin b>0 for [2^(b-1), 2^b-1].
struct BoundedTime {
  u64 count = 0, sum = 0;
  std::array<u64, 65> bins{};
  void record(u64 cycles) {
    ++count; sum += cycles;
    unsigned bin = 0;
    for (u64 n = cycles; n; n >>= 1) ++bin;
    ++bins[bin];
  }
};
struct RootCauseRequestStats {
  u64 completed = 0, merged = 0, service_sum = 0;
  BoundedTime before_l1_miss, l1_miss_wait, after_acquire_or_merge;
};
struct RootCauseStats {
  // Original operation owner: CPU demand, PIM demand, prefetch. Absorbed
  // operations contribute until merge only; the leader contributes afterward.
  std::array<std::array<u64, 14>, 3> stage_cycles{}, congested_stage_cycles{};
  // Final response path: L1, STLB, PB, walk, fault/other. Only holders counted.
  std::array<std::array<BoundedTime, 5>, 3> holder_time{}, holder_congested_time{};
  std::array<std::array<RootCauseRequestStats, 5>, 3> requests{};
  // Sampled AFTER dispatch, with the same predicate as l1_full_cycles.
  // Index = holders already past a completed STLB miss; 16 is >=16.
  std::array<u64, 17> congested_post_stlb_miss_holders{};
  u64 congested_holder_age_sum = 0;
};
struct MshrWaitStats {
  BoundedTime l1_request_wait, l1_request_capacity_wait, l1_request_noncapacity_wait;
  BoundedTime stlb_operation_wait, stlb_operation_capacity_wait, stlb_operation_noncapacity_wait;
  BoundedTime stlb_holder_time;
};
// Observation only. Disjoint owner roles: CPU, PIM matrix, PIM vector,
// unclassified PIM, prefetch. Merging and promotion never rewrite ownership.
struct LookupAccounting {
  u64 probes = 0, tag_lookups = 0, tag_hits = 0, effective_hits = 0;
  u64 oracle_bypasses = 0, oracle_resolved_misses = 0;
};
struct TranslationAccounting {
  std::array<std::array<LookupAccounting, 2>, 5> lookups{};
  std::array<u64, 5> requests{}, completed{}, merged{}, walk_path{}, merged_walk_path{};
  std::array<u64, 5> completed_walks{}, walk_cycles{};
  // Service levels: DRAM, L1D, L2, LLC, unattributed/fixed backing, legacy timer oracle.
  std::array<std::array<u64, 6>, 5> pte_transactions{}, pte_references{};
  std::array<u64, 6> pte_cpu_consumers{}, pte_pim_consumers{}, pte_shared_consumers{}, forced_transactions{};
};
struct LeafWaitStats {
  // Per logical walk, including late merges into an already in-flight line.
  std::array<u64, 6> held{}, detached{}, upper{}, leaf_returns{};
  u64 eligible_held = 0, releases = 0, releases_completed = 0;
  u64 queued_with_held_leaf = 0;
};

struct GroupStats {
  u64 tagged = 0, hits = 0, allocations = 0, frees = 0, admitted = 0, completed = 0;
  u64 expanded = 0, lookup_blocked = 0, ordinary_entry_cycles = 0, group_entry_cycles = 0;
  u64 member_cycles = 0, lookup_cycles = 0, peak_groups = 0, peak_members = 0, peak_lookups = 0;
};

struct Stats {
  GroupStats group;
  LeafWaitStats leaf_wait;
  u64 itlb_requests = 0, itlb_hits = 0, itlb_misses = 0, itlb_completed = 0;
  u64 itlb_walks = 0, peak_itlb_mshrs = 0, stlb_cross_merges = 0;
  TranslationAccounting accounting;
  std::array<MshrWaitStats, 3> stage522_waits{};
  std::array<std::array<u64, 4>, 3> stage522_probes{}; // L1 lookup/hit, STLB lookup/hit by operation owner
  std::array<u64, 3> pim_all_pte_hit_transactions{};
  RootCauseStats rootcause;
  u64 accepted = 0, rejected = 0, completed = 0, faults = 0;
  u64 l1_hits = 0, pb_hits = 0, stlb_hits = 0, walks = 0;
  u64 psc_hits = 0, pte_references = 0, memory_transactions = 0;
  PscStats psc_all;
  // Disjoint ownership by the original request of the walk leader. Demand
  // upgrades/late merges do not relabel a previously launched query.
  std::array<PscStats, 3> psc_by_origin{}; // CPU demand, PIM demand, prefetch
  // Distinct completed walks with CPU/PIM demand waiters (including late
  // merges and faults), NOT waiter counts. These two cohorts may overlap.
  std::array<PscStats, 2> psc_by_demand_consumer{};
  u64 psc_shared_cpu_pim_walks = 0;
  u64 memory_line_merges = 0, request_merges = 0, late_prefetch_merges = 0;
  u64 pim_perfect_pwc_walks = 0, pim_leaf_pte_l1_hits = 0;
  u64 pim_leaf_pte_l2_hits = 0, pim_leaf_pte_llc_hits = 0;
  u64 memory_port_rejections = 0, memory_latency_sum = 0, memory_latency_max = 0;
  u64 l1_full_cycles = 0, stlb_full_cycles = 0, walker_full_cycles = 0;
  u64 ptw_queue_full_cycles = 0, walker_busy_cycles = 0, walker_saturated_cycles = 0;
  u64 memory_full_cycles = 0, ingress_full_cycles = 0;
  u64 l1_occupancy_sum = 0, stlb_occupancy_sum = 0, ptw_queue_occupancy_sum = 0, walker_occupancy_sum = 0;
  u64 peak_l1 = 0, peak_stlb = 0, peak_ptw_queue = 0, peak_walkers = 0, peak_memory = 0, peak_ingress = 0;
  u64 peak_ptw_mshrs = 0, ptw_mshr_blocked_cycles = 0;
  u64 ptw_queue_enqueues = 0, ptw_queue_wait_count = 0, ptw_queue_wait_sum = 0, ptw_queue_wait_max = 0;
  u64 ptw_admission_wait_count = 0, ptw_admission_wait_sum = 0, ptw_admission_wait_max = 0;
  u64 walk_service_count = 0, walk_service_sum = 0, walk_service_max = 0;
  u64 demand_completed = 0, prefetch_completed = 0, demand_l1_misses = 0;
  u64 demand_walks = 0, prefetch_walks = 0, demand_pte_references = 0, prefetch_pte_references = 0;
  u64 walk_launch_last_cycle = 0, walk_launch_nonincreasing = 0;
  pim::metrics::ExactLatency ptw_admission_wait_samples, ptw_queue_wait_samples, walk_service_samples;
};

struct NeighborhoodConfig {
  bool enabled = false;
  unsigned scan_width = 1, scan_latency = 1;
};
struct NeighborhoodStats {
  u64 line_events = 0, candidates = 0, scanned = 0, updates = 0;
  u64 nonleaf_updates = 0, leaf_completions = 0, faults = 0, levels_advanced = 0;
  u64 walker_holds = 0, resumed_walks = 0, slot_stalls = 0;
  u64 scan_jobs_peak = 0, candidates_peak = 0, scan_cycles = 0;
  std::array<u64, page_table_levels> by_level{};
};

class Model {
 public:
  explicit Model(Config config = {}, MemoryPort* memory_port = nullptr, PrefetchConfig prefetch = {}, NeighborhoodConfig neighborhood = {});
  void map(const Entry& entry) { table_.map(entry); }
  void map_at(const Entry& entry, const std::array<u64,page_table_levels>& ptes) { table_.map_at(entry, ptes); }
  bool submit(Request request);
  void tick();
  void run(u64 maximum_ticks = 1000000);
  bool idle() const { return operations_.empty() && prefetch_queue_.empty() && neighbor_scans_.empty() &&
                             groups_.empty() && !grouped_members_ && !data_lookups_ && ptw_mshrs_.empty(); }
  u64 cycle() const { return cycle_; }
  std::vector<Response> take_completed();
  const Stats& stats() const { return stats_; }
  const NeighborhoodStats& neighborhood_stats() const { return neighbor_stats_; }
  const PrefetchStats& prefetch_stats() const { return prefetch_stats_; }
  const std::deque<PrefetchAudit>& prefetch_audit() const { return prefetch_audit_; }
  const std::deque<PrefetchTimeline>& prefetch_timeline() const { return prefetch_timeline_; }
  void exact_expanded_candidates(const Request& trigger, const std::vector<u64>& addresses,
                                 unsigned ahead);
  bool cross_prefetch_candidate(u64 asid, u64 va);
  void exact_confirm_demand() { ++prefetch_stats_.exact_confirmed; }
  void stop_prefetch();
  void clear_translation_caches(bool l1 = true, bool stlb = true, bool pb = true, bool psc = true);
  // L1 MSHR, STLB MSHR, pending PTW queue, active walks, PTE memory lines.
  std::array<u64, 5> occupancy() const;
  std::size_t ptw_mshr_occupancy() const { return ptw_mshrs_.size(); }
  std::size_t retained_prefetch_entries() const { return retained_prefetch_.size(); }
  u64 itlb_occupancy() const { return itlb_reserved_count_; }
  bool compresses_l1() const { return config_.l1_stride_compression; }
 private:
  enum class State { L1Wait, L1Probe, L1Miss, PBWait, PBProbe, STWait,
    STProbe, STMiss, PTWQueueWait, WalkWait, PSCProbe, MemoryWait, MemoryPending, FillWait, Done, SharedWalkWait, GroupWait };
  static constexpr std::size_t kStateCount = 17;
  struct Waiter {
    Request request; u64 submitted;
    u64 l1_missed = ~u64{0}, downstream_joined = ~u64{0};
    u64 l1_full_at_miss = 0, l1_capacity_wait = 0;
    bool merged = false;
  };
  struct Operation {
    u64 id, asid, va;
    u64 prefetch_leader = 0;
    std::vector<Waiter> waiters;
    State state = State::L1Wait;
    u64 ready = 0, table = 0, ptw_wait_started = 0, ptw_enqueued = 0, walk_started = 0;
    unsigned level = page_table_levels;
    bool neighbor_progress = false;
    unsigned psc_hit_mask = 0; // output-only instrumentation, captured at probe
    unsigned diagnostic_origin = 0;
    unsigned accounting_origin = 0;
    u64 state_since = 0, state_full_since = 0;
    u64 l1_acquired = 0, l1_full_at_acquire = 0;
    u64 stlb_full_at_wait = 0, stlb_acquired = 0;
    bool l1_reserved = false, stlb_reserved = false, walker_reserved = false;
    bool grouped = false, lookup_reserved = false;
    bool eligible_leaf_release = false, leaf_detached = false;
    bool ifetch = false;
    // One subscriber per other L1 MSHR. Each L1 keeps its own waiters until response.
    std::vector<u64> stlb_subscribers;
    bool fault = false;
    bool forced_l1 = false;
    bool forced_stlb = false;
    std::optional<Entry> result;
    std::string path;
    bool demand() const;
  };
  struct MemoryRead {
    u64 line, issued, ready;
    bool forced_leaf_hit = false;
    std::vector<std::pair<u64, u64>> consumers;
    unsigned accounting_origin = 0;
  };
  // PWST information is reused from active walker records, not the ingress.
  struct NeighborProvider { u64 asid, va; unsigned level; };
  struct NeighborScan {
    u64 line, ready;
    std::array<Descriptor, 8> descriptors;
    std::vector<NeighborProvider> providers;
    std::vector<u64> candidates;
    std::size_t next = 0;
  };
  NeighborhoodConfig neighborhood_;
  NeighborhoodStats neighbor_stats_;
  std::deque<NeighborScan> neighbor_scans_;
  bool neighbor_pending(const Operation&) const;
  bool neighbor_match(const Operation&, const NeighborProvider&) const;
  bool neighbor_blocked(const Operation&);
  void capture_neighbor_line(const MemoryRead&);
  void scan_neighbors();
  Config config_;
  PageTable table_;
  Cache l1_, itlb_, stlb_, pb_;
  std::vector<Cache> psc_;
  std::map<u64, Operation> operations_;
  std::array<u64, kStateCount> state_counts_{};
  std::array<std::set<u64>, kStateCount> state_ids_;
  u64 l1_reserved_count_ = 0, stlb_reserved_count_ = 0, walker_reserved_count_ = 0;
  // Each entry refers to one Operation, which stores the VPN, current level
  // and page-table pointer. A merged physical read can serve several entries.
  std::set<u64> ptw_mshrs_;
  u64 held_leaf_pending_ = 0;
  u64 itlb_reserved_count_ = 0;
  using GroupKey = std::pair<u64, u64>; // ASID and dynamic instruction identity
  struct GroupEntry {
    std::shared_ptr<const StrideDescriptor> descriptor;
    u64 born, members = 0, expanded = 0, downstream = 0;
  };
  std::map<GroupKey, GroupEntry> groups_;
  u64 grouped_members_ = 0, data_lookups_ = 0;
  bool can_admit_l1(const Operation&) const;
  void dispatch_group();
  void release_lookup(Operation&, bool downstream);
  u64 post_stlb_holders() const;
  u64 diagnostic_l1_acquired_sum_ = 0;
  std::map<std::pair<u64, u64>, std::set<u64>> l1_leaders_;
  std::map<std::pair<u64, u64>, std::set<u64>> itlb_leaders_;
  std::map<std::pair<u64, u64>, u64> stlb_leaders_;
  std::vector<MemoryRead> memory_;
  MemoryPort* memory_port_ = nullptr;
  std::vector<Response> responses_;
  std::array<unsigned, 11> demand_streak_{};
  u64 cycle_ = 0, next_id_ = 0, outstanding_ = 0;
  Stats stats_;
  PrefetchConfig prefetch_;
  PrefetchStats prefetch_stats_;
  struct Candidate {
    u64 ticket, ready;
    std::optional<Entry> entry;
    std::optional<Request> exact_request = {};
  };
  struct History {
    u64 asid = 0, pc = 0, vpn = 0;
    std::int64_t delta = 0;
    unsigned confidence = 0;
    unsigned role = 0;
  };
  struct FakeEntry { u64 asid = 0, vpn = 0; };
  struct SamplerEntry { u64 asid = 0, vpn = 0; int distance = 0; };
  struct MaspEntry { u64 pc = 0, previous_vpn = 0, age = 0; std::int64_t stride = 0; };
  std::deque<Candidate> prefetch_queue_;
  std::deque<std::pair<u64, u64>> recent_prefetch_;
  std::deque<History> history_;
  std::array<std::deque<FakeEntry>, 3> fpq_;
  std::deque<SamplerEntry> sampler_;
  std::map<u64, std::deque<u64>> h2_history_;
  std::array<std::vector<MaspEntry>, 16> masp_;
  u64 masp_age_ = 0;
  // Exact output-only instrumentation, never predictor input. Keep segmented
  // storage: a monolithic vector temporarily needs both its old and doubled
  // allocation while growing, which can exceed an otherwise sufficient
  // address-space limit on long traces. A deque preserves stable ticket
  // indexing and every audit event without that transient contiguous copy.
  std::deque<PrefetchAudit> prefetch_audit_;
  std::deque<PrefetchTimeline> prefetch_timeline_;
  std::map<std::pair<u64, u64>, Entry> retained_prefetch_;
  std::map<std::pair<u64, u64>, u64> base_occurrences_;
  std::map<std::tuple<u64, u64, u64>, std::vector<u64>> base_pending_;
  u64 prefetch_inflight_ = 0;
  bool prefetch_stopped_ = false;
  void observe_demand(const Request& request);
  void observe_matrix_base(const Request& request);
  void observe_tlb_miss(const Operation& op);
  bool suppress_known_page(const Request& trigger, u64 vpn) const;
  bool candidate(const Request& trigger, u64 va, std::optional<Entry> entry = {},
                 const std::string& source = "", int free_distance = 0,
                 u64 target_occurrence = ~u64{0});
  void service_prefetch(unsigned& fill_used);
  void adjacent(const Operation& op, u64 pte, const Descriptor& descriptor);
  void sbfp_line(const Operation& op, u64 pte, const Descriptor& descriptor);
  void sbfp_sampler_probe(const Operation& op);
  void sbfp_increment(int distance);
  Request prefetch_trigger(const Operation& op) const;
  bool has_pim_demand(const Operation& op) const;
  void fpq_insert(unsigned predictor, const Request& trigger, u64 vpn);
  std::array<std::vector<u64>, 3> atp_predictions(const Request& trigger);
  void insert_pb(const Entry& entry);
  void use_prefetch(u64 ticket, u64 use_cycle, const Operation& op);
  void record_prefetch_consumers(PrefetchAudit& audit, const Operation& op);
  Operation* select(State state, unsigned arbiter, const std::function<bool(const Operation&)>& eligible = {});
  static std::size_t state_index(State state) { return static_cast<std::size_t>(state); }
  void set_state(Operation& operation, State state);
  void finish(Operation& op);
  std::pair<bool, bool> demand_consumers(const Operation& owner) const;
  void allocate_first_level(bool ifetch);
  void handle_shared_miss();
  void start_walks();
  void issue_walk_steps();
  void release_walk_context(Operation& op);
  void consume_pte(Operation& op, u64 address);
  void complete_memory_line(u64 line, unsigned service_level, bool forced);
  void account_memory(const MemoryRead& read, unsigned service_level, bool forced);
  void probe(State waiting, State probing, Cache& cache, unsigned ports, unsigned latency,
             unsigned arbiter, unsigned* fill_used = nullptr);
  std::optional<Entry> perfect_entry(u64 asid, u64 va) const;
  std::optional<Entry> perfect_pwc_entry(u64 asid, u64 va, unsigned& hit_mask) const;
  void record_occupancy();
};
} // namespace pim::mmu
