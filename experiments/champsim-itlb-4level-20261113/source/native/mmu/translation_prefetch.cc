#include "mmu.h"

#include <algorithm>
#include <array>
#include <cstdint>
#include <limits>
#include <stdexcept>

namespace pim::mmu {
namespace {
constexpr u64 kNoCycle = ~u64{0};
constexpr u64 kMaxVpn = std::numeric_limits<u64>::max() >> 12;

bool atp_policy(const std::string& policy) { return policy == "atp" || policy == "atp_sbfp"; }
bool sbfp_policy(const std::string& policy) { return policy == "sbfp" || policy == "atp_sbfp"; }

bool valid_vpn(std::int64_t vpn) {
  return vpn >= 0 && static_cast<u64>(vpn) <= kMaxVpn && PageTable::canonical(static_cast<u64>(vpn) << 12);
}

void append_unique(std::vector<u64>& values, std::int64_t vpn) {
  if (!valid_vpn(vpn)) return;
  const auto value = static_cast<u64>(vpn);
  if (std::find(values.begin(), values.end(), value) == values.end()) values.push_back(value);
}

bool known_sibling(const Request& trigger, u64 vpn) {
  return std::find(trigger.known_instruction_vpns.begin(), trigger.known_instruction_vpns.end(), vpn) !=
         trigger.known_instruction_vpns.end();
}

int fdt_index(int distance) {
  if (distance >= -7 && distance <= -1) return distance + 7;
  if (distance >= 1 && distance <= 7) return distance + 6;
  return -1;
}

int fdt_distance(unsigned index) { return index < 7 ? static_cast<int>(index) - 7 : static_cast<int>(index) - 6; }

void sat_inc(unsigned& value, unsigned maximum) { value = std::min(maximum, value + 1); }
void sat_dec(unsigned& value) { if (value) --value; }
} // namespace

void PrefetchConfig::validate() const {
  if (scope != "all" && scope != "pim") throw std::invalid_argument("unknown prefetch scope");
  if (policy != "none" && policy != "next_page" && policy != "pc_stride" && policy != "pc_role_stride" &&
      policy != "pim_matrix_base_stride" && policy != "adjacent_pte" && policy != "atp" &&
      policy != "sbfp" && policy != "atp_sbfp" && policy != "perfect_pim_sequence" &&
      policy != "ideal_pim_pb")
    throw std::invalid_argument("unknown translation prefetch policy");
  if (!distance || distance > 32 || !queue || !outstanding || !issue_ports || !history ||
      !adjacent_latency || !fpq_entries || !sampler_entries || fdt_threshold > 1023 ||
      atp_enable_init > 255 || atp_select1_init > 63 || atp_select2_init > 3)
    throw std::invalid_argument("invalid prefetch resources/distance/counters");
  if (policy == "perfect_pim_sequence" &&
      (scope != "pim" || suppress_known_pim_pages ||
       (exact_timing != "fixed" && exact_timing != "adaptive" && exact_timing != "rolling" &&
        exact_timing != "cross") ||
       (distance != 8 && distance != 16 && distance != 24)))
    throw std::invalid_argument("invalid perfect PIM prefetch experiment settings");
  if (exact_timing == "cross" &&
      (!cross_distance || cross_distance > 16 || (cross_loop_only && cross_distance != 1)))
    throw std::invalid_argument("invalid cross-instruction prediction distance");
}

bool Model::suppress_known_page(const Request& trigger, u64 vpn) const {
  // The switch is scoped to PIM. CPU requests also carry their instruction's
  // known pages and retain the legacy suppression regardless of this switch.
  return known_sibling(trigger, vpn) && (!trigger.pim || prefetch_.suppress_known_pim_pages);
}

bool Model::candidate(const Request& trigger, u64 va, std::optional<Entry> entry,
                      const std::string& source, int free_distance, u64 target_occurrence) {
  if (prefetch_stopped_ || (prefetch_.scope == "pim" && !trigger.pim)) return false;
  ++prefetch_stats_.candidates;
  va &= ~u64{4095};
  if (!PageTable::canonical(va)) { ++prefetch_stats_.invalid; return false; }
  u64 ticket = 0;
  const auto append_audit = [&](const std::string& outcome) {
    PrefetchAudit audit;
    audit.ticket = prefetch_audit_.size() + 1;
    audit.asid = trigger.asid;
    audit.pc = trigger.pc;
    audit.instruction = trigger.instruction;
    audit.trigger_va = trigger.va;
    audit.va = va;
    audit.generated = cycle_;
    audit.source = source.empty() ? prefetch_.policy : source;
    audit.trigger_pim = trigger.pim;
    audit.operand_role = trigger.operand_role;
    audit.target_known_pim_page = trigger.pim && known_sibling(trigger, va >> 12);
    audit.free_distance = free_distance;
    audit.known_instruction_vpns = trigger.known_instruction_vpns;
    audit.target_occurrence = target_occurrence;
    audit.semantic_outcome = target_occurrence == kNoCycle ? "not_applicable" : "pending";
    audit.outcome = outcome;
    if (entry) { audit.shift = entry->shift; entry->prefetch_ticket = audit.ticket; }
    prefetch_audit_.push_back(std::move(audit));
    if (prefetch_.audit_prefetch_lifecycle) prefetch_timeline_.emplace_back();
    if (target_occurrence != kNoCycle)
      base_pending_[{trigger.asid, trigger.pc, target_occurrence}].push_back(prefetch_audit_.back().ticket);
    return prefetch_audit_.back().ticket;
  };
  // Base-prediction accuracy is audited before finite-queue and duplicate
  // admission. Otherwise a correct prediction dropped by the mechanism would
  // silently disappear from the accuracy denominator.
  if (target_occurrence != kNoCycle) ticket = append_audit("not_admitted");
  const u64 target_vpn = va >> 12;
  if (suppress_known_page(trigger, target_vpn)) {
    ++prefetch_stats_.duplicate;
    ++prefetch_stats_.known_demand_duplicate;
    if (prefetch_.audit_prefetch_lifecycle && !ticket) append_audit("known_demand_duplicate");
    return false;
  }
  const auto key = std::make_pair(trigger.asid, target_vpn);
  if (std::find(recent_prefetch_.begin(), recent_prefetch_.end(), key) != recent_prefetch_.end()) {
    ++prefetch_stats_.duplicate;
    if (prefetch_.audit_prefetch_lifecycle && !ticket) append_audit("recent_duplicate");
    return false;
  }
  if (prefetch_queue_.size() == prefetch_.queue) {
    ++prefetch_stats_.queue_dropped;
    if (prefetch_.audit_prefetch_lifecycle && !ticket) append_audit("queue_full");
    return false;
  }

  if (prefetch_.policy == "perfect_pim_sequence") {
    // Its target has already been validated against this dynamic instruction.
    // Use bounded counters instead of keeping one audit object per prediction.
    Request request{0, trigger.asid, va, Kind::Prefetch, false};
    request.pc = trigger.pc;
    request.instruction = trigger.instruction;
    request.pim = true;
    request.operand_role = 1;
    prefetch_queue_.push_back({0, cycle_ + 1, {}, std::move(request)});
  } else {
    if (!ticket) ticket = append_audit("queued");
    else prefetch_audit_.at(ticket - 1).outcome = "queued";
    prefetch_queue_.push_back({ticket, cycle_ + (entry ? prefetch_.adjacent_latency : 1), entry});
  }
  recent_prefetch_.push_back(key);
  if (recent_prefetch_.size() > prefetch_.history) recent_prefetch_.pop_front();
  prefetch_stats_.peak_queue = std::max<u64>(prefetch_stats_.peak_queue, prefetch_queue_.size());
  return true;
}

void Model::exact_expanded_candidates(const Request& trigger, const std::vector<u64>& addresses,
                                      unsigned ahead) {
  if (prefetch_.exact_timing == "cross") {
    ++prefetch_stats_.cross_batches;
    for (u64 address : addresses) candidate(trigger, address);
    return;
  }
  if (ahead != 8 && ahead != 16 && ahead != 24)
    throw std::logic_error("incorrect perfect prefetch lookahead depth");
  ++prefetch_stats_.exact_batches_at_depth[ahead / 8 - 1];
  for (u64 address : addresses) candidate(trigger, address);
}

bool Model::cross_prefetch_candidate(u64 asid, u64 va) {
  if (l1_.find(asid, va, false) || stlb_.find(asid, va, false) ||
      pb_.find(asid, va, false) || l1_leaders_.count({asid, va >> 12}) ||
      stlb_leaders_.count({asid, va >> 12})) {
    ++prefetch_stats_.cross_resident_skips;
    return false;
  }
  return true;
}

void Model::observe_demand(const Request& r) {
  if (prefetch_.scope == "pim" && !r.pim) return;
  if (prefetch_stopped_ || prefetch_.policy == "none" || prefetch_.policy == "adjacent_pte" ||
      prefetch_.policy == "perfect_pim_sequence" ||
      prefetch_.policy == "ideal_pim_pb" ||
      atp_policy(prefetch_.policy) || sbfp_policy(prefetch_.policy)) return;
  if (prefetch_.policy == "pim_matrix_base_stride") {
    if (r.pim && r.pim_matrix_base) observe_matrix_base(r);
    return;
  }
  const u64 vpn = r.va >> 12;
  if (prefetch_.policy == "next_page") {
    if (vpn <= kMaxVpn - prefetch_.distance) candidate(r, (vpn + prefetch_.distance) << 12);
    return;
  }

  // FIFO table, actual accepted order only. The new policy keys by explicit
  // ISA operand role; legacy pc_stride remains PC-only. No future records.
  auto it = std::find_if(history_.begin(), history_.end(), [&](const auto& h) {
    return h.asid == r.asid && h.pc == r.pc &&
      (prefetch_.policy != "pc_role_stride" || h.role == r.operand_role);
  });
  if (it == history_.end()) {
    if (history_.size() == prefetch_.history) history_.pop_front();
    history_.push_back({r.asid, r.pc, vpn, 0, 0, r.operand_role});
    return;
  }
  if (vpn == it->vpn) return;
  const auto delta = static_cast<std::int64_t>(vpn) - static_cast<std::int64_t>(it->vpn);
  it->confidence = delta == it->delta ? std::min(3u, it->confidence + 1) : 1;
  it->delta = delta;
  it->vpn = vpn;
  if (it->confidence >= 2) {
    const auto target = static_cast<std::int64_t>(vpn) + delta * prefetch_.distance;
    if (valid_vpn(target)) candidate(r, static_cast<u64>(target) << 12);
  }
}

void Model::observe_matrix_base(const Request& r) {
  const u64 vpn = r.va >> 12;
  ++prefetch_stats_.base_observations;
  // This monotonically increasing occurrence number is audit metadata only;
  // it never participates in address prediction or finite-history lookup.
  const u64 occurrence = base_occurrences_[{r.asid, r.pc}]++;
  auto it = std::find_if(history_.begin(), history_.end(), [&](const auto& history) {
    return history.asid == r.asid && history.pc == r.pc;
  });

  // Evaluate address correctness against the intended future dynamic matrix
  // base, not against an arbitrary earlier access that happens to use the page.
  auto pending = base_pending_.find({r.asid, r.pc, occurrence});
  if (pending != base_pending_.end()) for (const u64 ticket : pending->second) {
    auto& audit = prefetch_audit_.at(ticket - 1);
    ++prefetch_stats_.base_evaluated;
    if ((audit.va >> 12) != vpn) {
      audit.semantic_outcome = "wrong_address";
      ++prefetch_stats_.base_wrong;
    } else {
      ++prefetch_stats_.base_correct;
      if (audit.ready != kNoCycle && audit.ready <= cycle_) {
        audit.semantic_outcome = "correct_timely";
        ++prefetch_stats_.base_timely;
      } else {
        audit.semantic_outcome = "correct_late";
        ++prefetch_stats_.base_late;
      }
    }
  }
  if (pending != base_pending_.end()) base_pending_.erase(pending);

  if (it == history_.end()) {
    if (history_.size() == prefetch_.history) history_.pop_front();
    history_.push_back({r.asid, r.pc, vpn, 0, 0});
    return;
  }

  const auto delta = static_cast<std::int64_t>(vpn) - static_cast<std::int64_t>(it->vpn);
  it->confidence = delta == it->delta ? std::min(3u, it->confidence + 1) : 1;
  it->delta = delta;
  it->vpn = vpn;
  if (it->confidence < 2) return;

  const auto target = static_cast<std::int64_t>(vpn) + delta * prefetch_.distance;
  if (!valid_vpn(target)) {
    ++prefetch_stats_.base_raw_predictions;
    ++prefetch_stats_.invalid;
    ++prefetch_stats_.base_evaluated;
    ++prefetch_stats_.base_wrong;
    return;
  }
  ++prefetch_stats_.base_raw_predictions;
  if (candidate(r, static_cast<u64>(target) << 12, {}, "pim_matrix_base_stride", 0,
                occurrence + prefetch_.distance)) {
    ++prefetch_stats_.base_queued_predictions;
  }
}

bool Model::has_pim_demand(const Operation& op) const {
  return std::any_of(op.waiters.begin(), op.waiters.end(), [](const auto& w) {
    return w.request.kind == Kind::Demand && w.request.pim;
  });
}
Request Model::prefetch_trigger(const Operation& op) const {
  // Merged CPU/PIM walks must not lose their PIM trigger just because a CPU
  // request arrived first. With no PIM demand, CPU-only demand feedback is
  // excluded. Pure prefetch walks retain their original trigger provenance.
  if (prefetch_.scope == "pim") {
    auto pim = std::find_if(op.waiters.begin(), op.waiters.end(), [](const auto& w) {
      return w.request.kind == Kind::Demand && w.request.pim;
    });
    if (pim != op.waiters.end()) return pim->request;
  }
  auto demand = std::find_if(op.waiters.begin(), op.waiters.end(), [](const auto& waiter) {
    return waiter.request.kind == Kind::Demand;
  });
  if (demand != op.waiters.end()) return demand->request;

  for (const auto& waiter : op.waiters) {
    if (!waiter.request.prefetch_ticket) continue;
    const auto& audit = prefetch_audit_.at(waiter.request.prefetch_ticket - 1);
    Request trigger{audit.ticket, audit.asid, audit.trigger_va, Kind::Demand, false};
    trigger.pc = audit.pc;
    trigger.instruction = audit.instruction;
    trigger.pim = audit.trigger_pim;
    trigger.known_instruction_vpns = audit.known_instruction_vpns;
    return trigger;
  }
  throw std::logic_error("translation walk has no demand or prefetch provenance");
}

void Model::fpq_insert(unsigned predictor, const Request& trigger, u64 vpn) {
  if (suppress_known_page(trigger, vpn) || !PageTable::canonical(vpn << 12)) return;
  auto& queue = fpq_.at(predictor);
  auto old = std::find_if(queue.begin(), queue.end(), [&](const auto& entry) {
    return entry.asid == trigger.asid && entry.vpn == vpn;
  });
  if (old != queue.end()) queue.erase(old);
  queue.push_back({trigger.asid, vpn});
  if (queue.size() > prefetch_.fpq_entries) queue.pop_front();
}

std::array<std::vector<u64>, 3> Model::atp_predictions(const Request& trigger) {
  std::array<std::vector<u64>, 3> result;
  const auto vpn = trigger.va >> 12;

  // P0: H2P. A and B are the two previous L2-TLB-miss pages, E is current.
  auto& history = h2_history_[trigger.asid];
  if (history.size() >= 2) {
    const auto a = static_cast<std::int64_t>(history[history.size() - 2]);
    const auto b = static_cast<std::int64_t>(history.back());
    const auto e = static_cast<std::int64_t>(vpn);
    append_unique(result[0], e + (e - b));
    append_unique(result[0], e + (b - a));
  }
  history.push_back(vpn);
  if (history.size() > 2) history.pop_front();

  // P1: MASP, a 64-entry, four-way PC table (16 sets, LRU replacement).
  auto& set = masp_[trigger.pc % masp_.size()];
  auto it = std::find_if(set.begin(), set.end(), [&](const auto& entry) { return entry.pc == trigger.pc; });
  if (it == set.end()) {
    if (set.size() == 4) {
      it = std::min_element(set.begin(), set.end(), [](const auto& lhs, const auto& rhs) { return lhs.age < rhs.age; });
      *it = {trigger.pc, vpn, ++masp_age_, 0};
    } else {
      set.push_back({trigger.pc, vpn, ++masp_age_, 0});
    }
  } else {
    const auto current = static_cast<std::int64_t>(vpn);
    const auto previous = static_cast<std::int64_t>(it->previous_vpn);
    append_unique(result[1], current + it->stride);
    append_unique(result[1], current + (current - previous));
    it->stride = current - previous;
    it->previous_vpn = vpn;
    it->age = ++masp_age_;
  }

  // P2: STP.
  for (int delta : {-2, -1, 1, 2}) append_unique(result[2], static_cast<std::int64_t>(vpn) + delta);
  return result;
}

void Model::observe_tlb_miss(const Operation& op) {
  if (!atp_policy(prefetch_.policy) || !op.demand() || prefetch_stopped_) return;
  Request trigger = prefetch_trigger(op);
  if (prefetch_.scope == "pim" && !trigger.pim) return;
  const u64 vpn = op.va >> 12;
  ++prefetch_stats_.atp_tlb_misses;

  std::array<bool, 3> hit{};
  for (unsigned predictor = 0; predictor < 3; ++predictor) {
    auto& queue = fpq_[predictor];
    auto found = std::find_if(queue.begin(), queue.end(), [&](const auto& entry) {
      return entry.asid == op.asid && entry.vpn == vpn;
    });
    hit[predictor] = found != queue.end();
    if (found != queue.end()) {
      ++prefetch_stats_.atp_fpq_hits[predictor];
      queue.erase(found);
    }
  }

  auto& c0 = prefetch_stats_.atp_enable_counter;
  auto& c1 = prefetch_stats_.atp_select1_counter;
  auto& c2 = prefetch_stats_.atp_select2_counter;
  const unsigned pattern = (hit[0] ? 4u : 0u) | (hit[1] ? 2u : 0u) | (hit[2] ? 1u : 0u);
  if (pattern == 0) sat_dec(c0); else sat_inc(c0, 255);
  switch (pattern) {
    case 1: sat_dec(c1); sat_inc(c2, 3); break; // M M H
    case 2: sat_dec(c1); sat_dec(c2); break;    // M H M
    case 3: sat_dec(c1); break;                 // M H H
    case 4: sat_inc(c1, 63); break;             // H M M
    case 5: sat_inc(c2, 3); break;              // H M H
    case 6: sat_dec(c2); break;                 // H H M
    default: break;                              // M M M or H H H
  }

  auto predictions = atp_predictions(trigger);
  for (unsigned predictor = 0; predictor < 3; ++predictor)
    prefetch_stats_.atp_component_candidates[predictor] += predictions[predictor].size();

  if ((c0 & 0x80u) == 0) {
    ++prefetch_stats_.atp_disabled;
  } else {
    const unsigned selected = (c1 & 0x20u) ? 0u : ((c2 & 0x2u) ? 2u : 1u);
    ++prefetch_stats_.atp_enabled;
    ++prefetch_stats_.atp_selected[selected];
    static const std::array<std::string, 3> sources{"atp_h2p", "atp_masp", "atp_stp"};
    for (u64 target : predictions[selected]) candidate(trigger, target << 12, {}, sources[selected]);
  }

  // Each component has a private 16-entry fake PQ. In ATP+SBFP, an issued
  // fake walk also contributes the FDT-selected same-line free translations.
  for (unsigned predictor = 0; predictor < 3; ++predictor) {
    for (u64 target : predictions[predictor]) {
      fpq_insert(predictor, trigger, target);
      if (!sbfp_policy(prefetch_.policy)) continue;
      const u64 group = target & ~u64{7};
      const int current = static_cast<int>(target & 7);
      for (unsigned index = 0; index < prefetch_stats_.sbfp_fdt.size(); ++index) {
        if (prefetch_stats_.sbfp_fdt[index] <= prefetch_.fdt_threshold) continue;
        const int neighbor = current + fdt_distance(index);
        if (neighbor >= 0 && neighbor < 8) fpq_insert(predictor, trigger, group + static_cast<u64>(neighbor));
      }
    }
  }
}

void Model::sbfp_increment(int distance) {
  const int index = fdt_index(distance);
  if (index < 0) return;
  auto& counter = prefetch_stats_.sbfp_fdt[static_cast<unsigned>(index)];
  if (counter < 1023) ++counter;
  if (counter == 1023) {
    for (auto& value : prefetch_stats_.sbfp_fdt) value >>= 1;
    ++prefetch_stats_.sbfp_decays;
  }
}

void Model::sbfp_sampler_probe(const Operation& op) {
  if (!sbfp_policy(prefetch_.policy) || !op.demand()) return;
  if (prefetch_.scope == "pim" && !has_pim_demand(op)) return;
  const u64 vpn = op.va >> 12;
  auto hit = std::find_if(sampler_.begin(), sampler_.end(), [&](const auto& entry) {
    return entry.asid == op.asid && entry.vpn == vpn;
  });
  if (hit == sampler_.end()) return;
  ++prefetch_stats_.sbfp_sampler_hits;
  sbfp_increment(hit->distance);
}

void Model::sbfp_line(const Operation& op, u64 pte, const Descriptor& descriptor) {
  if (!sbfp_policy(prefetch_.policy) || prefetch_stopped_) return;
  const Request trigger = prefetch_trigger(op);
  if (prefetch_.scope == "pim" && !trigger.pim) return;
  const unsigned shift = descriptor.shift;
  const u64 leaf_va = op.va & ~((u64{1} << shift) - 1);
  const u64 group_va = leaf_va & ~((u64{1} << (shift + 3)) - 1);
  const int current = static_cast<int>((pte & 63) / 8);
  ++prefetch_stats_.sbfp_lines;

  for (int slot = 0; slot < 8; ++slot) {
    if (slot == current) continue;
    const int distance = slot - current;
    const u64 address = (pte & ~u64{63}) + static_cast<u64>(slot) * 8;
    const auto neighbor = table_.read(address);
    if (!neighbor.present || !neighbor.leaf || neighbor.shift != shift) continue;
    ++prefetch_stats_.sbfp_free_considered;
    const u64 va = group_va + (static_cast<u64>(slot) << shift);
    const u64 vpn = va >> 12;
    if (suppress_known_page(trigger, vpn)) {
      ++prefetch_stats_.duplicate;
      ++prefetch_stats_.known_demand_duplicate;
      continue;
    }
    const int index = fdt_index(distance);
    if (index >= 0 && prefetch_stats_.sbfp_fdt[static_cast<unsigned>(index)] > prefetch_.fdt_threshold) {
      const bool queued = candidate(trigger, va,
        Entry{op.asid, va, neighbor.address, neighbor.shift, neighbor.readable, neighbor.writable},
        "sbfp", distance);
      prefetch_stats_.sbfp_to_pq += queued;
    } else {
      auto existing = std::find_if(sampler_.begin(), sampler_.end(), [&](const auto& entry) {
        return entry.asid == op.asid && entry.vpn == vpn;
      });
      if (existing != sampler_.end()) sampler_.erase(existing);
      sampler_.push_back({op.asid, vpn, distance});
      if (sampler_.size() > prefetch_.sampler_entries) sampler_.pop_front();
      ++prefetch_stats_.sbfp_to_sampler;
    }
  }
}

void Model::insert_pb(const Entry& entry) {
  auto value = entry;
  if (prefetch_.policy == "perfect_pim_sequence" && prefetch_.exact_timing == "cross")
    value.cross_prefetch_ready = cycle_;
  if (prefetch_.retain_evicted_4k && value.shift == 12) retained_prefetch_.erase({value.asid, value.va});
  auto old = pb_.insert(value);
  if (old && old->prefetch_ticket && old->prefetch_ticket != entry.prefetch_ticket) {
    auto& audit = prefetch_audit_.at(old->prefetch_ticket - 1);
    if (audit.outcome == "resident") {
      audit.outcome = "evicted";
      const bool same_mapping = old->asid == value.asid && old->va == value.va && old->shift == value.shift;
      if (!same_mapping) {
        if (prefetch_.audit_prefetch_lifecycle)
          prefetch_timeline_.at(old->prefetch_ticket - 1).capacity_evicted = cycle_;
        if (prefetch_.retain_evicted_4k && old->shift == 12)
          retained_prefetch_[{old->asid, old->va}] = *old;
      }
    }
  }
  if (entry.prefetch_ticket) {
    auto& audit = prefetch_audit_.at(entry.prefetch_ticket - 1);
    audit.outcome = "resident";
    audit.filled = cycle_;
    audit.ready = cycle_;
    audit.shift = entry.shift;
  }
}

void Model::record_prefetch_consumers(PrefetchAudit& audit, const Operation& op) {
  for (const auto& waiter : op.waiters) {
    const auto& request = waiter.request;
    if (request.kind != Kind::Demand || op.fault || !op.result ||
        (request.write ? !op.result->writable : !op.result->readable)) continue;
    if (!request.pim) audit.first_use_cpu = true;
    else if (audit.trigger_pim && request.instruction == audit.instruction)
      audit.first_use_same_pim_instruction = true;
    else audit.first_use_other_pim_instruction = true;
  }
}

void Model::use_prefetch(u64 ticket, u64 use_cycle, const Operation& op) {
  if (!ticket) return;
  auto& audit = prefetch_audit_.at(ticket - 1);
  // A probe may have captured the translation before a concurrent eviction;
  // its later response remains a valid use of that ticket.
  if (audit.outcome == "resident" || audit.outcome == "evicted") {
    audit.outcome = "timely";
    audit.first_use = use_cycle;
    record_prefetch_consumers(audit, op);
    if (audit.source == "sbfp" && (prefetch_.scope != "pim" ||
        audit.first_use_same_pim_instruction || audit.first_use_other_pim_instruction)) {
      ++prefetch_stats_.sbfp_pq_hits;
      sbfp_increment(audit.free_distance);
    }
  }
}

void Model::adjacent(const Operation& op, u64 pte, const Descriptor& descriptor) {
  // Historical Stage 4 regression policy only. Stage 5.5 never includes this
  // eager oracle-like mechanism in either its baseline or evaluated cases.
  if (prefetch_.policy != "adjacent_pte" || prefetch_stopped_ || !op.demand()) return;
  const unsigned shift = descriptor.shift;
  const u64 leaf_va = op.va & ~((u64{1} << shift) - 1);
  const u64 group_va = leaf_va & ~((u64{1} << (shift + 3)) - 1);
  const auto& trigger = std::find_if(op.waiters.begin(), op.waiters.end(), [](const auto& waiter) {
    return waiter.request.kind == Kind::Demand;
  })->request;
  for (unsigned i = 0; i < 8; ++i) {
    const u64 address = (pte & ~u64{63}) + i * 8;
    if (address == pte) continue;
    const auto neighbor = table_.read(address);
    if (!neighbor.present || !neighbor.leaf || neighbor.shift != shift) continue;
    const u64 va = group_va + (u64{i} << shift);
    candidate(trigger, va,
      Entry{op.asid, va, neighbor.address, neighbor.shift, neighbor.readable, neighbor.writable},
      "adjacent_pte");
  }
}

void Model::service_prefetch(unsigned& fill_used) {
  for (unsigned n = 0; n < prefetch_.issue_ports && !prefetch_queue_.empty(); ++n) {
    const auto& candidate = prefetch_queue_.front();
    if (candidate.ready > cycle_) break;
    if (candidate.exact_request) {
      if (prefetch_inflight_ >= prefetch_.outstanding || outstanding_ + 1 >= config_.ingress) break;
      if (!submit(*candidate.exact_request)) break;
      ++prefetch_inflight_;
      ++prefetch_stats_.walk_requests;
      prefetch_stats_.peak_outstanding = std::max(prefetch_stats_.peak_outstanding, prefetch_inflight_);
    } else if (candidate.entry) {
      auto& audit = prefetch_audit_.at(candidate.ticket - 1);
      if (fill_used == config_.fill_ports) break;
      ++fill_used;
      if (audit.source == "sbfp") ++prefetch_stats_.sbfp_installs;
      else ++prefetch_stats_.adjacent_installs;
      audit.issued = cycle_;
      insert_pb(*candidate.entry);
    } else {
      auto& audit = prefetch_audit_.at(candidate.ticket - 1);
      // Leave at least one ingress waiter for demand; shared MSHRs/walkers
      // still use the existing quota arbiter and incur real cache/DRAM cost.
      if (prefetch_inflight_ >= prefetch_.outstanding || outstanding_ + 1 >= config_.ingress) break;
      Request request{audit.ticket, audit.asid, audit.va, Kind::Prefetch, false};
      request.pc = audit.pc;
      request.instruction = audit.instruction;
      request.pim = audit.trigger_pim;
      request.pim_matrix_base = false;
      request.known_instruction_vpns = audit.known_instruction_vpns;
      request.prefetch_ticket = audit.ticket;
      if (!submit(request)) break;
      audit.issued = cycle_;
      audit.outcome = "inflight";
      ++prefetch_inflight_;
      ++prefetch_stats_.walk_requests;
      prefetch_stats_.peak_outstanding = std::max(prefetch_stats_.peak_outstanding, prefetch_inflight_);
    }
    ++prefetch_stats_.issued;
    prefetch_queue_.pop_front();
  }
}

void Model::stop_prefetch() {
  prefetch_stopped_ = true;
  for (const auto& candidate : prefetch_queue_) {
    if (candidate.exact_request) ++prefetch_stats_.exact_cancelled;
    else prefetch_audit_.at(candidate.ticket - 1).outcome = "cancelled";
  }
  prefetch_queue_.clear();
  for (auto& audit : prefetch_audit_) {
    if (audit.source == "pim_matrix_base_stride" && audit.semantic_outcome == "pending") {
      audit.semantic_outcome = "unresolved";
      ++prefetch_stats_.base_unresolved;
    }
  }
  base_pending_.clear();
}
} // namespace pim::mmu
