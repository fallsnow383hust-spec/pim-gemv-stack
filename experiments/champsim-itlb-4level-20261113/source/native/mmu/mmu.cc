#include "mmu.h"

#include <algorithm>
#include <fstream>
#include <iterator>
#include <limits>
#include <stdexcept>

namespace pim::mmu {
namespace {
u64 base(u64 address, unsigned shift) { return address & ~((u64{1} << shift) - 1); }
unsigned level_shift(unsigned level) { return 12 + 9 * (level - 1); }
void require(bool condition, const char* message) { if (!condition) throw std::invalid_argument(message); }
unsigned accounting_origin(const Request& r) {
  if (r.kind == Kind::Prefetch) return 4;
  if (!r.pim) return 0;
  return r.operand_role == 1 ? 1 : r.operand_role == 2 ? 2 : 3;
}
}

u64 StrideDescriptor::address(unsigned member) const {
  const u64 limit = std::numeric_limits<u64>::max();
  require(count && count <= 32 && bytes && bytes <= 64 && stride && member < 2 * count,
          "invalid matrix stride/member");
  require(base <= limit - (bytes - 1) &&
          (count == 1 || stride <= (limit - base - (bytes - 1)) / (count - 1)), "matrix stride overflow");
  const u64 first = base + (member / 2) * stride;
  if ((member & 1) == 0) return first;
  require((first & 4095) + bytes > 4096, "second fragment of a single-page operand");
  return (first & ~u64{4095}) + 4096;
}

void Config::validate() const {
  require(pim_pte_cache_hit == "none" || pim_pte_cache_hit == "l1d" ||
          pim_pte_cache_hit == "l2" || pim_pte_cache_hit == "llc", "unknown hierarchical PTE target");
  require(pim_all_pte_hit == "none" || pim_all_pte_hit == "l1d" ||
          pim_all_pte_hit == "l2" || pim_all_pte_hit == "llc", "unknown PTE ideal cache level");
  require(pim_all_pte_hit_latency > 0, "PTE ideal hit latency must be positive");
  require((ptw_concurrent_walks == 0) == (ptw_mshr_size == 0),
          "shared PTW requires both a walk concurrency limit and an MSHR size");
  require(!ptw_concurrent_walks || walkers == 1, "shared PTW uses one engine");
  auto caches = std::vector<CacheConfig>{l1, stlb, pb, itlb};
  caches.insert(caches.end(), psc.begin(), psc.end());
  for (auto cache : caches)
    require(cache.entries && cache.ways && cache.entries % cache.ways == 0 && cache.latency,
            "cache capacity/ways/latency must be positive and divisible");
  for (auto n : {l1_mshrs, itlb_mshrs, itlb_ports, stlb_mshrs, ptw_queue_entries, walkers, ingress, max_waiters, demand_quota,
                 psc_latency, memory_latency, l1_ports, pb_ports,
                 stlb_ports, walk_ports, memory_ports, fill_ports, pim_leaf_pte_l1_hit_latency,
                 pim_leaf_pte_l2_hit_latency, pim_leaf_pte_llc_hit_latency})
    require(n > 0, "resource sizes and latencies must be positive");
}

Config Config::read(const std::string& path) {
  Config c;
  std::map<std::string, unsigned*> keys{
    {"l1_entries", &c.l1.entries}, {"l1_ways", &c.l1.ways}, {"l1_latency", &c.l1.latency},
    {"stlb_entries", &c.stlb.entries}, {"stlb_ways", &c.stlb.ways}, {"stlb_latency", &c.stlb.latency},
    {"pb_entries", &c.pb.entries}, {"pb_ways", &c.pb.ways}, {"pb_latency", &c.pb.latency},
    {"pml4_entries", &c.psc[0 + page_table_levels - 4].entries}, {"pml4_ways", &c.psc[0 + page_table_levels - 4].ways},
    {"pdp_entries", &c.psc[1 + page_table_levels - 4].entries}, {"pdp_ways", &c.psc[1 + page_table_levels - 4].ways},
    {"pd_entries", &c.psc[2 + page_table_levels - 4].entries}, {"pd_ways", &c.psc[2 + page_table_levels - 4].ways},
    {"l1_mshrs", &c.l1_mshrs}, {"stlb_mshrs", &c.stlb_mshrs},
    {"ptw_queue_entries", &c.ptw_queue_entries}, {"walkers", &c.walkers},
    {"ingress", &c.ingress}, {"max_waiters", &c.max_waiters}, {"demand_quota", &c.demand_quota},
    {"psc_latency", &c.psc_latency}, {"memory_latency", &c.memory_latency},
    {"memory_slots", &c.memory_slots}, {"l1_ports", &c.l1_ports}, {"pb_ports", &c.pb_ports},
    {"stlb_ports", &c.stlb_ports}, {"walk_ports", &c.walk_ports},
    {"memory_ports", &c.memory_ports}, {"fill_ports", &c.fill_ports}};
  if constexpr (page_table_levels == 5) {
    keys.emplace("pml5_entries", &c.psc[0].entries);
    keys.emplace("pml5_ways", &c.psc[0].ways);
  }
  const std::map<std::string, unsigned*> optional_keys{
    {"ptw_concurrent_walks", &c.ptw_concurrent_walks}, {"ptw_mshr_size", &c.ptw_mshr_size},
    {"itlb_entries", &c.itlb.entries}, {"itlb_ways", &c.itlb.ways}, {"itlb_latency", &c.itlb.latency},
    {"itlb_mshrs", &c.itlb_mshrs}, {"itlb_ports", &c.itlb_ports}};
  std::ifstream input(path);
  require(input.good(), "cannot open config");
  std::string key;
  u64 value;
  std::map<std::string, bool> seen;
  while (input >> key) {
    require(static_cast<bool>(input >> value), "missing or invalid config value");
    require(!seen[key], "duplicate config key");
    seen[key] = true;
    require(value <= std::numeric_limits<unsigned>::max(), "config integer overflow");
    if (key == "model_itlb") {
      require(value <= 1, "model_itlb must be boolean");
      c.model_itlb = value != 0;
    } else if (key == "pwc_leaf_wait_release") {
      require(value <= 1, "pwc_leaf_wait_release must be boolean");
      c.pwc_leaf_wait_release = value != 0;
    } else if (key == "l1_stride_compression") {
      require(value <= 1, "l1_stride_compression must be boolean");
      c.l1_stride_compression = value != 0;
    } else if (key == "all_demand_l1_hit") {
      require(value <= 1, "all_demand_l1_hit must be boolean");
      c.all_demand_l1_hit = value != 0;
    } else if (key == "pim_matrix_l1_hit") {
      require(value <= 1, "pim_matrix_l1_hit must be boolean");
      c.pim_matrix_l1_hit = value != 0;
    } else if (auto it = optional_keys.find(key); it != optional_keys.end()) {
      *it->second = static_cast<unsigned>(value);
    } else if (key == "merge_memory_lines") {
      require(value <= 1, "merge_memory_lines must be boolean");
      c.merge_memory_lines = value != 0;
    } else {
      auto it = keys.find(key);
      require(it != keys.end(), "unknown config key");
      *it->second = static_cast<unsigned>(value);
    }
  }
  require(input.eof(), "malformed config");
  require(seen.count("merge_memory_lines"), "missing merge_memory_lines");
  for (const auto& key : keys) require(seen.count(key.first), "incomplete config");
  c.validate();
  return c;
}

Cache::Cache(CacheConfig config) : config_(config) {
  require(config.entries && config.ways && config.entries % config.ways == 0, "bad cache geometry");
  sets_.resize(config.entries / config.ways);
}
std::optional<Entry> Cache::find(u64 asid, u64 va, bool refresh) {
  // PSC uses shifts 39/30/21; TLB uses 30/21/12. Unsupported tags cannot match.
  for (unsigned shift = 12; shift < virtual_address_bits; shift += 9) {
    auto& set = sets_[(va >> shift) % sets_.size()];
    for (auto& slot : set)
      if (slot.entry.asid == asid && slot.entry.shift == shift && slot.entry.va == base(va, shift)) {
        if (refresh) slot.age = ++age_;
        return slot.entry;
      }
  }
  return std::nullopt;
}
std::optional<Entry> Cache::insert(const Entry& entry) {
  auto& set = sets_[(entry.va >> entry.shift) % sets_.size()];
  for (auto& slot : set)
    if (slot.entry.asid == entry.asid && slot.entry.va == entry.va && slot.entry.shift == entry.shift) {
      auto old = slot.entry; slot = {entry, ++age_};
      return old;
    }
  if (set.size() == config_.ways) {
    auto it = std::min_element(set.begin(), set.end(), [](auto& a, auto& b) { return a.age < b.age; });
    auto old = it->entry; *it = {entry, ++age_}; return old;
  }
  set.push_back({entry, ++age_}); return {};
}
void Cache::erase(const Entry& entry) {
  auto& set = sets_[(entry.va >> entry.shift) % sets_.size()];
  set.erase(std::remove_if(set.begin(), set.end(), [&](auto& slot) {
    return slot.entry.asid == entry.asid && slot.entry.va == entry.va && slot.entry.shift == entry.shift;
  }), set.end());
}
void Cache::clear() { for (auto& set : sets_) set.clear(); }
std::size_t Cache::size() const { std::size_t n = 0; for (auto& set : sets_) n += set.size(); return n; }

bool PageTable::canonical(u64 va) {
  constexpr unsigned sign = virtual_address_bits - 1;
  return (va >> sign) == 0 || (va >> sign) == (std::numeric_limits<u64>::max() >> sign);
}
u64 PageTable::allocate_table() { u64 result = next_table_; next_table_ += 4096; return result; }
void PageTable::map(const Entry& e) {
  require(!explicit_layout_, "cannot mix native and legacy page-table layouts");
  require(!frozen_, "mapping is immutable after first accepted request; shootdown not modeled");
  require(e.shift == 12 || e.shift == 21 || e.shift == 30, "unsupported page size");
  require(canonical(e.va), "noncanonical VA");
  require(base(e.va, e.shift) == e.va && base(e.pa, e.shift) == e.pa, "unaligned mapping");
  require(e.pa < 0x000F000000000000ULL, "PA overlaps reserved page-table region or exceeds 52 bits");
  auto root_it = roots_.find(e.asid);
  // Host-side setup only: use the already-built radix tree to reject any
  // ancestor leaf or occupied target slot (leaf OR descendant subtree).
  // This read-only preflight preserves failure atomicity and descriptor/table
  // allocation order, without scanning O(number of prior mappings) per page.
  if (root_it != roots_.end()) {
    u64 probe = root_it->second;
    for (unsigned level = page_table_levels; level > 0; --level) {
      const unsigned shift = level_shift(level);
      const u64 address = probe + ((e.va >> shift) & 511) * 8;
      const auto old = entries_.find(address);
      if (old == entries_.end()) break;
      require(shift != e.shift && !old->second.leaf, "overlapping mapping");
      probe = old->second.address;
    }
  }
  if (root_it == roots_.end()) root_it = roots_.emplace(e.asid, allocate_table()).first;
  u64 table = root_it->second;
  for (unsigned level = page_table_levels; level > 0; --level) {
    unsigned shift = level_shift(level);
    u64 address = table + ((e.va >> shift) & 511) * 8;
    if (shift == e.shift) {
      entries_[address] = {true, true, e.pa, e.shift, e.readable, e.writable};
      break;
    }
    auto it = entries_.find(address);
    if (it == entries_.end()) it = entries_.emplace(address, Descriptor{true, false, allocate_table(), 0, true, true}).first;
    require(!it->second.leaf, "overlapping radix leaf");
    table = it->second.address;
  }
}
void PageTable::map_at(const Entry& e, const std::array<u64,page_table_levels>& ptes) {
  require(!frozen_, "mapping is immutable after first accepted request");
  require(next_table_ == 0x000F000000000000ULL, "cannot mix legacy and native page-table layouts");
  require(e.shift == 12 && canonical(e.va) && base(e.va,12) == e.va && base(e.pa,12) == e.pa,
          "invalid native 4KiB mapping");
  require(e.pa < (1ULL<<52), "data PA outside modeled width");
  std::array<Descriptor,page_table_levels> values{};
  for (unsigned i=0;i<page_table_levels;++i) {
    require(ptes[i] < (1ULL<<52) && (ptes[i]&4095) == ((e.va >> level_shift(page_table_levels-i))&511)*8,
            "native PTE index mismatch");
    values[i] = i==page_table_levels-1 ? Descriptor{true,true,e.pa,12,e.readable,e.writable}
                      : Descriptor{true,false,base(ptes[i+1],12),0,true,true};
    const auto old=entries_.find(ptes[i]);
    if(old!=entries_.end()) {
      const auto& a=old->second;const auto& b=values[i];
      require(a.present==b.present && a.leaf==b.leaf && a.address==b.address && a.shift==b.shift &&
              a.readable==b.readable && a.writable==b.writable, "conflicting native descriptor");
    }
  }
  const auto r=roots_.find(e.asid);
  require(r==roots_.end() || r->second==base(ptes[0],12), "conflicting native root");
  // All checks precede writes. Physical root address zero is a valid address.
  roots_[e.asid]=base(ptes[0],12);
  for(unsigned i=0;i<page_table_levels;++i)entries_[ptes[i]]=values[i];
  explicit_layout_=true;
}
u64 PageTable::root(u64 asid) const { auto it = roots_.find(asid); return it == roots_.end() ? 0 : it->second; }
Descriptor PageTable::read(u64 pa) const { auto it = entries_.find(pa); return it == entries_.end() ? Descriptor{} : it->second; }

Model::Model(Config c, MemoryPort* memory_port, PrefetchConfig prefetch, NeighborhoodConfig neighborhood) : neighborhood_(neighborhood), config_(c), l1_(c.l1), itlb_(c.itlb), stlb_(c.stlb), pb_(c.pb),
    memory_port_(memory_port), prefetch_(prefetch) {
  config_.validate(); prefetch_.validate();
  require(neighborhood_.scan_width && neighborhood_.scan_latency, "positive neighborhood scan resources required");
  require(!neighborhood_.enabled || (prefetch_.policy == "none" && !config_.all_demand_l1_hit && !config_.pim_perfect_l1 &&
      !config_.pim_perfect_stlb && !config_.pim_perfect_pwc && config_.pim_all_pte_hit == "none" &&
      config_.pim_pte_cache_hit == "none" && !config_.pim_leaf_pte_l1_hit &&
      !config_.pim_leaf_pte_l2_hit && !config_.pim_leaf_pte_llc_hit),
      "neighborhood prototype cannot be mixed with prefetch/Oracle");
  for (const auto& p : c.psc) psc_.emplace_back(p);
  require(config_.pim_pte_cache_hit == "none" || memory_port_, "hierarchical PTE oracle needs real memory port");
  require((!config_.all_demand_l1_hit && !config_.pim_perfect_l1 && !config_.pim_perfect_stlb && config_.pim_all_pte_hit == "none" && config_.pim_pte_cache_hit == "none" &&
           !config_.pim_perfect_pwc && !config_.pim_leaf_pte_l1_hit &&
           !config_.pim_leaf_pte_l2_hit && !config_.pim_leaf_pte_llc_hit) ||
          prefetch_.policy == "none", "PIM translation counterfactual must disable prefetch");
  require(unsigned(config_.all_demand_l1_hit) + unsigned(config_.pim_perfect_l1) + unsigned(config_.pim_perfect_pwc) +
          unsigned(config_.pim_perfect_stlb) + unsigned(config_.pim_all_pte_hit != "none") + unsigned(config_.pim_pte_cache_hit != "none") +
          unsigned(config_.pim_leaf_pte_l1_hit) + unsigned(config_.pim_leaf_pte_l2_hit) +
          unsigned(config_.pim_leaf_pte_llc_hit) <= 1, "choose one PIM translation counterfactual");
  prefetch_stats_.atp_enable_counter = prefetch_.atp_enable_init;
  prefetch_stats_.atp_select1_counter = prefetch_.atp_select1_init;
  prefetch_stats_.atp_select2_counter = prefetch_.atp_select2_init;
}
bool Model::Operation::demand() const {
  return std::any_of(waiters.begin(), waiters.end(), [](auto& w) { return w.request.kind == Kind::Demand; });
}
bool Model::submit(Request r) {
  if (r.ifetch) {
    require(config_.model_itlb, "instruction translation requires model_itlb");
    require(r.kind == Kind::Demand && !r.write && !r.pim, "invalid instruction translation request");
  }
  if (outstanding_ >= config_.ingress) { ++stats_.rejected; return false; }
  if (r.stride_descriptor && config_.l1_stride_compression) {
    require(!r.ifetch && r.pim && !r.write && r.kind == Kind::Demand && r.operand_role == 1 &&
            r.stride_descriptor->address(r.stride_member) == r.va, "incorrect PIM matrix member");
    ++stats_.group.tagged;
  }
  table_.freeze();
  Operation op{};
  op.id = next_id_++; op.asid = r.asid; op.va = r.va; op.ifetch = r.ifetch;
  stats_.itlb_requests += r.ifetch;
  op.prefetch_leader = r.prefetch_ticket;
  op.diagnostic_origin = r.kind == Kind::Prefetch ? 2 : (r.pim ? 1 : 0);
  op.accounting_origin = accounting_origin(r);
  ++stats_.accounting.requests[op.accounting_origin];
  op.state_since = cycle_; op.state_full_since = stats_.l1_full_cycles;
  if (r.kind == Kind::Demand && !r.ifetch) observe_demand(r);
  op.waiters.push_back({std::move(r), cycle_});
  const u64 id = op.id;
  operations_.emplace(id, std::move(op));
  ++state_counts_[state_index(State::L1Wait)];
  state_ids_[state_index(State::L1Wait)].insert(id);
  ++outstanding_; ++stats_.accepted;
  stats_.peak_ingress = std::max(stats_.peak_ingress, outstanding_);
  return true;
}
std::array<u64, 5> Model::occupancy() const {
  return {l1_reserved_count_, stlb_reserved_count_, state_counts_[state_index(State::WalkWait)],
          walker_reserved_count_, memory_.size() + neighbor_scans_.size()};
}
void Model::set_state(Operation& op, State state) {
  if (op.state == state) return;
  const auto old = state_index(op.state), next = state_index(state);
  if (config_.stage522_diagnostics && op.state == State::STMiss) {
    auto& q = stats_.stage522_waits[op.diagnostic_origin];
    const u64 wait = cycle_ - op.state_since;
    const u64 full = stats_.stlb_full_cycles - op.stlb_full_at_wait;
    require(full <= wait, "STLB queue capacity accounting overflow");
    q.stlb_operation_wait.record(wait);
    q.stlb_operation_capacity_wait.record(full);
    q.stlb_operation_noncapacity_wait.record(wait - full);
  }
  // Integrate stage residency only at transitions. The cumulative congestion
  // clock gives exact overlap with post-dispatch full samples in O(1), without
  // scanning every waiter on each cycle. Exported at drained boundaries.
  if (old < 14) {
    stats_.rootcause.stage_cycles[op.diagnostic_origin][old] += cycle_ - op.state_since;
    stats_.rootcause.congested_stage_cycles[op.diagnostic_origin][old] +=
      stats_.l1_full_cycles - op.state_full_since;
  }
  op.state_since = cycle_; op.state_full_since = stats_.l1_full_cycles;
  if (state == State::L1Miss)
    for (auto& w : op.waiters) { w.l1_missed = cycle_; w.l1_full_at_miss = stats_.l1_full_cycles; }
  if (state == State::STMiss) op.stlb_full_at_wait = stats_.stlb_full_cycles;
  if (!state_counts_[old] || state_ids_[old].erase(op.id) != 1)
    throw std::logic_error("MMU state index is inconsistent");
  --state_counts_[old];
  op.state = state;
  ++state_counts_[next];
  state_ids_[next].insert(op.id);
}
Model::Operation* Model::select(State state, unsigned arbiter, const std::function<bool(const Operation&)>& eligible) {
  Operation* d = nullptr; Operation* p = nullptr;
  for (u64 id : state_ids_[state_index(state)]) {
    auto& op = operations_.at(id);
    if (op.state != state || (eligible && !eligible(op))) continue;
    if (op.demand()) { if (!d) d = &op; } else if (!p) p = &op;
  }
  if (d && p) {
    if (demand_streak_[arbiter] >= config_.demand_quota) { demand_streak_[arbiter] = 0; return p; }
    ++demand_streak_[arbiter]; return d;
  }
  demand_streak_[arbiter] = 0;
  return d ? d : p;
}
std::pair<bool, bool> Model::demand_consumers(const Operation& owner) const {
  bool cpu = false, pim = false;
  const auto collect = [&](const Operation& group) {
    for (const auto& w : group.waiters) if (w.request.kind == Kind::Demand) {
      cpu |= !w.request.pim;
      pim |= w.request.pim;
    }
  };
  collect(owner);
  for (u64 id : owner.stlb_subscribers) collect(operations_.at(id));
  return {cpu, pim};
}
void Model::finish(Operation& op) {
  if (config_.stage522_diagnostics && op.stlb_reserved)
    stats_.stage522_waits[op.diagnostic_origin].stlb_holder_time.record(cycle_ - op.stlb_acquired);
  const unsigned path = (op.path == "l1" || op.path == "itlb") ? 0 : op.path == "stlb" ? 1 :
                        op.path == "pb" ? 2 : op.path == "walk" ? 3 : 4;
  if (op.l1_reserved && !op.ifetch) {
    stats_.rootcause.holder_time[op.diagnostic_origin][path].record(cycle_ - op.l1_acquired);
    stats_.rootcause.holder_congested_time[op.diagnostic_origin][path].record(
      stats_.l1_full_cycles - op.l1_full_at_acquire);
    if (!op.grouped) diagnostic_l1_acquired_sum_ -= op.l1_acquired;
  }
  if (op.walker_reserved || op.leaf_detached) {
    const auto [cpu, pim] = demand_consumers(op);
    if (cpu) stats_.psc_by_demand_consumer[0].record(op.psc_hit_mask);
    if (pim) stats_.psc_by_demand_consumer[1].record(op.psc_hit_mask);
    stats_.psc_shared_cpu_pim_walks += cpu && pim;
    const u64 service = cycle_ - op.walk_started;
    ++stats_.accounting.completed_walks[op.accounting_origin];
    stats_.accounting.walk_cycles[op.accounting_origin] += service;
    ++stats_.walk_service_count;
    stats_.walk_service_sum += service;
    stats_.walk_service_max = std::max(stats_.walk_service_max, service);
    stats_.walk_service_samples.push_back(service);
    stats_.leaf_wait.releases_completed += op.leaf_detached;
  }
  for (auto& w : op.waiters) {
    const auto& r = w.request;
    const unsigned role = accounting_origin(r);
    ++stats_.accounting.completed[role];
    stats_.accounting.merged[role] += w.merged;
    stats_.accounting.walk_path[role] += op.path == "walk";
    stats_.accounting.merged_walk_path[role] += w.merged && op.path == "walk";
    const unsigned origin = r.kind == Kind::Prefetch ? 2 : (r.pim ? 1 : 0);
    auto& diag = stats_.rootcause.requests[origin][path];
    ++diag.completed; diag.merged += w.merged; diag.service_sum += cycle_ - w.submitted;
    if (w.l1_missed != ~u64{0}) {
      if (w.downstream_joined == ~u64{0}) throw std::logic_error("miss without downstream join");
      diag.before_l1_miss.record(w.l1_missed - w.submitted);
      diag.l1_miss_wait.record(w.downstream_joined - w.l1_missed);
      diag.after_acquire_or_merge.record(cycle_ - w.downstream_joined);
      if (config_.stage522_diagnostics) {
        auto& q = stats_.stage522_waits[origin];
        const u64 wait = w.downstream_joined - w.l1_missed;
        require(w.l1_capacity_wait <= wait, "L1 queue capacity accounting overflow");
        q.l1_request_wait.record(wait);
        q.l1_request_capacity_wait.record(w.l1_capacity_wait);
        q.l1_request_noncapacity_wait.record(wait - w.l1_capacity_wait);
      }
    }
    bool fault = op.fault || !op.result || (r.write ? !op.result->writable : !op.result->readable);
    u64 pa = fault ? 0 : op.result->pa + (r.va - op.result->va);
    responses_.push_back({r.tag, r.va, pa, w.submitted, cycle_, op.result ? op.result->shift : 0, r.kind, fault, op.path, r.ifetch});
    stats_.itlb_completed += r.ifetch;
    ++stats_.completed; stats_.faults += fault; --outstanding_;
    if (r.kind == Kind::Demand) {
      ++stats_.demand_completed;
      if (prefetch_.retain_evicted_4k && !r.ifetch && !fault)
        retained_prefetch_.erase({r.asid, base(r.va, 12)});
    }
    else {
      ++stats_.prefetch_completed;
      if (prefetch_.policy == "perfect_pim_sequence") {
        require(prefetch_inflight_ > 0, "perfect prefetch completion underflow");
        --prefetch_inflight_;
        ++prefetch_stats_.exact_completed;
        prefetch_stats_.exact_faults += fault;
      } else if (r.prefetch_ticket) {
        --prefetch_inflight_;
        auto& audit = prefetch_audit_.at(r.prefetch_ticket - 1);
        if (fault) audit.outcome = "fault";
        else if (audit.outcome == "inflight") {
          audit.ready = cycle_;
          audit.outcome = op.demand() && op.path == "walk" && op.prefetch_leader == r.prefetch_ticket ? "late" : "redundant";
          if (audit.outcome == "late") {
            audit.first_use = cycle_;
            record_prefetch_consumers(audit, op);
          }
        }
      }
    }
  }
  if (op.l1_reserved) {
    auto& count = op.ifetch ? itlb_reserved_count_ : l1_reserved_count_;
    release_lookup(op, false);
    if (op.grouped) {
      const auto& r = op.waiters.front().request;
      auto group = groups_.find({op.asid, r.instruction});
      const u64 bit = u64{1} << r.stride_member;
      require(group != groups_.end() && (group->second.expanded & bit), "stale compressed completion");
      auto& entry = group->second;
      entry.members &= ~bit; entry.expanded &= ~bit; entry.downstream &= ~bit;
      --grouped_members_; ++stats_.group.completed;
      if (!entry.members) {
        diagnostic_l1_acquired_sum_ -= entry.born;
        groups_.erase(group); --count; ++stats_.group.frees;
      }
    } else {
      --count;
    }
    auto& bank = op.ifetch ? itlb_leaders_ : l1_leaders_;
    auto leaders = bank.find({op.asid, op.va >> 12});
    if (leaders == bank.end() || leaders->second.erase(op.id) != 1)
      throw std::logic_error("missing L1 merge leader");
    if (leaders->second.empty()) bank.erase(leaders);
  }
  if (op.stlb_reserved) {
    --stlb_reserved_count_;
    if (config_.model_itlb && stlb_leaders_.erase({op.asid, op.va >> 12}) != 1)
      throw std::logic_error("missing shared STLB reservation");
  }
  release_walk_context(op);
  op.l1_reserved = op.stlb_reserved = false;
  set_state(op, State::Done);
}

void Model::release_walk_context(Operation& op) {
  if (!op.walker_reserved) return;
  ptw_mshrs_.erase(op.id);
  op.walker_reserved = false;
  --walker_reserved_count_;
}
void Model::consume_pte(Operation& op, u64 address) {
  auto descriptor = table_.read(address);
  if (!descriptor.present) { op.fault = true; op.path = "page-fault"; set_state(op, State::FillWait); return; }
  if (descriptor.leaf) {
    adjacent(op, address, descriptor);
    sbfp_line(op, address, descriptor);
    op.result = Entry{op.asid, base(op.va, descriptor.shift), descriptor.address, descriptor.shift, descriptor.readable, descriptor.writable};
    set_state(op, State::FillWait); return;
  }
  require(op.level > 1, "nonleaf at final level");
  unsigned shift = level_shift(op.level);
  psc_[page_table_levels - op.level].insert({op.asid, base(op.va, shift), descriptor.address, shift, true, true});
  op.table = descriptor.address; --op.level; set_state(op, State::MemoryWait);
}
void Model::account_memory(const MemoryRead& read, unsigned service_level, bool forced) {
  require(service_level < 6, "invalid accounting service level");
  ++stats_.accounting.pte_transactions[read.accounting_origin][service_level];
  stats_.accounting.forced_transactions[service_level] += forced;
  bool cpu = false, pim = false;
  for (auto [id, pte] : read.consumers) {
    (void)pte;
    const auto& op = operations_.at(id);
    const u64 pending = cycle_ - op.state_since;
    if (op.level == 1) {
      ++stats_.leaf_wait.leaf_returns[service_level];
      if (op.leaf_detached) {
        stats_.leaf_wait.detached[service_level] += pending;
      } else {
        require(op.walker_reserved && held_leaf_pending_ > 0, "unowned terminal PTE wait");
        --held_leaf_pending_;
        stats_.leaf_wait.held[service_level] += pending;
        if (op.eligible_leaf_release) stats_.leaf_wait.eligible_held += pending;
      }
    } else {
      stats_.leaf_wait.upper[service_level] += pending;
    }
    ++stats_.accounting.pte_references[op.accounting_origin][service_level];
    const auto [has_cpu, has_pim] = demand_consumers(op);
    cpu |= has_cpu; pim |= has_pim;
  }
  stats_.accounting.pte_cpu_consumers[service_level] += cpu;
  stats_.accounting.pte_pim_consumers[service_level] += pim;
  stats_.accounting.pte_shared_consumers[service_level] += cpu && pim;
}
void Model::complete_memory_line(u64 line, unsigned service_level, bool forced) {
  auto it = std::find_if(memory_.begin(), memory_.end(), [&](const auto& read) {
    return read.line == line && !read.forced_leaf_hit;
  });
  if (it == memory_.end()) throw std::logic_error("unowned or duplicate page-table memory response");
  const u64 latency = cycle_ - it->issued;
  stats_.memory_latency_sum += latency;
  stats_.memory_latency_max = std::max(stats_.memory_latency_max, latency);
  account_memory(*it, service_level, forced);
  if (neighborhood_.enabled) capture_neighbor_line(*it);
  for (auto [id, pte] : it->consumers) consume_pte(operations_.at(id), pte);
  memory_.erase(it);
}
std::optional<Entry> Model::perfect_entry(u64 asid, u64 va) const {
  // Functional lookup for the explicitly labeled counterfactual. No modeled
  // PTE traffic, cache insertion or CPU translation warming is manufactured.
  if (!PageTable::canonical(va)) return {};
  u64 table = table_.root(asid);
  if (!table_.has_root(asid)) return {};
  for (unsigned level = page_table_levels; level; --level) {
    const auto d = table_.read(table + ((va >> level_shift(level)) & 511) * 8);
    if (!d.present) return {};
    if (d.leaf) return Entry{asid, base(va, d.shift), d.address, d.shift, d.readable, d.writable};
    table = d.address;
  }
  return {};
}
std::optional<Entry> Model::perfect_pwc_entry(u64 asid, u64 va, unsigned& hit_mask) const {
  // Return the deepest available non-leaf pointer. This models perfect hits in
  // all non-leaf paging-structure caches without turning the leaf PTE into a TLB
  // entry or skipping its real memory access.
  hit_mask = 0;
  if (!PageTable::canonical(va)) return {};
  u64 table = table_.root(asid);
  if (!table_.has_root(asid)) return {};
  std::optional<Entry> deepest;
  for (unsigned level = page_table_levels; level > 1; --level) {
    const auto descriptor = table_.read(table + ((va >> level_shift(level)) & 511) * 8);
    if (!descriptor.present || descriptor.leaf) break;
    const unsigned shift = level_shift(level);
    deepest = Entry{asid, base(va, shift), descriptor.address, shift, true, true};
    hit_mask |= 1u << (page_table_levels - level);
    table = descriptor.address;
  }
  return deepest;
}
void Model::probe(State waiting, State probing, Cache& cache, unsigned ports, unsigned latency,
                  unsigned arbiter, unsigned* fill_used) {
  for (unsigned n = 0; n < ports; ++n) {
    auto* op = waiting == State::L1Wait && config_.model_itlb
      ? select(waiting, arbiter, [&](const Operation& candidate) { return candidate.ifetch == (&cache == &itlb_); })
      : select(waiting, arbiter);
    if (!op) break;
    const bool matrix_hit = waiting == State::L1Wait && config_.pim_matrix_l1_hit &&
      op->demand() && std::all_of(op->waiters.begin(), op->waiters.end(), [](const auto& waiter) {
        const auto& req = waiter.request;
        return req.pim && !req.ifetch && req.kind == Kind::Demand && req.operand_role == 1;
      });
    op->forced_l1 = matrix_hit || (waiting == State::L1Wait &&
      ((config_.all_demand_l1_hit && op->demand()) ||
       (config_.pim_perfect_l1 && has_pim_demand(*op))));
    op->forced_stlb = waiting == State::STWait && config_.pim_perfect_stlb && has_pim_demand(*op);
    const bool normal_lookup = config_.tlb_oracle_normal_lookup || config_.all_demand_l1_hit || matrix_hit;
    const bool tag_lookup = normal_lookup || !(op->forced_l1 || op->forced_stlb);
    bool tag_hit = false;
    if (normal_lookup) {
      op->result = cache.find(op->asid, op->va);
      tag_hit = op->result.has_value();
      if (!op->result && (op->forced_l1 || op->forced_stlb)) op->result = perfect_entry(op->asid, op->va);
    } else {
      op->result = op->forced_l1 || op->forced_stlb ? perfect_entry(op->asid, op->va) : cache.find(op->asid, op->va);
      tag_hit = tag_lookup && op->result.has_value();
    }
    if (waiting == State::PBWait && prefetch_.retain_evicted_4k &&
        op->demand() && !op->ifetch && !op->result) {
      const auto old = retained_prefetch_.find({op->asid, base(op->va, 12)});
      if (old != retained_prefetch_.end()) op->result = old->second;
    }
    if (fill_used && prefetch_.policy == "ideal_pim_pb" && !op->result &&
        std::any_of(op->waiters.begin(), op->waiters.end(), [](const Waiter& w) {
          return w.request.kind == Kind::Demand && w.request.pim && w.request.operand_role == 1;
        })) {
      // Counterfactual residency: functional PA, but the normal PB lookup,
      // port/count/latency and shared fill budget remain in force.
      if (*fill_used < config_.fill_ports) {
        const auto entry = perfect_entry(op->asid, op->va);
        if (entry) {
          ++*fill_used;
          ++prefetch_stats_.ideal_pb_fills;
          insert_pb(*entry);
          op->result = pb_.find(op->asid, op->va);
        }
      } else {
        ++prefetch_stats_.ideal_pb_fill_blocked;
      }
    }
    if (waiting == State::L1Wait || waiting == State::STWait) {
      auto& count = stats_.accounting.lookups[op->accounting_origin][waiting == State::L1Wait ? 0 : 1];
      ++count.probes; count.tag_lookups += tag_lookup; count.tag_hits += tag_hit;
      count.effective_hits += op->result.has_value(); count.oracle_bypasses += !tag_lookup;
      count.oracle_resolved_misses += tag_lookup && !tag_hit && op->result.has_value();
    }
    if (config_.stage522_diagnostics && (waiting == State::L1Wait || waiting == State::STWait)) {
      auto& counts = stats_.stage522_probes[op->diagnostic_origin];
      const unsigned index = waiting == State::L1Wait ? 0 : 2;
      ++counts[index]; counts[index + 1] += op->result.has_value();
    }
    if (waiting == State::L1Wait && op->demand()) {
      if (op->ifetch) {
        if (op->result) ++stats_.itlb_hits;
        else ++stats_.itlb_misses;
      } else if (!op->result) ++stats_.demand_l1_misses;
    }
    set_state(*op, probing); op->ready = cycle_ + latency;
  }
}
bool Model::can_admit_l1(const Operation& op) const {
  const auto& r = op.waiters.front().request;
  if (!r.stride_descriptor)
    return l1_reserved_count_ < config_.l1_mshrs && data_lookups_ < config_.l1_mshrs;
  const auto group = groups_.find({op.asid, r.instruction});
  if (group == groups_.end()) return l1_reserved_count_ < config_.l1_mshrs;
  require(group->second.descriptor == r.stride_descriptor, "dynamic instruction reused with another descriptor");
  return !(group->second.members & (u64{1} << r.stride_member));
}

void Model::allocate_first_level(bool ifetch) {
  auto& used = ifetch ? itlb_reserved_count_ : l1_reserved_count_;
  const bool packing = config_.l1_stride_compression && !ifetch;
  if (!packing && used >= (ifetch ? config_.itlb_mshrs : config_.l1_mshrs)) return;
  const unsigned arbiter = ifetch ? 10 : 3;
  auto* op = config_.model_itlb || packing
    ? select(State::L1Miss, arbiter, [&](const Operation& c) {
        return c.ifetch == ifetch && (!packing || can_admit_l1(c)); })
    : select(State::L1Miss, arbiter);
  if (!op) return;
  op->l1_reserved = true;
  op->l1_acquired = cycle_;
  op->l1_full_at_acquire = stats_.l1_full_cycles;
  for (auto& w : op->waiters) {
    w.downstream_joined = cycle_;
    if (!ifetch) w.l1_capacity_wait = stats_.l1_full_cycles - w.l1_full_at_miss;
  }
  auto& bank = ifetch ? itlb_leaders_ : l1_leaders_;
  auto& r = op->waiters.front().request;
  if (packing && r.stride_descriptor) {
    auto [it, inserted] = groups_.try_emplace({op->asid, r.instruction}, GroupEntry{r.stride_descriptor, cycle_});
    if (inserted) {
      ++used; ++stats_.group.allocations; diagnostic_l1_acquired_sum_ += cycle_;
    }
    it->second.members |= u64{1} << r.stride_member;
    ++grouped_members_; ++stats_.group.admitted;
    op->grouped = true;
    // The parked member's address is reconstructed from the group's descriptor.
    // Simulator operation IDs route the existing ingress/response and timestamps.
    r.stride_descriptor.reset();
    r.va = 0; op->va = 0;
    set_state(*op, State::GroupWait);
    return;
  }
  bank[{op->asid, op->va >> 12}].insert(op->id);
  ++used;
  if (!ifetch) diagnostic_l1_acquired_sum_ += cycle_;
  if (packing) { ++data_lookups_; op->lookup_reserved = true; }
  set_state(*op, State::STWait);
}

void Model::dispatch_group() {
  for (unsigned n = 0; n < config_.stlb_ports; ++n) {
    if (state_ids_[state_index(State::GroupWait)].empty()) return;
    if (data_lookups_ >= config_.l1_mshrs) { ++stats_.group.lookup_blocked; return; }
    auto& op = operations_.at(*state_ids_[state_index(State::GroupWait)].begin());
    auto& r = op.waiters.front().request;
    auto& g = groups_.at({op.asid, r.instruction});
    const u64 bit = u64{1} << r.stride_member;
    require((g.members & bit) && !(g.expanded & bit), "incorrect compressed dispatch");
    r.va = op.va = g.descriptor->address(r.stride_member);
    // This VPN is visible to the ordinary same-page merge only in an actual
    // lookup/downstream context. A parked mask bit owns no standalone VPN tag.
    l1_leaders_[{op.asid,op.va >> 12}].insert(op.id);
    g.expanded |= bit;
    op.lookup_reserved = true; ++data_lookups_; ++stats_.group.expanded;
    set_state(op, State::STWait);
  }
}

void Model::release_lookup(Operation& op, bool downstream) {
  if (!op.lookup_reserved) return;
  require(data_lookups_ > 0, "invalid lookup release");
  --data_lookups_; op.lookup_reserved = false;
  if (downstream && op.grouped) {
    const auto& r = op.waiters.front().request;
    groups_.at({op.asid, r.instruction}).downstream |= u64{1} << r.stride_member;
  }
}

u64 Model::post_stlb_holders() const {
  u64 ordinary = 0;
  std::set<GroupKey> past;
  for (const auto& [id, op] : operations_) {
    if (op.ifetch || !op.l1_reserved || op.state == State::GroupWait ||
        op.state == State::STWait || op.state == State::STProbe) continue;
    if (op.grouped) past.emplace(op.asid, op.waiters.front().request.instruction);
    else ++ordinary;
  }
  return ordinary + past.size();
}

void Model::handle_shared_miss() {
  if (!config_.model_itlb && stlb_reserved_count_ >= config_.stlb_mshrs) return;
  // A full STLB MSHR bank can still accept a subscriber to an outstanding
  // translation. Each subscriber retains its private L1 MSHR until the fill.
  auto* op = config_.model_itlb ? select(State::STMiss, 4, [&](const Operation& candidate) {
    auto leader = stlb_leaders_.find({candidate.asid, candidate.va >> 12});
    return leader == stlb_leaders_.end() ? stlb_reserved_count_ < config_.stlb_mshrs
      : operations_.at(leader->second).stlb_subscribers.size() < config_.max_waiters;
  }) : select(State::STMiss, 4);
  if (!op) return;
  if (config_.model_itlb) {
    auto [it, inserted] = stlb_leaders_.emplace(std::make_pair(op->asid, op->va >> 12), op->id);
    if (!inserted) {
      release_lookup(*op, true);
      auto& leader = operations_.at(it->second);
      leader.stlb_subscribers.push_back(op->id);
      stats_.stlb_cross_merges += leader.ifetch != op->ifetch;
      for (auto& w : op->waiters) w.merged = true;
      set_state(*op, State::SharedWalkWait);
      return;
    }
  }
  release_lookup(*op, true);
  op->stlb_reserved = true;
  ++stlb_reserved_count_;
  op->stlb_acquired = cycle_;
  set_state(*op, State::PTWQueueWait);
  op->ptw_wait_started = cycle_;
  if (prefetch_.audit_prefetch_lifecycle && op->prefetch_leader)
    prefetch_timeline_.at(op->prefetch_leader - 1).ptw_wait = cycle_;
}

void Model::record_occupancy() {
  auto n = occupancy();
  if (config_.l1_stride_compression) {
    require(groups_.size() <= n[0] && data_lookups_ <= config_.l1_mshrs &&
            grouped_members_ <= 64 * groups_.size(), "compressed resource overflow");
    auto& g = stats_.group;
    g.ordinary_entry_cycles += n[0] - groups_.size();
    g.group_entry_cycles += groups_.size(); g.member_cycles += grouped_members_; g.lookup_cycles += data_lookups_;
    g.peak_groups = std::max<u64>(g.peak_groups, groups_.size());
    g.peak_members = std::max(g.peak_members, grouped_members_); g.peak_lookups = std::max(g.peak_lookups, data_lookups_);
  }
  stats_.peak_itlb_mshrs = std::max(stats_.peak_itlb_mshrs, itlb_reserved_count_);
  stats_.peak_l1 = std::max(stats_.peak_l1, n[0]); stats_.peak_stlb = std::max(stats_.peak_stlb, n[1]);
  stats_.peak_ptw_queue = std::max(stats_.peak_ptw_queue, n[2]);
  stats_.peak_walkers = std::max(stats_.peak_walkers, n[3]); stats_.peak_memory = std::max(stats_.peak_memory, n[4]);
  stats_.l1_occupancy_sum += n[0]; stats_.stlb_occupancy_sum += n[1];
  stats_.ptw_queue_occupancy_sum += n[2]; stats_.walker_occupancy_sum += n[3];
  auto has = [&](State s) { return state_counts_[state_index(s)] != 0; };
  auto data_count = [&](State state) -> u64 {
    if (!config_.model_itlb) return state_counts_[state_index(state)];
    const auto& ids = state_ids_[state_index(state)];
    return std::count_if(ids.begin(), ids.end(), [&](u64 id) { return !operations_.at(id).ifetch; });
  };
  const auto& misses = state_ids_[state_index(State::L1Miss)];
  const bool l1_full = n[0] == config_.l1_mshrs && (config_.l1_stride_compression
    ? std::any_of(misses.begin(), misses.end(), [&](u64 id) {
        const auto& op = operations_.at(id);
        return !op.ifetch && !can_admit_l1(op); })
    : data_count(State::L1Miss) != 0);
  stats_.l1_full_cycles += l1_full;
  if (l1_full) {
    const u64 post_miss = config_.l1_stride_compression ? post_stlb_holders()
      : n[0] - data_count(State::STWait) - data_count(State::STProbe);
    ++stats_.rootcause.congested_post_stlb_miss_holders[std::min<u64>(16, post_miss)];
    stats_.rootcause.congested_holder_age_sum += cycle_ * n[0] - diagnostic_l1_acquired_sum_;
  }
  stats_.stlb_full_cycles += n[1] == config_.stlb_mshrs && has(State::STMiss);
  stats_.ptw_queue_full_cycles += n[2] == config_.ptw_queue_entries && has(State::PTWQueueWait);
  const auto walk_limit = config_.walk_context_limit();
  const bool walk_blocked = n[3] == walk_limit && has(State::WalkWait);
  stats_.walker_full_cycles += walk_blocked;
  stats_.leaf_wait.queued_with_held_leaf += walk_blocked && held_leaf_pending_ != 0;
  stats_.walker_busy_cycles += n[3] != 0;
  stats_.walker_saturated_cycles += n[3] == walk_limit;
  const auto ptw_used = ptw_mshrs_.size();
  if (config_.ptw_mshr_size && ptw_used == config_.ptw_mshr_size) {
    const auto& ready = state_ids_[state_index(State::MemoryWait)];
    stats_.ptw_mshr_blocked_cycles += std::any_of(ready.begin(), ready.end(),
                                                  [&](u64 id) { return !ptw_mshrs_.count(id); });
  }
  const bool limited_lines = config_.memory_slots != 0;
  stats_.memory_full_cycles += limited_lines && n[4] == config_.memory_slots && has(State::MemoryWait);
  stats_.ingress_full_cycles += outstanding_ == config_.ingress;
  if (n[0] > config_.l1_mshrs || n[1] > config_.stlb_mshrs || n[2] > config_.ptw_queue_entries ||
      n[3] > walk_limit || ptw_used > config_.ptw_mshr_size || ptw_used > n[3] ||
      (limited_lines && n[4] > config_.memory_slots) || itlb_reserved_count_ > config_.itlb_mshrs)
    throw std::logic_error("resource capacity exceeded");
}
void Model::start_walks() {
  for (unsigned n = 0; n < config_.walk_ports && walker_reserved_count_ < config_.walk_context_limit(); ++n) {
    auto* op = select(State::WalkWait, 6, [&](const Operation& c) { return !neighborhood_.enabled || !neighbor_blocked(c); }); if (!op) break;
    const u64 queue_wait = cycle_ - op->ptw_enqueued;
    ++stats_.ptw_queue_wait_count;
    stats_.ptw_queue_wait_sum += queue_wait;
    stats_.ptw_queue_wait_max = std::max(stats_.ptw_queue_wait_max, queue_wait);
    stats_.ptw_queue_wait_samples.push_back(queue_wait);
    op->walker_reserved = true; ++walker_reserved_count_;
    stats_.itlb_walks += op->ifetch;
    set_state(*op, State::PSCProbe);
    if (!op->neighbor_progress) { op->table = table_.root(op->asid); op->level = page_table_levels; }
    else ++neighbor_stats_.resumed_walks;
    op->walk_started = cycle_;
    if (prefetch_.audit_prefetch_lifecycle && op->prefetch_leader)
      prefetch_timeline_.at(op->prefetch_leader - 1).walk_started = cycle_;
    op->result.reset();
    // Probe each real finite PWC exactly once, including PIM oracle walks.
    // A real hit must retain its ordinary LRU effect on shared CPU/PIM state.
    for (unsigned i = 0; i < psc_.size(); ++i) if (auto entry = psc_[i].find(op->asid, op->va)) {
      // A cached pointer may advance the saved progress, never roll it back.
      if (!op->neighbor_progress || (entry->shift - 12) / 9 < op->level) op->result = entry;
      op->psc_hit_mask |= 1u << i;
    }
    op->eligible_leaf_release = op->stlb_reserved && !op->neighbor_progress && (op->psc_hit_mask & (1u << (psc_levels - 1)));
    const bool force_pwc = config_.pim_perfect_pwc && has_pim_demand(*op);
    if (force_pwc) {
      unsigned oracle_hit_mask = 0;
      if (auto entry = perfect_pwc_entry(op->asid, op->va, oracle_hit_mask)) {
        // Smaller shift means a deeper non-leaf pointer. Keep an equally deep
        // real hit; synthesize only missing depth, without a finite-PWC insert.
        if (!op->result || entry->shift < op->result->shift) op->result = entry;
        op->psc_hit_mask |= oracle_hit_mask;
        // Preserve the existing effective-oracle-walk counter and hit masks.
        ++stats_.pim_perfect_pwc_walks;
      }
    }
    stats_.psc_all.record(op->psc_hit_mask);
    const auto& origin = op->waiters.front().request;
    const unsigned origin_index = origin.kind == Kind::Prefetch ? 2 : (origin.pim ? 1 : 0);
    stats_.psc_by_origin[origin_index].record(op->psc_hit_mask);
    stats_.psc_hits += op->result.has_value();
    op->ready = cycle_ + config_.psc_latency; op->path = "walk";
    // Exact output-only launch-order invariant, without retaining every timestamp.
    if (stats_.walks && cycle_ <= stats_.walk_launch_last_cycle) ++stats_.walk_launch_nonincreasing;
    stats_.walk_launch_last_cycle = cycle_; ++stats_.walks;
    if (op->demand()) ++stats_.demand_walks; else ++stats_.prefetch_walks;
  }
}

void Model::issue_walk_steps() {
  for (unsigned n = 0; n < config_.memory_ports; ++n) {
    auto* op = select(State::MemoryWait, 7, [&](const Operation& candidate) {
      if (config_.ptw_mshr_size && ptw_mshrs_.size() >= config_.ptw_mshr_size &&
          !ptw_mshrs_.count(candidate.id)) return false;
      u64 pte = candidate.table + ((candidate.va >> level_shift(candidate.level)) & 511) * 8;
      const bool forced_leaf = config_.pim_all_pte_hit != "none" ? has_pim_demand(candidate) :
                              (config_.pim_leaf_pte_l1_hit || config_.pim_leaf_pte_l2_hit ||
                                config_.pim_leaf_pte_llc_hit) &&
                               has_pim_demand(candidate) && table_.read(pte).leaf;
      // An external cache hierarchy returns a physical line identity, so the
      // MMU owns one outstanding transaction per line. The isolated model
      // retains the configurable merge switch used by Stage 2 experiments.
      const bool merge = memory_port_ != nullptr || config_.merge_memory_lines;
      return config_.memory_slots == 0 || occupancy()[4] < config_.memory_slots || (merge &&
        std::any_of(memory_.begin(), memory_.end(), [&](auto& m) {
          return m.line == base(pte, 6) && m.forced_leaf_hit == forced_leaf;
        }));
    });
    if (!op) break;
    u64 pte = op->table + ((op->va >> level_shift(op->level)) & 511) * 8;
    const u64 line = base(pte, 6);
    const bool forced_leaf = config_.pim_all_pte_hit != "none" ? has_pim_demand(*op) :
                            (config_.pim_leaf_pte_l1_hit || config_.pim_leaf_pte_l2_hit ||
                              config_.pim_leaf_pte_llc_hit) &&
                             has_pim_demand(*op) && table_.read(pte).leaf;
    const bool merge = memory_port_ != nullptr || config_.merge_memory_lines;
    auto it = std::find_if(memory_.begin(), memory_.end(), [&](auto& m) {
      return merge && m.line == line && m.forced_leaf_hit == forced_leaf;
    });
    if (it != memory_.end()) { it->consumers.emplace_back(op->id, pte); ++stats_.memory_line_merges; }
    else {
      const unsigned oracle_target = config_.pim_pte_cache_hit == "none" || !has_pim_demand(*op) ? 0 :
        config_.pim_pte_cache_hit == "l1d" ? 1 : config_.pim_pte_cache_hit == "l2" ? 2 : 3;
      if (memory_port_ != nullptr && !forced_leaf &&
          !(oracle_target ? memory_port_->issue_oracle(line, oracle_target) : memory_port_->issue(line))) {
        ++stats_.memory_port_rejections;
        break;
      }
      const unsigned forced_latency = config_.pim_all_pte_hit != "none" ? config_.pim_all_pte_hit_latency :
                                      config_.pim_leaf_pte_l1_hit ? config_.pim_leaf_pte_l1_hit_latency :
                                      config_.pim_leaf_pte_l2_hit ? config_.pim_leaf_pte_l2_hit_latency :
                                      config_.pim_leaf_pte_llc_hit_latency;
      const u64 ready = forced_leaf ? cycle_ + forced_latency :
        (memory_port_ == nullptr ? cycle_ + config_.memory_latency : std::numeric_limits<u64>::max());
      memory_.push_back({line, cycle_, ready, forced_leaf, {{op->id, pte}}, op->accounting_origin});
      ++stats_.memory_transactions;
      if (forced_leaf && config_.pim_all_pte_hit != "none")
        ++stats_.pim_all_pte_hit_transactions[config_.pim_all_pte_hit == "l1d" ? 0 :
                                             config_.pim_all_pte_hit == "l2" ? 1 : 2];
      stats_.pim_leaf_pte_l1_hits += forced_leaf && config_.pim_leaf_pte_l1_hit;
      stats_.pim_leaf_pte_l2_hits += forced_leaf && config_.pim_leaf_pte_l2_hit;
      stats_.pim_leaf_pte_llc_hits += forced_leaf && config_.pim_leaf_pte_llc_hit;
    }
    // Keep one PTW MSHR per walk after acceptance, including when several walks
    // join the same line. Subsequent levels reuse the same entry.
    if (config_.ptw_mshr_size) {
      require(op->walker_reserved, "PTE issue without an active walk context");
      ptw_mshrs_.insert(op->id);
      stats_.peak_ptw_mshrs = std::max<u64>(stats_.peak_ptw_mshrs, ptw_mshrs_.size());
    }
    // The cache accepted the physical request, or the walk joined a real pending line.
    // Its STLB MSHR and return association remain live through normal validation and fill.
    if (op->level == 1) {
      if (config_.pwc_leaf_wait_release && op->eligible_leaf_release) {
        require(op->walker_reserved && walker_reserved_count_ > 0, "terminal PTE handoff without walker");
        op->leaf_detached = true;
        release_walk_context(*op);
        ++stats_.leaf_wait.releases;
      } else {
        ++held_leaf_pending_;
      }
    }
    ++stats_.pte_references; set_state(*op, State::MemoryPending);
    if (op->demand()) ++stats_.demand_pte_references; else ++stats_.prefetch_pte_references;
  }
}

void Model::tick() {
  // All events due at C complete before new stage issues at C; every stage has
  // positive latency. Sampling is after dispatch. Responses/fill fanout ideal.
  for (auto& [id, op] : operations_) {
    (void)id;
    if (op.ready > cycle_) continue;
    if (op.state == State::L1Probe) {
      if (config_.l1_stride_compression && op.result && op.waiters.front().request.stride_descriptor)
        ++stats_.group.hits;
      if (!PageTable::canonical(op.va)) { op.fault = true; op.path = "noncanonical"; finish(op); }
      else if (op.result) { stats_.l1_hits += !op.ifetch; op.path = op.ifetch ? "itlb" : "l1"; finish(op); }
      else if (op.forced_l1) { op.fault = true; op.path = "page-fault"; finish(op); }
      else set_state(op, State::L1Miss);
    } else if (op.state == State::PBProbe) {
      if (op.result) {
        ++stats_.pb_hits; op.path = "pb";
        if (op.demand()) {
          const bool usable = std::any_of(op.waiters.begin(), op.waiters.end(), [&](const auto& w) {
            return w.request.kind == Kind::Demand && (w.request.write ? op.result->writable : op.result->readable);
          });
          if (usable) use_prefetch(op.result->prefetch_ticket, cycle_, op);
          if (op.result->cross_prefetch_ready != ~u64{0})
            for (const auto& w : op.waiters) {
              const auto& r = w.request;
              if (r.kind != Kind::Demand || !r.pim || r.operand_role != 1 ||
                  !op.result->readable) continue;
              if (op.result->cross_prefetch_ready <= w.submitted)
                ++prefetch_stats_.cross_pb_before_demand;
              else
                ++prefetch_stats_.cross_pb_after_submit;
            }
          l1_.insert(*op.result); stlb_.insert(*op.result); pb_.erase(*op.result);
          if (op.result->prefetch_ticket) {
            auto& a = prefetch_audit_.at(op.result->prefetch_ticket - 1);
            if (a.outcome == "resident") a.outcome = "evicted"; // permission fault consumed the entry
          }
        }
        finish(op);
      } else {
        sbfp_sampler_probe(op);
        set_state(op, State::STMiss);
      }
    } else if (op.state == State::STProbe) {
      if (op.result) {
        ++stats_.stlb_hits; op.path = "stlb";
        // Preserve the normal STLB-hit L1 fill, including indirect benefit to
        // CPU requests sharing the entry. Only PIM-bearing probes are forced;
        // cold CPU-only probes remain finite and may walk.
        if (op.demand()) (op.ifetch ? itlb_ : l1_).insert(*op.result);
        finish(op);
      } else if (op.forced_stlb) {
        op.fault = true; op.path = "page-fault"; finish(op);
      } else {
        if (op.ifetch) {
          set_state(op, State::STMiss);
        } else {
          observe_tlb_miss(op);
          set_state(op, State::PBWait);
        }
      }
    } else if (op.state == State::PSCProbe) {
      if (op.result) { op.table = op.result->pa; op.level = (op.result->shift - 12) / 9; op.result.reset(); }
      if (!table_.has_root(op.asid)) { op.fault = true; op.path = "no-asid-root"; set_state(op, State::FillWait); }
      else set_state(op, State::MemoryWait);
    }
  }
  if (memory_port_ != nullptr)
    for (const auto& reply : memory_port_->take_completed_detailed()) complete_memory_line(reply.line, reply.service_level, reply.forced);
  // Fixed-latency backing reads and forced leaf-PTE cache hits complete locally.
  // External ordinary reads retain ready=MAX and can only complete via their
  // real hierarchy response above.
  for (auto it = memory_.begin(); it != memory_.end();) {
    if (it->ready > cycle_) { ++it; continue; }
    if (neighborhood_.enabled) capture_neighbor_line(*it);
    const auto read = std::move(*it);
    it = memory_.erase(it);
    const u64 latency = cycle_ - read.issued;
    stats_.memory_latency_sum += latency;
    stats_.memory_latency_max = std::max(stats_.memory_latency_max, latency);
    account_memory(read, read.forced_leaf_hit ? 5 : 4, read.forced_leaf_hit);
    for (auto [id, pte] : read.consumers) consume_pte(operations_.at(id), pte);
  }
  if (neighborhood_.enabled) scan_neighbors();
  unsigned fill_used = 0;
  for (; fill_used < config_.fill_ports; ++fill_used) {
    auto* op = select(State::FillWait, 8); if (!op) break;
    if (!op->fault && op->result) {
      bool fill_i = op->ifetch && op->demand();
      bool fill_d = !op->ifetch && op->demand();
      for (u64 id : op->stlb_subscribers) {
        const auto& sub = operations_.at(id);
        fill_i |= sub.ifetch && sub.demand();
        fill_d |= !sub.ifetch && sub.demand();
      }
      if (fill_i || fill_d) {
        if (fill_i) itlb_.insert(*op->result);
        if (fill_d) l1_.insert(*op->result);
        stlb_.insert(*op->result);
      }
      else {
        for (const auto& w : op->waiters) if (w.request.prefetch_ticket) {
          op->result->prefetch_ticket = w.request.prefetch_ticket;
          break;
        }
        insert_pb(*op->result);
      }
    }
    for (u64 id : op->stlb_subscribers) {
      auto& sub = operations_.at(id);
      sub.result = op->result;
      sub.fault = op->fault;
      sub.path = op->path;
      finish(sub);
    }
    finish(*op);
  }
  // Merge by a size-independent 4KB key before allocating another MSHR.
  // Same huge-page/different-4KB requests may independently walk until learned.
  for (auto& [id, op] : operations_) {
    if (op.state != State::L1Miss) continue;
    auto& bank = op.ifetch ? itlb_leaders_ : l1_leaders_;
    auto leaders = bank.find({op.asid, op.va >> 12});
    if (leaders == bank.end()) continue;
    for (u64 leader_id : leaders->second) {
      auto& leader = operations_.at(leader_id);
      if (leader.waiters.size() + op.waiters.size() > config_.max_waiters) continue;
      bool upgrade = !leader.demand() && op.demand();
      if (upgrade && leader.prefetch_leader) {
        auto& audit = prefetch_audit_.at(leader.prefetch_leader - 1);
        if (audit.demand_arrived == ~u64{0}) audit.demand_arrived = cycle_;
      }
      for (auto& w : op.waiters) {
        w.downstream_joined = cycle_; w.merged = true;
        if (!op.ifetch) w.l1_capacity_wait = stats_.l1_full_cycles - w.l1_full_at_miss;
      }
      leader.waiters.insert(leader.waiters.end(), std::make_move_iterator(op.waiters.begin()),
                            std::make_move_iterator(op.waiters.end()));
      ++stats_.request_merges; stats_.late_prefetch_merges += upgrade;
      set_state(op, State::Done); break;
    }
  }
  allocate_first_level(false);
  if (config_.model_itlb) allocate_first_level(true);
  if (config_.l1_stride_compression) dispatch_group();
  handle_shared_miss();
  bool queued_this_cycle = false;
  const auto enqueue_ptw = [&]() {
    if (queued_this_cycle || occupancy()[2] >= config_.ptw_queue_entries) return;
    auto* op = select(State::PTWQueueWait, 5);
    if (!op) return;
    const u64 admission_wait = cycle_ - op->ptw_wait_started;
    ++stats_.ptw_admission_wait_count;
    stats_.ptw_admission_wait_sum += admission_wait;
    stats_.ptw_admission_wait_max = std::max(stats_.ptw_admission_wait_max, admission_wait);
    stats_.ptw_admission_wait_samples.push_back(admission_wait);
    set_state(*op, State::WalkWait);
    op->ptw_enqueued = cycle_;
    if (prefetch_.audit_prefetch_lifecycle && op->prefetch_leader)
      prefetch_timeline_.at(op->prefetch_leader - 1).ptw_admitted = cycle_;
    ++stats_.ptw_queue_enqueues;
    queued_this_cycle = true;
  };
  enqueue_ptw();
  start_walks();
  // A launch can free a full pending queue. Reuse that entry for one admission
  // in this cycle, without inserting a spurious one-cycle full-queue bubble.
  enqueue_ptw();
  issue_walk_steps();
  probe(State::STWait, State::STProbe, stlb_, config_.stlb_ports, config_.stlb.latency, 2);
  probe(State::PBWait, State::PBProbe, pb_, config_.pb_ports, config_.pb.latency, 1, &fill_used);
  probe(State::L1Wait, State::L1Probe, l1_, config_.l1_ports, config_.l1.latency, 0);
  if (config_.model_itlb) probe(State::L1Wait, State::L1Probe, itlb_, config_.itlb_ports, config_.itlb.latency, 9);
  service_prefetch(fill_used);
  record_occupancy();
  for (auto it = operations_.begin(); it != operations_.end();)
    if (it->second.state == State::Done) {
      if (!state_counts_[state_index(State::Done)] || state_ids_[state_index(State::Done)].erase(it->first) != 1)
        throw std::logic_error("MMU done-state index is inconsistent");
      --state_counts_[state_index(State::Done)];
      it = operations_.erase(it);
    } else ++it;
  ++cycle_;
}
void Model::run(u64 maximum_ticks) {
  for (u64 n = 0; n < maximum_ticks && !idle(); ++n) tick();
  if (!idle()) throw std::runtime_error("MMU did not drain before timeout");
}
std::vector<Response> Model::take_completed() { auto result = std::move(responses_); responses_.clear(); return result; }
void Model::clear_translation_caches(bool l1, bool stlb, bool pb, bool psc) {
  require(idle(), "cache reset only allowed between quiescent test phases");
  if (l1) { l1_.clear(); itlb_.clear(); }
  if (stlb) stlb_.clear();
  if (pb) {
    pb_.clear();
    retained_prefetch_.clear();
    for (auto& a : prefetch_audit_) if (a.outcome == "resident") a.outcome = "evicted";
  }
  if (psc) for (auto& cache : psc_) cache.clear();
}
} // namespace pim::mmu
