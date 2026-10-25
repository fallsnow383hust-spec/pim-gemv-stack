# Stage 3: PIM in the actual ChampSim O3_CPU

This is a **compute-slice translation-isolation target using the actual
ChampSim O3_CPU**, not an independently reimplemented OoO core and not just the
Stage 2 clock adapter. `core.patch` is based on Stage 2 commit
`c1295e2c87e58397f5ac341fe90f289b279021b0`. The acceptance gate compares the actual
`inc/` and `src/` diff against that patch, hashes the changed core files, checks
canonical module copies, and builds the real core and RegisterAllocator sources.

The executable has dedicated v8 and streaming v9 readers in an isolation
harness, **not the stock ChampSim main/legacy binary trace reader**. V8 supports
controlled compute slices. V9 consumes the Stage 5 marker-normalized dynamic
CPU/PIM stream, preserves the captured branch direction/target and all nonzero
memory operands, but is not a wrong-path trace. No claim of physical AiM
implementation is made.

In v9 summary mode the runner keeps only the bounded core/MMU/cache state and
aggregate distributions; it never materializes the multi-GB JSONL as a C++
instruction vector. The ordinary `input_instr` format has no memory-operand
sizes or address-source-register identity, so each captured nonzero CPU address
is modeled as a one-byte access. The harness has ideal one-cycle instruction
fetch, no ITLB, and no branch-predictor/BTB modules; branch timing therefore
uses the core's empty-module default. Every matched Stage 5.3 counterfactual
uses this same front-end configuration.

## Optional Stage 3.5 shared memory mode

When the pipeline profile contains `memory_hierarchy.enabled=true`, the same
runner attaches the finite MMU to `SharedHierarchy`. Every dependent PTW step
issues its 64B physical PTE cache line through actual ChampSim CACHE objects
for L1D, L2 and LLC and then the ChampSim MEMORY_CONTROLLER. Ordinary CPU
result loads/stores enter through a second finite L1D input channel, so the two
traffic classes share tag/fill bandwidth, MSHRs, downstream queues and DRAM.

The MMU continues to interpret only the requested descriptor. Cache fill of a
64B PTE line does not create eight TLB entries; it only permits later walks to
hit the resident line. The fixed `memory_latency` field remains active in the
Stage 2/3 isolation mode and is deliberately ignored when this asynchronous
hierarchy is attached. Tests vary that field by 1000x and require identical
Stage 3.5 timing.

The shared hierarchy records translation/data hits and misses per level, PTE
and CPU-data request latency, same-line merges, DRAM row hits/misses and bus
congestion. No cache or translation prefetcher is active. PIM matrix/vector
data service remains the configured PIM compute black box rather than being
incorrectly injected as CPU cache loads.

## Architecture-to-microarchitecture contract

One v8 PIM record creates one `ooo_model_instr`, one ROB entry and one retirement.
Its data sources and destinations are two existing architectural ZMM registers.
The core's actual RegisterAllocator allocates two fresh physical destinations,
binds each source to its current producer, wakes both halves within the same
completion action, and commits both mappings when the one instruction retires.
WAR/WAW can be renamed away; true RAW cannot. No PACC architectural registers
are added. Numeric BF16/FP32 semantics remain verified by the Stage 1 functional
reference; this trace-driven timing target tracks readiness, not numeric values.

A PIM carries matrix VA, vector VA, stride/LDM and valid-M/K configuration. The
C++ engine itself derives up to **32 matrix-column ranges plus one vector
range**. Thus a full tile has 33 byte-range translation requests before any
page-boundary splitting, not 32 architectural loads. Each column and vector
range is 64B, with only valid K columns read; masked M tails read padded 64B.
Ranges are split conservatively at 4KB boundaries without knowing page size.
Large-page leaves are discovered by the Stage 2 walker. Returned PAs and sizes
are retained on the owning instruction even after a TLB eviction.

Stage 5.9 adds an explicitly assumed row-major gather capability. For
`matrix_layout=row-major`, `matrix_row_stride_bytes` replaces the column stride.
PU j still owns output column j and reads reduction lanes i=0..31 in order:
`matrix_va + i * matrix_row_stride_bytes + 2*j`. Each noncontiguous BF16 element
is a 2B range. Column/PU is the outer expansion loop and vector is still last.
Padded M lanes are read but compute-masked; invalid K columns are not read.
A full tile has 1024 matrix fragments plus one 64B vector (1025 requests before
page splitting), with the SAME 2112 operand bytes and two-ZMM accumulate
semantics as column-major. No row coalescer or page deduplication is added.
The existing MMU merge/TLB path is unchanged. PIM latency remains 32 cycles by
experimental control; gather routing, HBM bank constraints, and data-transfer
latency are NOT validated by this layout-only translation experiment.

