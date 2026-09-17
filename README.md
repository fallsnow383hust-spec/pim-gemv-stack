# PIM VMM experiments: staged validation

Implemented: **Stage 1 — ZMM-pair ISA/address traces (v8)**, **Stage 2 — finite-resource MMU**,
**Stage 3 — actual ChampSim O3_CPU compute-slice integration**, and
**Stage 3.5 — PTE/CPU-data shared ChampSim cache and DRAM hierarchy**.
Actual stage-gate outcomes are recorded in the corresponding server reports.
The prior Stage 3.5/4 round-robin timing results are superseded; see
[the multi-address dispatch acceptance report](reports/MULTI_ADDRESS_DISPATCH_ACCEPTANCE.md)
for the corrected instruction-level DTLB contract, tests and scope.

The operator is `x[1,M] @ A[M,K] = y[1,K]`. A is ordinary padded column-major;
no tile packing. Inputs are BF16, partial sums FP32, final stored outputs BF16.
This models a proposed AiM-style PIM extension, not an instruction executable
on an unmodified Xeon. Running these Python tools does not require AVX-512.

## Run and reproduce Stage 3.5

```bash
cd /home/xfy/projects/pim-gemv-stack
source .venv/bin/activate
bash scripts/run_stage35.sh /home/xfy/projects/ChampSim-pim-stage3 \
  /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux
```

Stage 3.5 replaces the fixed PTE-memory delay with actual ChampSim
L1D→L2→LLC→DRAM requests. PTE and CPU result load/store traffic enter through
separate finite channels and then share cache ports, MSHRs, downstream queues
and DRAM. A returned 64B PTE line remains cache-resident, but only the demanded
descriptor can fill a TLB translation. The gate runs two native build modes,
24 trace replays, PA/data-access auditing, determinism checks and all prior
regressions. No translation prefetcher is enabled. See
`reports/stage35-multi-address-server/REPORT.md` and `configs/stage35_shared_hierarchy.json`.

PIM matrix/vector data service remains outside the CPU cache path in this
translation-isolation stage; the input is still a compute slice rather than a
complete LLM instruction stream.

## Run and reproduce Stage 3

```bash
cd /home/xfy/projects/pim-gemv-stack
source .venv/bin/activate
bash scripts/run_stage3.sh /home/xfy/projects/ChampSim-pim-stage3 \
  /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux
```

This uses a separate patched worktree and the actual O3_CPU/rename/ROB path.
One PIM stays one architectural instruction with two ZMM destinations; all
internal translations must finish before execution. L, II, engine count,
translation/ready queues and in-flight capacity are modeled separately.
See [the Stage 3 contract](native/champsim_stage3/README.md) and
`reports/stage3-server/REPORT.md` for assumptions, verification and results.
The 24 traces each run with baseline, late-address, serial-capacity and
ideal-translation controls. **These are compute-slice model cycles/IPC, not
full GEMV/LLM timings or prefetch speedups.** Stage 3.5 adds the shared
cache/DRAM path; full address/branch tracing and translation-prefetch algorithms
remain later work.

## Run and reproduce Stage 2

The Linux server has an isolated ChampSim worktree based on
`37b76347b30ae78d014c25e7f56d2e8077574e7e`; its original GEMM/STAR core is unchanged.
The canonical `native/mmu/` files must match `pim_mmu/` in that worktree.

```bash
cd /home/xfy/projects/pim-gemv-stack
source .venv/bin/activate
bash scripts/run_stage2.sh /home/xfy/projects/ChampSim-pim-mmu-stage2
```

See `reports/stage2-server/REPORT.md` for the actual gate outcome and
[the MMU contract](native/mmu/README.md) for timing, resource and omission details.
The gate runs Release and ASan/UBSan tests, an actual ChampSim clock adapter,
and compares every translation from 24 shape/page/blocking cases against a PA
oracle. Per-request explainability is retained in `artifacts/stage2-server/`:
`*.requests.explain.jsonl` maps tag to PC/instruction/operand/VA; `*.responses.csv`
holds the MMU response. These files are regenerated, not committed to Git.

The replay feeder is only a functional/pressure test. Its drain cycles are
**not GEMV execution cycles or IPC**. No prefetch algorithm is evaluated yet.

## Run and reproduce Stage 1

On the Linux server:

```bash
cd /home/xfy/projects/pim-gemv-stack
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
bash scripts/run_stage1.sh
```

If the environment already exists, activate it and run the last command.
The script runs the unit tests, 48 numerical cases, 12 address/page cases,
and two annotated walkthrough bundles. Failure stops the gate and still writes
a failure report. The generated files are:

- `reports/stage1-server/REPORT.md`: Chinese stage report.
- `reports/stage1-server/results.json`: every case, environment, source hashes.
- `reports/stage1-server/tests.log`: full test evidence.
- `artifacts/stage1-server/`: replay traces and walkthrough bundles.

Equivalent portable command:

```bash
python -m pimstack experiment --stage 1 \
  --output reports/stage1 --artifacts artifacts/stage1
```

Reports describe **where the tests actually ran**. Local Windows results do
not constitute server validation. Source fingerprints make local/server
comparisons possible even while a git worktree contains changes.

## ISA contract

Each fixed PIM tile consumes 32 BF16 vector elements and a 32x32 BF16 matrix.
Column j contributes output lane j. A logical accumulator block is **not a
new architectural register**: it maps to two existing 512-bit ZMM registers.

```text
acc0 -> zmm0:zmm1   (16 FP32 low lanes + 16 FP32 high lanes)
acc1 -> zmm2:zmm3
acc2 -> zmm4:zmm5
acc3 -> zmm6:zmm7
```

Proposed pseudo-instruction:

```asm
pim.vmm.acc zmm0:zmm1, r8, r9, r10, cfg
; r8 = matrix tile VA; r9 = vector VA; r10 = column stride in bytes
; reads old zmm0 and zmm1, writes both; one PIM macroinstruction
```

The v8 records contain two `source_registers`, two `destination_registers`,
and one RAW producer ID **per source register**. `rob_entries=1` states the
future simulator contract; Stage 1 does not simulate a ROB.

For beta=0, initialization expands to two VXORPS zero idioms. For beta=1,
each half loads BF16 bits using masked VPMOVZXWD then shifts them left by
16 using VPSLLD, yielding FP32 bit patterns.

After reduction, output conversion is:

```asm
vcvtne2ps2bf16 zmm30, zmm1, zmm0   ; high source FIRST, low source SECOND
vmovdqu16 [y_block]{k1}, zmm30
```

Intel's second source supplies the low BF16 lanes. zmm30 is a reserved
scratch register; this allocator therefore supports 1..15 accumulator pairs.
The main experiment uses R=4; sensitivity uses R=1/2/4/8.

The numeric reference preserves FP32 between tiles. It uses a tile dot
followed by FP32 accumulator addition. It does not specify the reduction
tree or special-value behavior of physical AiM hardware. The final Intel
BF16 conversion models RNE, NaN preservation and FP32-denormal flushing.

## Lowering and memory layout

```text
for K group of at most R output tiles:
    initialize the R ZMM pairs
    for mb in M tiles:
        for each statically unrolled K slot:
            pair[slot] += x[mb] @ A[mb,kb]
    convert and store each output tile once
```

There are up to R static PIM PCs, one per unrolled slot. PCs repeat across
M tiles and subsequent K groups. They do not identify permanent matrix
columns. Same-pair updates form a true RAW chain. Different output blocks
expose independent instructions; physical PIM compute overlap is unspecified.

```text
LDM = ceil(M/32)*32
Kpad = ceil(K/32)*32
A is allocated as A[LDM,Kpad] in Fortran/column-major order.

matrix_va = matrix_base + ((kb*32)*LDM + mb*32)*2
column_va[j] = matrix_va + j*LDM*2
vector_va = vector_base + mb*64
final_y_va = result_base + kb*64
```

M tails still read a safe **64B padded** vector/column but compute only
`valid_m` lanes. K tails suppress inactive matrix columns entirely; final
stores write only `valid_outputs*2` bytes. Thus the fixed compute granularity
does not imply reading all 32 invalid tail columns.

PIM address expansion in `pimstack/isa.py` uses only decoded bases, stride and
tail configuration. Its hardware view excludes mb/kb, host pointers, page
maps and future trace records. The independent validator compares derived
segments against storage-based ground truth, checks page intersections,
register dependencies, instruction ordering and final output coverage.

Column-major VA alone does not prove PU-local physical placement.
VA→PA and PA→DRAM placement remain separate contracts.

## Generate and inspect a trace

```bash
python -m pimstack generate --m 37 --k 161 --accumulator-pairs 4 \
  --page-policy 4k --check --output artifacts/zmm_tail.jsonl
python -m pimstack validate --trace artifacts/zmm_tail.jsonl
python -m pimstack suite --config configs/xeon6_trace_suite.json
```

`--pacc-registers` remains a deprecated CLI alias for `--accumulator-pairs`.
The Python HardwareContext field `pacc_registers` and legacy runtime PACC
objects are internal/compatibility names for logical compiler blocks.
They do not denote extra architectural registers in v8 output.

Outputs:

- `.jsonl`: ordered compute-slice instructions and annotated footprints.
- `.pim.s`: synthetic pseudo assembly with dynamic address annotations.
- `.pcmap.csv`: x/A/y position, ZMM pair, PC and per-register RAW edges.
- `.accesses.csv`: operand/page intersections.
- `.explain.json`: instruction counts, page fanout, PC/VA delta histograms.
- `.manifest.json`: ISA, layout, VM policy and modeling assumptions.

4KB, 2MB, 1GB and mixed page maps are controlled replay mappings. They do not
allocate OS huge pages or measure the real server TLB.

## What Stage 1 does not claim

