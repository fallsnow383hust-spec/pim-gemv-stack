#include "mmu.h"
#include <algorithm>
#include <limits>
#include <stdexcept>

namespace pim::mmu {
void PrefetchConfig::validate() const {
  if (policy != "none" && policy != "next_page" && policy != "pc_stride" && policy != "adjacent_pte")
    throw std::invalid_argument("unknown translation prefetch policy");
  if (!distance || distance > 32 || !queue || !outstanding || !issue_ports || !history || !adjacent_latency)
    throw std::invalid_argument("invalid prefetch resources/distance");
}
void Model::candidate(const Request& trigger, u64 va, std::optional<Entry> entry) {
  if (prefetch_stopped_) return;
  ++prefetch_stats_.candidates;
  va &= ~u64{4095};
  if (!PageTable::canonical(va)) { ++prefetch_stats_.invalid; return; }
  const u64 target_vpn = va >> 12;
  if (std::find(trigger.known_instruction_vpns.begin(), trigger.known_instruction_vpns.end(), target_vpn) !=
      trigger.known_instruction_vpns.end()) {
    ++prefetch_stats_.duplicate;
    ++prefetch_stats_.known_demand_duplicate;
    return;
  }
  const auto key = std::make_pair(trigger.asid, target_vpn);
  if (std::find(recent_prefetch_.begin(), recent_prefetch_.end(), key) != recent_prefetch_.end()) {
    ++prefetch_stats_.duplicate; return;
  }
  if (prefetch_queue_.size() == prefetch_.queue) { ++prefetch_stats_.queue_dropped; return; }
  const u64 ticket = prefetch_audit_.size() + 1;
  PrefetchAudit a;
  a.ticket = ticket; a.asid = trigger.asid; a.pc = trigger.pc; a.instruction = trigger.instruction;
  a.trigger_va = trigger.va; a.va = va; a.generated = cycle_; a.source = prefetch_.policy;
  a.trigger_pim = trigger.pim;
  if (entry) { a.shift = entry->shift; entry->prefetch_ticket = ticket; }
  prefetch_audit_.push_back(a);
  prefetch_queue_.push_back({ticket, cycle_ + (entry ? prefetch_.adjacent_latency : 1), entry});
  recent_prefetch_.push_back(key);
  if (recent_prefetch_.size() > prefetch_.history) recent_prefetch_.pop_front();
  prefetch_stats_.peak_queue = std::max<u64>(prefetch_stats_.peak_queue, prefetch_queue_.size());
}
void Model::observe_demand(const Request& r) {
  if (prefetch_stopped_ || prefetch_.policy == "none" || prefetch_.policy == "adjacent_pte") return;
  const u64 vpn = r.va >> 12;
  if (prefetch_.policy == "next_page") {
    if (vpn <= (std::numeric_limits<u64>::max() >> 12) - prefetch_.distance)
      candidate(r, (vpn + prefetch_.distance) << 12);
  } else {
    // FIFO PC table, observing actual accepted demand order. No PC splitting
    // by hidden operand labels and no access to future records or mappings.
    auto it = std::find_if(history_.begin(), history_.end(), [&](const auto& h) { return h.asid == r.asid && h.pc == r.pc; });
    if (it == history_.end()) {
      if (history_.size() == prefetch_.history) history_.pop_front();
      history_.push_back({r.asid, r.pc, vpn, 0, 0}); return;
    }
    if (vpn == it->vpn) return;
    const auto delta = static_cast<std::int64_t>(vpn) - static_cast<std::int64_t>(it->vpn);
    it->confidence = delta == it->delta ? std::min(3u, it->confidence + 1) : 1;
    it->delta = delta; it->vpn = vpn;
    if (it->confidence >= 2) {
      const auto target = static_cast<std::int64_t>(vpn) + delta * prefetch_.distance;
      if (target >= 0 && static_cast<u64>(target) <= (std::numeric_limits<u64>::max() >> 12))
        candidate(r, static_cast<u64>(target) << 12);
    }
  }
}
void Model::insert_pb(const Entry& entry) {
  auto old = pb_.insert(entry);
  if (old && old->prefetch_ticket && old->prefetch_ticket != entry.prefetch_ticket) {
    auto& a = prefetch_audit_.at(old->prefetch_ticket - 1);
    if (a.outcome == "resident") a.outcome = "evicted";
  }
  if (entry.prefetch_ticket) {
    auto& a = prefetch_audit_.at(entry.prefetch_ticket - 1);
    a.outcome = "resident"; a.filled = cycle_; a.shift = entry.shift;
  }
}
void Model::use_prefetch(u64 ticket, u64 use_cycle) {
  if (!ticket) return;
  auto& a = prefetch_audit_.at(ticket - 1);
  // A probe may have captured the translation before a concurrent eviction;
  // its later response remains a valid use of that ticket.
  if (a.outcome == "resident" || a.outcome == "evicted") { a.outcome = "timely"; a.first_use = use_cycle; }
}
void Model::adjacent(const Operation& op, u64 pte, const Descriptor& descriptor) {
  if (prefetch_.policy != "adjacent_pte" || prefetch_stopped_ || !op.demand()) return;
  // Only inspect descriptors in the physical 64B line that actually returned.
  // A nonleaf neighbor is never interpreted as a huge-page translation.
  const unsigned shift = descriptor.shift;
  const u64 leaf_va = op.va & ~((u64{1} << shift) - 1);
  const u64 group_va = leaf_va & ~((u64{1} << (shift + 3)) - 1);
  const auto& trigger = std::find_if(op.waiters.begin(), op.waiters.end(), [](const auto& w) {
    return w.request.kind == Kind::Demand;
  })->request;
  for (unsigned i = 0; i < 8; ++i) {
    const u64 address = (pte & ~u64{63}) + i * 8;
    if (address == pte) continue;
    const auto d = table_.read(address);
    if (!d.present || !d.leaf || d.shift != shift) continue;
    const u64 va = group_va + (u64{i} << shift);
    candidate(trigger, va, Entry{op.asid, va, d.address, d.shift, d.readable, d.writable});
  }
}
void Model::service_prefetch(unsigned& fill_used) {
  for (unsigned n = 0; n < prefetch_.issue_ports && !prefetch_queue_.empty(); ++n) {
    const auto& c = prefetch_queue_.front();
    if (c.ready > cycle_) break;
    auto& a = prefetch_audit_.at(c.ticket - 1);
    if (c.entry) {
      if (fill_used == config_.fill_ports) break;
      ++fill_used; ++prefetch_stats_.adjacent_installs;
      a.issued = cycle_; insert_pb(*c.entry);
    } else {
      // Leave at least one ingress waiter for demand; shared MSHRs/walkers
      // still use the existing quota arbiter and incur real cache/DRAM cost.
      if (prefetch_inflight_ >= prefetch_.outstanding || outstanding_ + 1 >= config_.ingress) break;
      Request r{a.ticket, a.asid, a.va, Kind::Prefetch, false}; r.prefetch_ticket = a.ticket;
      if (!submit(r)) break;
      a.issued = cycle_; a.outcome = "inflight";
      ++prefetch_inflight_; ++prefetch_stats_.walk_requests;
      prefetch_stats_.peak_outstanding = std::max(prefetch_stats_.peak_outstanding, prefetch_inflight_);
    }
    ++prefetch_stats_.issued; prefetch_queue_.pop_front();
  }
}
void Model::stop_prefetch() {
  prefetch_stopped_ = true;
  for (const auto& c : prefetch_queue_) prefetch_audit_.at(c.ticket - 1).outcome = "cancelled";
  prefetch_queue_.clear();
}
} // namespace pim::mmu
