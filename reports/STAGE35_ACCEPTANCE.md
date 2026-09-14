# Stage 3.5 acceptance

Stage 3.5 passed on the configured Linux server. PTE physical cache-line
requests and ordinary CPU result load/store requests now enter separate finite
input channels of one real ChampSim L1D→L2→LLC→DRAM hierarchy. They therefore
share cache ports, MSHRs, downstream queues, memory-controller queues and DRAM.

Tested source commits: software stack `4fb26bd`; ChampSim
`08a829b8`. The generated `results.json` records both revisions and the
content hash of every copied native module.

Acceptance evidence:

- 19 native contract tests pass in both Release and ASan/UBSan builds;
- all 16 Stage 3 OoO/PIM contracts remain passing;
- the independent MMU regression passes all 34 tests;
- the Python stack/auditor passes all 26 tests;
- 24 shape/page/blocking traces cover 12,856 architectural instructions,
  344,400 translations and 224 CPU cache-line accesses;
- all VA→PA results, data cache-line expansions, response counts and execution
  gates are independently checked;
- changing the obsolete fixed PTE-memory delay from 1 to 1000 cycles has no
  effect when the shared hierarchy is enabled;
- after clearing TLB/PSC state, an adjacent page still walks, while its PTE
  reads can hit a previously fetched 64B cache line;
- Release and sanitizer replay outputs match, and repeated release replay is
  byte-identical.

Across these correctness traces, the MMU issued 1,424 PTE cache-line requests:
1,146 hit L1D and 278 missed. These aggregate counts demonstrate that PTE line
residency is active; they are not a workload-performance conclusion.

The stage intentionally contains no translation-prefetch policy. PIM
matrix/vector data service remains a fixed compute black box, and the trace is
still a GEMV compute slice rather than a complete LLM execution. Detailed
results and logs are in [the server report](stage35-server/REPORT.md).
