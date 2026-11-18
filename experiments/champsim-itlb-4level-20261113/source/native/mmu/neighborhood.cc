// MICRO 2018 neighborhood walking, adapted to this project's finite MMU.
// Only pending post-STLB operations are scanned; no future request/PA oracle.
#include "mmu.h"
#include <algorithm>
#include <stdexcept>

namespace pim::mmu {
namespace {
unsigned shift(unsigned level) { return 12 + 9 * (level - 1); }
u64 aligned(u64 address, unsigned bits) { return address & ~((u64{1} << bits) - 1); }
}
bool Model::neighbor_pending(const Operation& op) const {
  return op.stlb_reserved && !op.walker_reserved && !op.fault &&
         (op.state == State::PTWQueueWait || op.state == State::WalkWait);
}
bool Model::neighbor_match(const Operation& op, const NeighborProvider& p) const {
  // Same root context and ancestor prefix prove that the descriptor belongs
  // to this returned line. A queued PL need not equal a running walk's level:
  // already-shared ancestors may be skipped, but progress must never regress.
  return op.asid == p.asid && op.level >= p.level &&
         (op.va >> (shift(p.level) + 3)) == (p.va >> (shift(p.level) + 3));
}
bool Model::neighbor_blocked(const Operation& candidate) {
  // CL is recomputed from bounded active-walker/PWST and response-buffer
  // records. It cannot outlive a provider, including a faulting provider.
  for (auto state : {State::PSCProbe, State::MemoryWait, State::MemoryPending})
    for (u64 id : state_ids_[state_index(state)]) {
      const auto& p = operations_.at(id);
      if (p.walker_reserved && !p.fault && neighbor_match(candidate, {p.asid,p.va,p.level})) {
        ++neighbor_stats_.walker_holds; return true;
      }
    }
  for (const auto& scan : neighbor_scans_) {
    if (std::find(scan.candidates.begin()+scan.next,scan.candidates.end(),candidate.id)==scan.candidates.end()) continue;
    for (const auto& p : scan.providers) if (neighbor_match(candidate,p)) {
      ++neighbor_stats_.walker_holds; return true;
    }
  }
  return false;
}
void Model::capture_neighbor_line(const MemoryRead& read) {
  ++neighbor_stats_.line_events;
  NeighborScan scan{};scan.line=read.line;scan.ready=cycle_+neighborhood_.scan_latency;
  // Capture only after the actual physical-line response. Entries are not
  // consulted at request issue or before a hierarchy completion.
  for (unsigned i=0;i<8;++i) scan.descriptors[i]=table_.read(read.line+8*i);
  for (auto [id,pte] : read.consumers) {
    (void)pte;const auto& p=operations_.at(id);scan.providers.push_back({p.asid,p.va,p.level});
  }
  for (auto state : {State::PTWQueueWait,State::WalkWait})
    for (u64 id : state_ids_[state_index(state)]) if (neighbor_pending(operations_.at(id))) scan.candidates.push_back(id);
  std::sort(scan.candidates.begin(),scan.candidates.end());
  if (scan.candidates.size()>config_.stlb_mshrs) throw std::logic_error("unbounded neighborhood candidate reservoir");
  neighbor_stats_.candidates+=scan.candidates.size();
  neighbor_stats_.candidates_peak=std::max(neighbor_stats_.candidates_peak,u64(scan.candidates.size()));
  if (scan.candidates.empty()) return;
  neighbor_scans_.push_back(std::move(scan));
  neighbor_stats_.scan_jobs_peak=std::max(neighbor_stats_.scan_jobs_peak,u64(neighbor_scans_.size()));
  // The completing read is removed by its caller immediately afterwards.
  if (config_.memory_slots && memory_.size()+neighbor_scans_.size()-1>config_.memory_slots)
    throw std::logic_error("neighborhood response-buffer capacity exceeded");
}
void Model::scan_neighbors() {
  if (neighbor_scans_.empty() || neighbor_scans_.front().ready>cycle_) return;
  ++neighbor_stats_.scan_cycles;
  for (unsigned n=0;n<neighborhood_.scan_width && !neighbor_scans_.empty();++n) {
    auto& scan=neighbor_scans_.front();if(scan.ready>cycle_) break;
    const u64 id=scan.candidates.at(scan.next++);++neighbor_stats_.scanned;
    auto it=operations_.find(id);
    if (it!=operations_.end() && neighbor_pending(it->second)) {
      auto& op=it->second;
      for (const auto& provider : scan.providers) if (neighbor_match(op,provider)) {
        const unsigned level=provider.level;
        const u64 pte=scan.line+8*((op.va>>shift(level))&7);
        // If this cursor is already known, independently verify physical line.
        if (op.neighbor_progress && op.level==level &&
            aligned(op.table+8*((op.va>>shift(level))&511),6)!=scan.line)
          throw std::logic_error("neighborhood context/physical-line disagreement");
        const auto& d=scan.descriptors[(pte-scan.line)/8];
        ++neighbor_stats_.updates;++neighbor_stats_.by_level[level-1];
        neighbor_stats_.levels_advanced+=op.level-level+1;
        op.neighbor_progress=true;op.level=level;op.path="walk";
        if (!d.present) {
          op.fault=true;op.path="page-fault";++neighbor_stats_.faults;set_state(op,State::FillWait);
        } else if(d.leaf) {
          op.result=Entry{op.asid,aligned(op.va,d.shift),d.address,d.shift,d.readable,d.writable};
          ++neighbor_stats_.leaf_completions;set_state(op,State::FillWait);
        } else {
          if(level<=1) throw std::logic_error("nonleaf at final neighborhood level");
          op.table=d.address;op.level=level-1;++neighbor_stats_.nonleaf_updates;
          // PL/PA stay in the original MSHR/pending entry. Do not allocate a
          // walker, insert a PWC entry, issue memory, or return a response here.
        }
        break;
      }
    }
    if(scan.next==scan.candidates.size()) neighbor_scans_.pop_front();
  }
}
} // namespace pim::mmu
