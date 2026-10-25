# Stage 2: finite-resource translation-isolation MMU

This directory is the canonical C++17 module. An identical copy lives in the
`pim_mmu/` extension directory of the isolated ChampSim worktree. Stage 2 links
and tests the actual ChampSim `operable.cc` and `chrono.cc`; **it does not yet
connect to O3_CPU, ROB, LSQ, stock PTW/channels, caches, or DRAM**. That is Stage 3.

Pinned existing ChampSim base: `37b76347b30ae78d014c25e7f56d2e8077574e7e`,
repository `fallsnow383hust-spec/ChampSim`. Its old GEMM/STAR extension is not the
v8 PIM ISA and remains untouched. This module is not an assertion that upstream
ChampSim already supports the proposed PIM ISA.

## Build and reproduce

On the Linux server, from the software-stack repository:

```bash
bash scripts/run_stage2.sh /home/xfy/projects/ChampSim-pim-mmu-stage2
```

This checks the pinned core, identical module copies, builds Release and
ASan+UBSan variants, runs native and actual-clock tests, replays generated
column-major traces against an independent PA oracle, runs Python regressions,
and writes `reports/stage2-server/REPORT.md` and `results.json`. Large trace,
request, response and explanation files stay under `artifacts/stage2-server`.

Standalone tests do not need the full ChampSim dependencies:

```bash
cmake -S native/mmu -B artifacts/stage2-manual -DCMAKE_BUILD_TYPE=Release
cmake --build artifacts/stage2-manual -j4
ctest --test-dir artifacts/stage2-manual --output-on-failure
```

The acceptance gate additionally requires the isolated ChampSim worktree.
`Config::read` rejects incomplete/unknown/duplicate config keys. Python exports
the supported fields of `configs/xeon6_mmu_baseline.json` to a strict integer
transport; it does not infer parameters from the host processor.

## What a request means

`Request{tag, asid, va, kind, write}` requests **one address translation**, not
one architectural instruction. The caller must split a byte range crossing an
unknown page at minimum-page (4KB) boundaries. Page size is discovered from the
radix leaf; it is not supplied with a demand or prefetch. Stage 3 will attach
many such requests to one PIM instruction and retain each returned PA.

`submit` returns false without accepting a request when ingress is full. A
caller may retry it. Tags are opaque caller-owned identifiers and should be
unique while outstanding. Accepted requests get exactly one completion each,
including prefetches and faults. Completion queues are ideal and must be
drained by the caller. No future stream, tile coordinates or oracle PA enters
the request API. Static `map` initialization models OS page tables, not an
address predictor; the request pipeline never consults the leaf map directly.

## Explicit timing and capacity contract

| Resource | Default | Additional choice, beyond the original parameter table |
|---|---|---|
| L1 DTLB | 64 entries / 4 ways / 1 cycle / 4 MSHRs | 1 lookup and 1 miss allocation per cycle |
| PB | 64 entries / fully associative / 2 cycles | sequential after L1, 1 lookup/cycle |
| STLB | 1536 entries / 6 ways / 8 cycles / 4 MSHRs | sequential after PB, 1 lookup and 1 miss allocation/cycle |
| PTW pending queue | 4 entries | holds STLB misses accepted for a walk but not yet assigned an active walker |
| Active walkers | 4 slots, 1 start/cycle | distinct from the pending queue; a slot includes PSC probe, PTE waits and result-fill wait |
| PSC | PML4 2 FA / PDP 4 FA / PD 32, 4-way | 3 parallel probes, common 2-cycle latency, deepest hit selected |
| PTE backend | 64B reads, 50 cycles | 4 in-flight lines, 1 logical PTE request/cycle, no resident line cache |
| Front-end queue | 32 accepted but unfinished requests | includes merged waiters, excludes completed responses |
| Merge list | at most 32 requests per MSHR | key = ASID + 4KB VPN |
| Walk-result fill | 1 operation/cycle | response fanout to its waiters is ideal |

All caches use true LRU. PB demand hits are promoted to DTLB and STLB, and
removed from PB; PB prefetch hits leave the entry there. Prefetch-only walk
results enter PB, not DTLB/STLB. A demand merged into an outstanding prefetch
upgrades its eventual fill to DTLB/STLB. A prefetch that hits a demand TLB does
not generate another fill.

L1 MSHR is held from miss allocation until completion; STLB MSHR from STLB
miss allocation until completion. Same-4KB requests merge after their L1 miss,
even when no additional MSHR is available, subject to the waiter bound. Their
permissions and byte offsets are evaluated separately on completion. Different
4KB offsets of an as-yet-unknown huge page can initiate duplicate walks. This
deliberately avoids an early huge-page oracle. A queued miss may observe an
intervening fill through its next actual cache probe; there is no zero-cycle
retry cache lookup, and a captured probe miss is not retroactively turned into
a hit. Duplicate walks from such races are legal in this baseline.

After STLB-miss allocation, an operation first waits for capacity in the
finite PTW pending queue. Queue occupancy ends when `walk_ports` assigns the
operation to an active walker. One admission per cycle is permitted, including
same-cycle reuse of an entry freed by a walk launch. The model reports
pre-enqueue admission wait, queue-full cycles, and enqueue-to-launch latency
separately from active-walker occupancy and launch-to-fill service latency.
The queue is a logical timing resource, not an
ISA-visible structure and not a claim about a particular commercial core.

