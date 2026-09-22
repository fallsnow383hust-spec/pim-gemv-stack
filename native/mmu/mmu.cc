#include "mmu.h"

#include <algorithm>
#include <fstream>
#include <limits>
#include <stdexcept>

namespace pim::mmu {
namespace {
u64 base(u64 address, unsigned shift) { return address & ~((u64{1} << shift) - 1); }
unsigned level_shift(unsigned level) { return 12 + 9 * (level - 1); }
void require(bool condition, const char* message) { if (!condition) throw std::invalid_argument(message); }
}

void Config::validate() const {
  for (auto cache : {l1, stlb, pb, psc[0], psc[1], psc[2]})
    require(cache.entries && cache.ways && cache.entries % cache.ways == 0 && cache.latency,
            "cache capacity/ways/latency must be positive and divisible");
  for (auto n : {l1_mshrs, stlb_mshrs, ptw_queue_entries, walkers, ingress, max_waiters, demand_quota,
                 psc_latency, memory_latency, memory_slots, l1_ports, pb_ports,
                 stlb_ports, walk_ports, memory_ports, fill_ports})
    require(n > 0, "resource sizes and latencies must be positive");
}

Config Config::read(const std::string& path) {
  Config c;
  std::map<std::string, unsigned*> keys{
    {"l1_entries", &c.l1.entries}, {"l1_ways", &c.l1.ways}, {"l1_latency", &c.l1.latency},
    {"stlb_entries", &c.stlb.entries}, {"stlb_ways", &c.stlb.ways}, {"stlb_latency", &c.stlb.latency},
    {"pb_entries", &c.pb.entries}, {"pb_ways", &c.pb.ways}, {"pb_latency", &c.pb.latency},
    {"pml4_entries", &c.psc[0].entries}, {"pml4_ways", &c.psc[0].ways},
    {"pdp_entries", &c.psc[1].entries}, {"pdp_ways", &c.psc[1].ways},
    {"pd_entries", &c.psc[2].entries}, {"pd_ways", &c.psc[2].ways},
    {"l1_mshrs", &c.l1_mshrs}, {"stlb_mshrs", &c.stlb_mshrs},
    {"ptw_queue_entries", &c.ptw_queue_entries}, {"walkers", &c.walkers},
    {"ingress", &c.ingress}, {"max_waiters", &c.max_waiters}, {"demand_quota", &c.demand_quota},
    {"psc_latency", &c.psc_latency}, {"memory_latency", &c.memory_latency},
    {"memory_slots", &c.memory_slots}, {"l1_ports", &c.l1_ports}, {"pb_ports", &c.pb_ports},
    {"stlb_ports", &c.stlb_ports}, {"walk_ports", &c.walk_ports},
    {"memory_ports", &c.memory_ports}, {"fill_ports", &c.fill_ports}};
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
    if (key == "merge_memory_lines") {
      require(value <= 1, "merge_memory_lines must be boolean");
      c.merge_memory_lines = value != 0;
    } else {
      auto it = keys.find(key);
      require(it != keys.end(), "unknown config key");
      *it->second = static_cast<unsigned>(value);
    }
  }
  require(input.eof(), "malformed config");
  require(seen.size() == keys.size() + 1, "incomplete config");
  c.validate();
  return c;
}