The record transport is not squeezed into the stock trace's fixed source-slot
array. O3_CPU already has dynamic source/destination vectors; the dedicated
reader populates them from v8. Internal architectural-ID tags 64..95 identify
ZMM0..31; 128..131 identify supplied GPR address inputs, not new ISA registers.

## Timing path

```text
actual fetch/decode -> dispatch (one ROB entry + one bounded memory queue slot)
                   -> actual register rename (GPR sources and ZMM versions)
                   -> address GPRs ready -> shared DTLB request interface -> stage2 MMU
                                                    |
                                      retain each returned PA on instruction
                                                    |
          ZMM data ready + all translations done + conservative store ordering
                                                    |
                         bounded ready queue -> available engine/II/capacity
                                                    |
                  fixed PIM compute latency -> atomic dual-ZMM completion
                                                    |
                                actual in-order ROB architectural retirement
```

Translation can begin while ZMM accumulators are not ready, but never before
address GPR producers complete. Synthetic tests include delayed GPR producers.
Generated v8 slices currently supply per-record addresses as ready live-ins;
loop/address arithmetic and mask setup are still omitted and must be restored
by a later complete CPU+PIM tracer. This distinction is explicit, not inferred
from mb/kb or future trace annotations.

The memory queue is a **new bounded isolation data path**. It has one slot per
CPU-memory or PIM macroinstruction; 33 internal translations do not consume 33
stock LQ entries. CPU loads/stores in the v8 slice share the same Stage 2 MMU.
They do not also enter stock LQ/SQ/cache paths, which would double-count accesses.
Their post-translation data latency is fixed. Integrating real data-cache/DRAM
paths and richer memory ordering is separate work, not silently treated as done.

## Separate finite resources

Defaults in `configs/stage3_translation_isolation.json`:

| Resource | Default | Release condition |
|---|---:|---|
| Translation queue | 32 instructions | translated + sources ready + ordered + ready-queue slot |
| Shared DTLB request/lookup width | 4 addresses/cycle | one multi-address instruction keeps ownership until its sub-address group is injected |
| Ready queue | 32 instructions | instruction issues |
| PIM in-flight capacity | 64 instructions | actual core completes the instruction |
| PIM engines | 1 | each has an independent initiation calendar |
| PIM latency L | 32 cycles | lower bound from issue to completion |
| Initiation interval II | 1 cycle per engine | minimum gap between that engine's issues |

The research profile sets the MMU transport-retention bound to 1088 requests:
32 translation-queue instructions × (33 aligned PIM demand segments plus one
reserved prefetch request). This is not claimed as a Xeon queue. It prevents an
otherwise undocumented 32-request cap from blocking the 33rd address of every
full PIM instruction, leaving the explicitly configured DTLB lookup width,
MSHRs, pending PTW queue and walkers as the translation bottlenecks. Directed
tests still lower this bound to exercise retry and group-ownership behavior.

L, II, engine count and in-flight capacity are independent. Setting capacity=1
makes execution non-overlapping even when II=1. Setting II=L gives a different
restriction. Existing core execution/completion bandwidth still applies in
macroinstructions per cycle; the assumed 128B result return has no additional
byte-bandwidth penalty. A shared completion slot updates both ZMM halves.

RAW-blocked or store-order-blocked instructions do not occupy the ready queue.
They retain their translation-queue slot and saved PAs. Otherwise a younger
dependent instruction could fill the last ready slot and deadlock the older
producer. Tests exercise this with a one-entry ready queue.

Core defaults are ROB=192, generic physical-register slots=512, front-end/
execution/retirement width=4, scheduler search=64. A ZMM occupies one generic
register slot, not 64 byte-addressed physical RF entries. This is a modeled
resource pool, not a measured Xeon vector RF. Decode/dispatch/schedule and CPU
ALU latencies are one cycle. Instruction cache responses are ideal one-cycle
responses through actual fetch queues; no ITLB or branch workload is simulated.
The core keeps its DIB machinery (one set, one way, one-instruction window).

At core-cycle start, the MMU advances and returns prior requests. Register
completion and execution use the core's existing stage order. After scheduling,
the backend observes address/data source readiness; at cycle end it submits
addresses. Submission and L1 DTLB lookup use one width parameter (`l1_ports`).
The oldest eligible multi-address instruction retains this interface until every
derived address has been submitted, including across ingress backpressure; there
is no A/B/A per-address round-robin. Once a group ends, remaining same-cycle slots
may begin the next group. Already-submitted requests from different instructions
may be outstanding together. Requests begin lookup next cycle, giving an explicit
one-cycle core-to-MMU handoff. Newly translated ready commands issue no earlier
than the next core execution stage. The ideal-translation ablation retains this
same request width and ready-queue handoff but returns the correct translation
immediately.