This is a **compute slice**, not a full CPU instruction trace. Loop branches,
GPR address updates, mask-register writes, configuration setup and other
LLM kernels are omitted. Their values are explicit external inputs. Do not
report full-program IPC from its instruction count.

The proposed instruction encoding and persistent configuration-state
contract are not frozen. Reusing ZMM removes extra accumulator state, but
does not automatically solve any future new TILECFG context-switch state.
Cross-tile accumulation location and old-accumulator transport must also be
specified before end-to-end PIM timing can be claimed.

`configs/xeon6_mmu_baseline.json` records the explicit paper parameters used by
the implemented MMU model.
`pimstack/simulator.py` is the older single-LRU-TLB/fixed-walk toy model.
Its cycle/prefetch output is not a validated ChampSim result.
PIMWindowPrefetcher looks into future records and is only an oracle unless
later bounded by a modeled decode window.

The historical Word generator `build_isca_software_stack_doc.py` targets
the older contract. Use the generated stage report as the v8 design record.

## Stage gates

| Stage | Implementation and acceptance requirement | State |
|---|---|---|
| 1 | ZMM ISA, independent numerical/address checks, report | Implemented |
| 2 | Pin ChampSim revision; MMU latency, associativity, PTW/PSC/MSHR resource tests | Implemented |
| 3 | PIM macroinstruction, two ZMM dependencies, translation/compute decoupling, fixed PIM timing | Implemented |
| 3.5 | PTE and CPU data share ChampSim L1D/L2/LLC/DRAM; PTE line residency and contention accounting | Implemented |
| 4 | causal translation prefetch, per-ticket explanation, shared-resource costs and counterfactuals | Implemented; see server acceptance report |
| 5 | native marker/Pin CPU+PIM trace and real SmolLM2 translation-bottleneck attribution | Stage 5.1–5.3 implemented for the strict 1C1T baseline |

Each implemented stage must pass its own gate and produce a report before
its performance results can be used. The CLI accepts stages 1, 2, 3, 4, `35`
(Stage 3.5), and `53` (Stage 5.3); unimplemented stages are not silently simulated.

## Stage 5.3: real SmolLM2 translation bottleneck

```bash
bash scripts/run_stage53_translation_bottleneck.sh \
  /home/xfy/projects/ChampSim-pim-stage3 \
  /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux \
  /home/xfy/projects/pim-gemv-stack/artifacts/stage5-llm-smollm2-simple-1c1t/mixed.jsonl
```

The runner streams the 3.99 GB `pim-mixed-trace-v9`, retains no per-instruction
audit in summary mode, and separates CPU and PIM DTLB/STLB outcomes, PTW queue
wait, walker saturation, PTE cache/DRAM latency, and the slowest PIM sub-address.
It also runs matched perfect-L1, wide-DTLB, large-STLB, wide-PTW, and ideal-PTE
counterfactuals. Their cycle reductions overlap and must not be added. See
`reports/STAGE5_3_TRANSLATION_BOTTLENECK.md` and
`reports/stage5-translation-bottleneck/results.json`.
After an interrupted run, set `STAGE53_RESUME=1`; only audit files from a passed
run whose trace hash, ChampSim baseline, synchronized native-module hashes, core,
PIM, MMU, hierarchy, and simulation inputs still match are revalidated and reused.

## Stage 4: translation prefetch on the server

```bash
bash scripts/run_stage4.sh /home/xfy/projects/ChampSim-pim-stage3 \
  /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux
```

Read `reports/stage4-multi-address-server/REPORT.md` and `results.json`; individual instruction,
VA/PA and prediction audits are in `artifacts/stage4-multi-address-server/*.audit.json`.
The runner also accepts a generated profile, MMU config and a v8 trace directly:

```bash
artifacts/stage4-multi-address-server/build-release/pim_ooo PROFILE_JSON MMU_CONFIG TRACE_JSONL OUTPUT_JSON
```

Policies are `none`, `next_page`, `pc_stride`, and `adjacent_pte`. The former
`pim_column` policy was removed because the target addresses are already known
sub-addresses of the current instruction, not predictions. These are mechanism baselines, not full
reproductions of ATP, SBFP, or Pythia. The older Python prefetch simulator is not
used for these results. See [the precise contract](native/mmu/STAGE4.md).

The suite tests four page policies and two register-blocking choices, adds a
working set larger than the STLB, and reports prefetch-distance, PB-capacity,
unified DTLB request/lookup-width, TQ-depth and perfect-L1 counterfactuals. It requires the corrected
Stage 3.5 audit files for 24 exact demand-only regressions; run Stage 3.5 first
when reproducing on a fresh server checkout. Module copies in the ChampSim
checkout must match this repository's `native/mmu` and `native/champsim_stage3`.

References: [Intel BF16 instructions](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-deep-learning-boost-new-instruction-bfloat16.html),
[Intel instruction semantics](https://cdrdv2-public.intel.com/671110/325383-sdm-vol-2abcd.pdf).