Cache::Cache(CacheConfig config) : config_(config) {
  require(config.entries && config.ways && config.entries % config.ways == 0, "bad cache geometry");
  sets_.resize(config.entries / config.ways);
}
std::optional<Entry> Cache::find(u64 asid, u64 va) {
  // PSC uses shifts 39/30/21; TLB uses 30/21/12. Unsupported tags cannot match.
  for (unsigned shift : {12u, 21u, 30u, 39u}) {
    auto& set = sets_[(va >> shift) % sets_.size()];
    for (auto& slot : set)
      if (slot.entry.asid == asid && slot.entry.shift == shift && slot.entry.va == base(va, shift)) {
        slot.age = ++age_;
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

bool PageTable::canonical(u64 va) { return (va >> 47) == 0 || (va >> 47) == 0x1ffff; }
u64 PageTable::allocate_table() { u64 result = next_table_; next_table_ += 4096; return result; }
void PageTable::map(const Entry& e) {
  require(!frozen_, "mapping is immutable after first accepted request; shootdown not modeled");
  require(e.shift == 12 || e.shift == 21 || e.shift == 30, "unsupported page size");
  require(canonical(e.va), "noncanonical VA");
  require(base(e.va, e.shift) == e.va && base(e.pa, e.shift) == e.pa, "unaligned mapping");
  require(e.pa < 0x000F000000000000ULL, "PA overlaps reserved page-table region or exceeds 52 bits");
  for (const auto& old : mappings_) if (old.asid == e.asid)
    require(base(e.va, std::max(e.shift, old.shift)) != base(old.va, std::max(e.shift, old.shift)), "overlapping mapping");
  auto root_it = roots_.find(e.asid);
  if (root_it == roots_.end()) root_it = roots_.emplace(e.asid, allocate_table()).first;
  u64 table = root_it->second;
  for (unsigned level = 4; level > 0; --level) {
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
  mappings_.push_back(e);
}
u64 PageTable::root(u64 asid) const { auto it = roots_.find(asid); return it == roots_.end() ? 0 : it->second; }
Descriptor PageTable::read(u64 pa) const { auto it = entries_.find(pa); return it == entries_.end() ? Descriptor{} : it->second; }

Model::Model(Config c, MemoryPort* memory_port, PrefetchConfig prefetch) : config_(c), l1_(c.l1), stlb_(c.stlb), pb_(c.pb),
    psc_{Cache(c.psc[0]), Cache(c.psc[1]), Cache(c.psc[2])}, memory_port_(memory_port), prefetch_(prefetch) {
  config_.validate(); prefetch_.validate();
  prefetch_stats_.atp_enable_counter = prefetch_.atp_enable_init;
  prefetch_stats_.atp_select1_counter = prefetch_.atp_select1_init;
  prefetch_stats_.atp_select2_counter = prefetch_.atp_select2_init;
}
bool Model::Operation::demand() const {
  return std::any_of(waiters.begin(), waiters.end(), [](auto& w) { return w.request.kind == Kind::Demand; });
}
bool Model::submit(const Request& r) {
  if (outstanding_ >= config_.ingress) { ++stats_.rejected; return false; }
  table_.freeze();
  Operation op{};
  op.id = next_id_++; op.asid = r.asid; op.va = r.va;
  op.prefetch_leader = r.prefetch_ticket;
  op.waiters.push_back({r, cycle_});
  operations_.emplace(op.id, std::move(op));
  ++outstanding_; ++stats_.accepted;
  stats_.peak_ingress = std::max(stats_.peak_ingress, outstanding_);
  if (r.kind == Kind::Demand) observe_demand(r);
  return true;
}
std::array<u64, 5> Model::occupancy() const {
  std::array<u64, 5> n{0, 0, 0, 0, memory_.size()};
  for (auto& [id, op] : operations_) {
    (void)id;
    n[0] += op.l1_reserved;
    n[1] += op.stlb_reserved;
    n[2] += op.state == State::WalkWait;
    n[3] += op.walker_reserved;
  }
  return n;
}
Model::Operation* Model::select(State state, unsigned arbiter, const std::function<bool(const Operation&)>& eligible) {
  Operation* d = nullptr; Operation* p = nullptr;
  for (auto& [id, op] : operations_) {
    (void)id;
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
void Model::finish(Operation& op) {
  if (op.walker_reserved) {
    const u64 service = cycle_ - op.walk_started;
    ++stats_.walk_service_count;
    stats_.walk_service_sum += service;
    stats_.walk_service_max = std::max(stats_.walk_service_max, service);
    stats_.walk_service_samples.push_back(service);
  }
  for (auto& w : op.waiters) {
    const auto& r = w.request;
    bool fault = op.fault || !op.result || (r.write ? !op.result->writable : !op.result->readable);
    u64 pa = fault ? 0 : op.result->pa + (r.va - op.result->va);
    responses_.push_back({r.tag, r.va, pa, w.submitted, cycle_, op.result ? op.result->shift : 0, r.kind, fault, op.path});
    ++stats_.completed; stats_.faults += fault; --outstanding_;
    if (r.kind == Kind::Demand) ++stats_.demand_completed;
    else {
      ++stats_.prefetch_completed;
      if (r.prefetch_ticket) {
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
  op.l1_reserved = op.stlb_reserved = op.walker_reserved = false;
  op.state = State::Done;
}
void Model::consume_pte(Operation& op, u64 address) {
  auto descriptor = table_.read(address);
  if (!descriptor.present) { op.fault = true; op.path = "page-fault"; op.state = State::FillWait; return; }
  if (descriptor.leaf) {
    adjacent(op, address, descriptor);
    sbfp_line(op, address, descriptor);
    op.result = Entry{op.asid, base(op.va, descriptor.shift), descriptor.address, descriptor.shift, descriptor.readable, descriptor.writable};
    op.state = State::FillWait; return;
  }
  require(op.level > 1, "nonleaf at final level");
  unsigned shift = level_shift(op.level);
  psc_[4 - op.level].insert({op.asid, base(op.va, shift), descriptor.address, shift, true, true});
  op.table = descriptor.address; --op.level; op.state = State::MemoryWait;
}
void Model::complete_memory_line(u64 line) {
  auto it = std::find_if(memory_.begin(), memory_.end(), [&](const auto& read) { return read.line == line; });
  if (it == memory_.end()) throw std::logic_error("unowned or duplicate page-table memory response");
  const u64 latency = cycle_ - it->issued;
  stats_.memory_latency_sum += latency;
  stats_.memory_latency_max = std::max(stats_.memory_latency_max, latency);
  for (auto [id, pte] : it->consumers) consume_pte(operations_.at(id), pte);
  memory_.erase(it);
}
void Model::probe(State waiting, State probing, Cache& cache, unsigned ports, unsigned latency, unsigned arbiter) {
  for (unsigned n = 0; n < ports; ++n) {
    auto* op = select(waiting, arbiter); if (!op) break;
    op->result = cache.find(op->asid, op->va);
    if (waiting == State::L1Wait && !op->result && op->demand()) ++stats_.demand_l1_misses;
    op->state = probing; op->ready = cycle_ + latency;
  }
}
void Model::record_occupancy() {
  auto n = occupancy();
  stats_.peak_l1 = std::max(stats_.peak_l1, n[0]); stats_.peak_stlb = std::max(stats_.peak_stlb, n[1]);
  stats_.peak_ptw_queue = std::max(stats_.peak_ptw_queue, n[2]);
  stats_.peak_walkers = std::max(stats_.peak_walkers, n[3]); stats_.peak_memory = std::max(stats_.peak_memory, n[4]);
  stats_.l1_occupancy_sum += n[0]; stats_.stlb_occupancy_sum += n[1];
  stats_.ptw_queue_occupancy_sum += n[2]; stats_.walker_occupancy_sum += n[3];
  auto has = [&](State s) { return std::any_of(operations_.begin(), operations_.end(), [&](auto& p) { return p.second.state == s; }); };
  stats_.l1_full_cycles += n[0] == config_.l1_mshrs && has(State::L1Miss);
  stats_.stlb_full_cycles += n[1] == config_.stlb_mshrs && has(State::STMiss);
  stats_.ptw_queue_full_cycles += n[2] == config_.ptw_queue_entries && has(State::PTWQueueWait);
  stats_.walker_full_cycles += n[3] == config_.walkers && has(State::WalkWait);
  stats_.walker_busy_cycles += n[3] != 0;
  stats_.walker_saturated_cycles += n[3] == config_.walkers;
  stats_.memory_full_cycles += n[4] == config_.memory_slots && has(State::MemoryWait);
  stats_.ingress_full_cycles += outstanding_ == config_.ingress;
  if (n[0] > config_.l1_mshrs || n[1] > config_.stlb_mshrs || n[2] > config_.ptw_queue_entries ||
      n[3] > config_.walkers || n[4] > config_.memory_slots)
    throw std::logic_error("resource capacity exceeded");
}
void Model::tick() {
  // All events due at C complete before new stage issues at C; every stage has
  // positive latency. Sampling is after dispatch. Responses/fill fanout ideal.
  for (auto& [id, op] : operations_) {
    (void)id;
    if (op.ready > cycle_) continue;
    if (op.state == State::L1Probe) {
      if (!PageTable::canonical(op.va)) { op.fault = true; op.path = "noncanonical"; finish(op); }
      else if (op.result) { ++stats_.l1_hits; op.path = "l1"; finish(op); }
      else op.state = State::L1Miss;
    } else if (op.state == State::PBProbe) {
      if (op.result) {
        ++stats_.pb_hits; op.path = "pb";
        if (op.demand()) {
          const bool usable = std::any_of(op.waiters.begin(), op.waiters.end(), [&](const auto& w) {
            return w.request.kind == Kind::Demand && (w.request.write ? op.result->writable : op.result->readable);
          });
          if (usable) use_prefetch(op.result->prefetch_ticket, cycle_, op);
          l1_.insert(*op.result); stlb_.insert(*op.result); pb_.erase(*op.result);
          if (op.result->prefetch_ticket) {
            auto& a = prefetch_audit_.at(op.result->prefetch_ticket - 1);
            if (a.outcome == "resident") a.outcome = "evicted"; // permission fault consumed the entry
          }
        }
        finish(op);
      } else {
        sbfp_sampler_probe(op);
        op.state = State::STMiss;
      }
    } else if (op.state == State::STProbe) {
      if (op.result) {
        ++stats_.stlb_hits; op.path = "stlb";
        if (op.demand()) l1_.insert(*op.result);
        finish(op);
      } else {
        observe_tlb_miss(op);
        op.state = State::PBWait;
      }
    } else if (op.state == State::PSCProbe) {
      if (op.result) { op.table = op.result->pa; op.level = (op.result->shift - 12) / 9; op.result.reset(); }
      if (!op.table) { op.fault = true; op.path = "no-asid-root"; op.state = State::FillWait; }
      else op.state = State::MemoryWait;
    }
  }
  if (memory_port_ != nullptr) {
    for (u64 line : memory_port_->take_completed()) complete_memory_line(line);
  } else {
    std::vector<u64> completed_lines;
    for (const auto& read : memory_) if (read.ready <= cycle_) completed_lines.push_back(read.line);
    for (u64 line : completed_lines) complete_memory_line(line);
  }
  unsigned fill_used = 0;
  for (; fill_used < config_.fill_ports; ++fill_used) {
    auto* op = select(State::FillWait, 8); if (!op) break;
    if (!op->fault && op->result) {
      if (op->demand()) { l1_.insert(*op->result); stlb_.insert(*op->result); }
      else {
        for (const auto& w : op->waiters) if (w.request.prefetch_ticket) {
          op->result->prefetch_ticket = w.request.prefetch_ticket;
          break;
        }
        insert_pb(*op->result);
      }
    }
    finish(*op);
  }
  // Merge by a size-independent 4KB key before allocating another MSHR.
  // Same huge-page/different-4KB requests may independently walk until learned.
  for (auto& [id, op] : operations_) {
    if (op.state != State::L1Miss) continue;
    for (auto& [leader_id, leader] : operations_) {
      if (leader_id == id || !leader.l1_reserved || leader.state == State::Done ||
          leader.asid != op.asid || (leader.va >> 12) != (op.va >> 12) ||
          leader.waiters.size() + op.waiters.size() > config_.max_waiters) continue;
      bool upgrade = !leader.demand() && op.demand();
      if (upgrade && leader.prefetch_leader) {
        auto& audit = prefetch_audit_.at(leader.prefetch_leader - 1);
        if (audit.demand_arrived == ~u64{0}) audit.demand_arrived = cycle_;
      }
      leader.waiters.insert(leader.waiters.end(), op.waiters.begin(), op.waiters.end());
      ++stats_.request_merges; stats_.late_prefetch_merges += upgrade;
      op.state = State::Done; break;
    }
  }
  // One miss allocation per cycle, independent of the tag lookup port.
  if (occupancy()[0] < config_.l1_mshrs) {
    auto* op = select(State::L1Miss, 3);
    if (op) {
      // Queued L1 misses follow the lower path, which observes intervening fills
      // through its real PB/STLB probes. There is no zero-cycle retry lookup.
      op->l1_reserved = true; op->state = State::STWait;
    }
  }
  if (occupancy()[1] < config_.stlb_mshrs) {
    auto* op = select(State::STMiss, 4);
    if (op) {
      op->stlb_reserved = true;
      op->state = State::PTWQueueWait;
      op->ptw_wait_started = cycle_;
    }
  }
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
    op->state = State::WalkWait;
    op->ptw_enqueued = cycle_;
    ++stats_.ptw_queue_enqueues;
    queued_this_cycle = true;
  };
  enqueue_ptw();
  for (unsigned n = 0; n < config_.walk_ports && occupancy()[3] < config_.walkers; ++n) {
    auto* op = select(State::WalkWait, 6); if (!op) break;
    const u64 queue_wait = cycle_ - op->ptw_enqueued;
    ++stats_.ptw_queue_wait_count;
    stats_.ptw_queue_wait_sum += queue_wait;
    stats_.ptw_queue_wait_max = std::max(stats_.ptw_queue_wait_max, queue_wait);
    stats_.ptw_queue_wait_samples.push_back(queue_wait);
    op->walker_reserved = true; op->table = table_.root(op->asid); op->level = 4;
    op->walk_started = cycle_;
    op->result.reset();
    for (auto& cache : psc_) if (auto entry = cache.find(op->asid, op->va)) op->result = entry;
    stats_.psc_hits += op->result.has_value();
    op->state = State::PSCProbe; op->ready = cycle_ + config_.psc_latency; op->path = "walk";
    ++stats_.walks; stats_.walk_start_cycles.push_back(cycle_);
    if (op->demand()) ++stats_.demand_walks; else ++stats_.prefetch_walks;
  }
  // A launch can free a full pending queue. Reuse that entry for one admission
  // in this cycle, without inserting a spurious one-cycle full-queue bubble.
  enqueue_ptw();
  for (unsigned n = 0; n < config_.memory_ports; ++n) {
    auto* op = select(State::MemoryWait, 7, [&](const Operation& candidate) {
      u64 pte = candidate.table + ((candidate.va >> level_shift(candidate.level)) & 511) * 8;
      // An external cache hierarchy returns a physical line identity, so the
      // MMU owns one outstanding transaction per line. The isolated model
      // retains the configurable merge switch used by Stage 2 experiments.
      const bool merge = memory_port_ != nullptr || config_.merge_memory_lines;
      return memory_.size() < config_.memory_slots || (merge &&
        std::any_of(memory_.begin(), memory_.end(), [&](auto& m) { return m.line == base(pte, 6); }));
    });
    if (!op) break;
    u64 pte = op->table + ((op->va >> level_shift(op->level)) & 511) * 8;
    const u64 line = base(pte, 6);
    const bool merge = memory_port_ != nullptr || config_.merge_memory_lines;
    auto it = std::find_if(memory_.begin(), memory_.end(), [&](auto& m) { return merge && m.line == line; });
    if (it != memory_.end()) { it->consumers.emplace_back(op->id, pte); ++stats_.memory_line_merges; }
    else {
      if (memory_port_ != nullptr && !memory_port_->issue(line)) {
        ++stats_.memory_port_rejections;
        break;
      }
      const u64 ready = memory_port_ == nullptr ? cycle_ + config_.memory_latency : std::numeric_limits<u64>::max();
      memory_.push_back({line, cycle_, ready, {{op->id, pte}}}); ++stats_.memory_transactions;
    }
    ++stats_.pte_references; op->state = State::MemoryPending;
    if (op->demand()) ++stats_.demand_pte_references; else ++stats_.prefetch_pte_references;
  }
  probe(State::STWait, State::STProbe, stlb_, config_.stlb_ports, config_.stlb.latency, 2);
  probe(State::PBWait, State::PBProbe, pb_, config_.pb_ports, config_.pb.latency, 1);
  probe(State::L1Wait, State::L1Probe, l1_, config_.l1_ports, config_.l1.latency, 0);
  service_prefetch(fill_used);
  record_occupancy();
  for (auto it = operations_.begin(); it != operations_.end();)
    if (it->second.state == State::Done) it = operations_.erase(it); else ++it;
  ++cycle_;
}
void Model::run(u64 maximum_ticks) {
  for (u64 n = 0; n < maximum_ticks && !idle(); ++n) tick();
  if (!idle()) throw std::runtime_error("MMU did not drain before timeout");
}
std::vector<Response> Model::take_completed() { auto result = std::move(responses_); responses_.clear(); return result; }
void Model::clear_translation_caches(bool l1, bool stlb, bool pb, bool psc) {
  require(idle(), "cache reset only allowed between quiescent test phases");
  if (l1) l1_.clear();
  if (stlb) stlb_.clear();
  if (pb) {
    pb_.clear();
    for (auto& a : prefetch_audit_) if (a.outcome == "resident") a.outcome = "evicted";
  }
  if (psc) for (auto& cache : psc_) cache.clear();
}
} // namespace pim::mmu