Memory ordering is intentionally conservative: PIM/loads wait for older stores
to retire, and stores wait for older memory instructions to complete. No
speculative store disambiguation, coherence, CPU-data forwarding or physical
PIM placement is claimed. Static mappings cannot change after simulation starts.

## Fault and speculation boundary

A faulting PIM never issues, completes its ZMM writes or retires. Older
instructions can retire; the harness stops when the fault reaches ROB head.
Younger independent instructions may already have completed speculatively but
cannot retire past it. This tests a precise stop, **not an OS handler/restart,
wrong-path rollback or page-table shootdown**. Outstanding work at fault stop is
intentionally not reported as a normally drained run. Nonfaulting runs must
drain all queues and conserve translations exactly.

## Why the existing scheduler also changed

The pinned core computed `isAllocated(srcreg)` before checking `scheduled`.
After scheduling, `srcreg` is a physical ID; `isAllocated` expects an 8-bit
architectural RAT index. With >256 physical slots this can index the RAT out of
bounds, and even smaller physical IDs query the wrong namespace. The patch
performs that check only for unscheduled architectural operands and preserves
in-order rename when an older unscheduled instruction is not ready. A 3,000-
instruction test exercises physical IDs above 255 and repeated recycling under
ASan/UBSan. Because the isolation harness has no L1I object, the core patch also
guards the code-prefetcher branch callback before dereferencing `l1i`; a taken
v9 branch test covers this path under ASan/UBSan. The old experimental workspace
and Stage 2 branch are unchanged.

## Validation and attribution

The native tests exercise one-ROB/dual-ZMM atomicity, separate half producers,
GPR gates, same-pair RAW, independent-pair overlap, renamed WAR/WAW, in-order
retirement, II/engine/capacity, queue backpressure, PA retention after eviction,
fault stops, tail/cross-page expansion, CPU/PIM shared translation, store
ordering and register recycling. Directed tests additionally prove contiguous
per-instruction address submission, ownership across DTLB ingress backpressure,
the shared request/lookup width, and the 9-cycle issue span of 33 addresses at
width 4. The Python auditor independently checks each
v8 instruction's expected RAW producer and every VA-to-PA result, and rejects
corrupt timing/PA/producer/retirement records. Altering explanatory footprints,
mb/kb/group/assembly/derived dependencies must not change the native output.

Four replay modes change exactly one configuration field:

- baseline: finite MMU, early address preparation, 64 PIMs potentially in flight;
- late_address: wait for all source registers before sending any translation;
- serial_engine: PIM in-flight capacity=1;
- ideal_translation: zero-latency radix oracle, clearly labeled, no prefetcher.

All modes must have identical architectural address and source-producer
signatures. No general strict-upper-bound theorem is claimed for the oracle.

An audit has `id = original event_seq + 1`, PC, physical sources/destinations,
actual producer IDs, address/data readiness, each VA/PA and translation time,
issue/complete/retire stamps, engine ID and fault status. Cycle partition samples
the ROB head before `operate`, then assigns the cycle to retirement progress
if anything retired, otherwise to that head's reason (or front-end/empty).
Buckets are mutually exclusive; translation takes priority over data RAW when
both block the head. Per-instruction translation-only/RAW-only/joint waiting
is a separate observation and must not be summed into global CPU stall cycles.

`cycles` and IPC refer to a cold finite **compute slice**, including modeled
front-end startup and final retirement. They are not complete GEMV/LLM latency
and do not include omitted CPU work, other kernels or realistic cache/DRAM costs.

## Reproduce

On the configured server:

```bash
cd /home/xfy/projects/pim-gemv-stack
source .venv/bin/activate
bash scripts/run_stage3.sh /home/xfy/projects/ChampSim-pim-stage3 \
  /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux
```

This uses existing vcpkg libraries read-only, without reinstalling them. It
builds Release and ASan/UBSan, tests the actual core, runs 24 traces × 4 modes,
validates instruction/translation semantics, checks annotation independence,
and regresses the prior-stage MMU and Python stack. Results go to
`reports/stage3-server/`; large per-instruction audits stay under
`artifacts/stage3-server/` and are regenerated, not committed.

For a fresh isolated ChampSim checkout at the pinned Stage 2 revision, inspect
`core.patch`, run `git apply --check core.patch` and apply it, then place this
directory at `pim_stage3/`. Existing configured worktrees already include the
patch; **do not apply it twice**. The acceptance gate refuses a mismatched core
or mismatched module copies.
