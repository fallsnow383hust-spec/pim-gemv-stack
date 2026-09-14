# Stage 4 translation prefetch contract

The canonical implementation is `translation_prefetch.cc`, connected to the same
MMU used by the actual ChampSim O3 core and its shared cache/DRAM hierarchy.
Python `pimstack.prefetch` is an older, separate model and is not used here.

## Policy inputs and trigger

| Policy | Input available at trigger | Candidate |
|---|---|---|
| none | none | none |
| next_page | an accepted demand VA and ASID | 4KB VPN + distance; main distance 1 |
| pc_stride | accepted demand PC/ASID/VPN history | after two matching nonzero VPN deltas, VPN + delta × distance |
| pim_column | accepted demand plus the current address-ready PIM descriptor | the same 64B segment offset in column `j + distance`, only within this instruction's valid columns |
| adjacent_pte | a returned physical PTE cache line from a demand-led leaf lookup | other present leaf descriptors in that same 64B line, at the discovered page size |

The stride table is keyed by PC and ASID, not by an oracle operand/loop label.
Repeated equal VPNs do not train a zero stride. Table replacement is FIFO.
`pim_column` is intra-instruction translation lookahead, not a predictor of future
PIM instructions. It cannot read mb/kb, future records, page mappings, PA, or
ground-truth footprint annotations. Matrix/vector identity comes from address
expansion, not from assuming their VA ranges cannot overlap.

Ordinary predictive candidates use a 4KB VPN key without knowing leaf size.
They traverse real L1/PB/STLB/PTW resources. A huge-page result is learned only
when a translation completes. Adjacent extraction checks the actual leaf bit;
neighboring nonleaf PD/PDP descriptors are not huge-page translations.

## Capacity and arbitration

Main parameters: PB 64 entries, fully associative, 2 cycles; candidate queue 32;
maximum four outstanding ordinary prefetch requests; one candidate issued/cycle;
64-entry FIFO recently-generated VPN filter. PC-stride additionally uses a
64-entry FIFO PC table. These comparisons equalize the translation resources,
not total predictor logic area.

Ordinary prefetch requests leave at least one ingress slot available to demand.
All policies share the existing finite L1/STLB MSHRs, walkers, memory slots and
demand-quota arbiters. MSHRs/walkers are not separately reserved for prefetch.
The PIM demand-submission width and the MMU L1 tag-probe width are separate knobs.

Adjacent extraction does not generate an additional PTE memory read. A candidate
waits at least two cycles after line return, then competes for the existing
translation fill bandwidth. Walk completions have priority over these installs.
The PB remains finite. There is no automatic adjacent TLB fill with policy none.
This is an eager adjacent-leaf baseline, not a reproduction of SBFP's usefulness
sampler or ATP's adaptive policy selection. Pythia is not implemented in Stage 4.

## Accounting

Every admitted candidate has one output-only audit ticket. Audit logs do not
participate in prediction or admission. Each issued ticket ends in exactly one
of timely, late, redundant, fault, evicted, or resident. Unissued candidates are
cancelled at the end of the architectural region of interest.

- timely: a valid demand receives the prefetched PB translation; count a ticket
  once even when multiple demands were probing that PB entry concurrently.
- late: a demand joined an outstanding walk originally led by this prefetch.
  It is not counted as a timely PB hit and may save only part of the latency.
- redundant: this prefetch hit existing translation state or followed a demand
  or another prefetch already handling the translation.
- evicted/resident: unused entries removed from PB or still present at ROI end.
- fault: speculative translation/permission failure; no architectural fault is
  raised unless a demand itself faults.

An eviction after a PB tag probe does not invalidate the captured response.
Such a later demand response changes that ticket from evicted to timely.
Permissions are checked before a use is credited. PB metadata carries an audit
ticket, which does not affect tags, replacement, or translation results.

The audit serializes all stamps into the core cycle domain. MMU tick C runs in
core begin_cycle(C+1); demand observation runs in finish_cycle after that MMU
counter advanced. This distinction must be respected when checking timeliness.

Application cycles stop at last architectural retirement. Pending unissued
candidates are then cancelled, and already issued requests drain without adding
to application cycles. `prefetch_drain_cycles` records this tail separately.
Final MMU/cache traffic includes that tail for request/response conservation.

Report timely/issued, (timely+late)/issued, and timely/(timely+late), leaving a
zero denominator as null. Report demand-walk reduction against demand-only,
including negative values. That reduction is not causal per-request coverage:
prefetch changes scheduling, hit locations, and request merging. Walk and PTE
ownership counters classify operations at initiation/issue, so an initially
prefetch-led walk can later issue demand-owned PTE references after a merge.

## Bottleneck controls

TQ remains occupied by translated instructions awaiting RAW, CPU data, or store
ordering. `tq_entry_cycles` and `tq_blocked_entry_cycles` attribute occupied slots
to mutually exclusive reasons at cycle end; they are not wall-clock stall sums.
`tq_full_cycles` retains its original dispatch-backpressure definition.

`perfect_l1` retains address readiness, dependency scheduling, and configured
VA-submission width, with one-cycle translation responses and no walks. It uses
the mapping oracle only as a labelled counterfactual. Main demand and prefetch
experiments do not use it. Paired submission/L1-port sweeps, submission-only
widening, TQ depth, PB capacity and prefetch distance are reported separately.

These are controlled GEMV compute slices with ideal instruction-cache service.
PIM data service is still a fixed compute black box. No complete LLM interference
or native machine execution of the proposed PIM ISA is claimed by this stage.