Each issuing resource has its own demand/prefetch arbiter: oldest operation
within each class, demand first, but after 8 consecutive selections while
**both classes are eligible**, select a prefetch. This bounds eligible-priority
starvation, not end-to-end latency when all slots are occupied. Resource
competition and backpressure remain real. Merged operations inherit the older
operation ID and become demand-class when any demand joins.

At cycle C, due cache and memory events complete before new stage requests
issue. All stage latencies are positive. A fresh request accepted before tick
C can issue its L1 lookup at C and hit at C+1. A sole cold 4KB translation
completes at C+213; `cycle()` after that tick is C+214. Latency is
`Response.completed - Response.submitted`, not the number of tick invocations.
The ChampSim adapter advances once per real `operable` edge, with MMU tick zero
on its first edge; its tests verify batched `operate_on` calls as well.

Walk fills are bandwidth-limited; hit promotions have no extra fill-port or
latency charge. Replies to all merged waiters are ideal. These are explicit
translation-isolation assumptions, not modeled physical register-file bandwidth.

## Page-table and memory semantics

The table is a real descriptor tree with 512 entries per 4KB table, 8B PTEs,
and four VA indices [47:39], [38:30], [29:21], [20:12]. Canonical 48-bit VAs
and three leaf sizes (4KB, 2MB, 1GB) are supported. A root pointer is associated
with each ASID. PTE memory responses reveal a non-leaf pointer or a leaf; cold
walks read 4, 3 or 2 descriptors, respectively. Missing roots fault after PSC;
missing entries fault only when that descriptor is returned. Noncanonical
addresses fault after the L1 tag stage without walking.

PSC caches **non-leaf pointers**, tagged by ASID and VA prefix: PML4 >>39,
PDP >>30 and PD >>21. A 2MB leaf is never inserted as a PD pointer; a 1GB leaf
is never inserted as a PDP pointer. A deepest PSC hit still reads the leaf PTE.
This is why the warm-PSC latency is 63 cycles, not 13 cycles.

Stage 5.8 adds observation-only PSC counters to the actual probes. Each walker
launch counts as one query and probes all three caches exactly once, preserving
the original LRU updates and latency. Per-level hits are overlapping; deepest
hits and all-level misses form a disjoint partition. The unchanged legacy
`psc_hits` is the number of queries with any level hit.

The main CPU/PIM/prefetch split uses the original request of the walk leader
(first waiter), even if a later demand upgrades a prefetch or another source
merges into the walk. It is additive and counts actual queries, not waiters.
A separate completion-time CPU/PIM consumer split counts each distinct walk
once for each demand source present, including late merges and faulting requests.
These consumer cohorts overlap; `shared_cpu_pim_walks` reports their intersection.
TLB/PB hits and requests merged into an existing walk do not issue extra PSC
queries. Rates with a zero query denominator serialize as null.

PTE physical addresses are synthesized by allocating table pages from
`0x000f000000000000`, a reserved region within the modeled 52-bit PA space.
Data mappings into that reserved region are rejected. This prevents aliasing
the software stack's controlled data PA range at `0x0000800000000000`.
This allocation is deterministic and not a claim about the host OS layout.

Concurrent PTE reads to the same 64B line may share one outstanding transfer.
Each logical read consumes the issue port and observes its own descriptor when
the transfer returns. Sequential reads to a previously returned line perform
a new transfer: there is **no resident PTE-line cache or CPU data cache** in
this backend. Eight PTEs fit in a line, but no adjacent translation is inserted
automatically. Thus this is not SBFP/free-PTE prefetching already enabled.

Mixed page sizes share each TLB's total entry budget. For each possible page
size, its candidate set is `(VA >> page_shift) % number_of_sets`; the candidates
are checked in parallel at the configured fixed latency. ASID is tagged, not
part of the set index. This is a chosen modeled organization, not a reverse
engineering claim about Intel. PSC caches use the same set/LRU utility with
their single prefix size.

Mappings and permissions are immutable after the first accepted request.
Leaf read/write permission is checked even on a TLB hit and per merged waiter.
This is not complete x86 protection: privilege, NX, A/D bits, global/PCID and
intermediate-level permission checks are not implemented. No swapping,
shootdowns, migrations, page faults serviced by an OS, or ITLB workload yet.
Prefetch faults are returned as status for testing; no architectural exception
is raised by this standalone module. Stage 3 must suppress speculative
prefetch exceptions and prevent faulting PIM execution.

## Metrics and their limits

`Stats` counts accepted/rejected/completed/faulting requests; tag hits by
operation, walks, deepest PSC hits, PTE references versus 64B transactions,
request/line merges, late demand upgrades, peak resource occupancy, occupancy
sums and full-with-waiter cycles. Occupancy is sampled after dispatch each tick.
Full-with-waiter is a resource-pressure counter, not a unique CPU-stall
attribution. Hit counters count probe operations; merged requests do not each
perform another lower-level probe. No MPKI is claimed without an architectural
instruction denominator.

`mmu_replay` feeds one request per cycle when accepted, regardless of original
PIM boundaries or ZMM dependencies. Its drain cycles describe this artificial
feeder, **not GEMV performance**. The stage gate compares every response against
an independent range-map PA oracle and preserves a tag-to-PC/operand/VA
sidecar. It must not be used to claim OoO speedup, prefetch accuracy/coverage,
PIM locality, CPU-cache MPKI, or DRAM parallelism.
