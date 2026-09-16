# llama.cpp Stage 5 integration

This integration was validated against upstream `llama.cpp` commit
`930e2fa5995789efbf249a8bf61325bb626e417b`.

It makes three deliberately narrow changes:

1. mark one selected single-token `llama_decode()` call as the trace ROI;
2. mark dense BF16-by-BF16 CPU GEMV kernels whose destination is FP32;
3. force the official `llama-simple` example to use one prompt thread and one
   generation thread.

The markers do not skip execution.  The CPU reference GEMV still runs and
produces the model output; the Pin tool filters that dynamic region and the
normalizer inserts the architectural PIM lowering at the same program point.

Apply the patch from a clean clone at the pinned commit:

```bash
git checkout 930e2fa5995789efbf249a8bf61325bb626e417b
git apply /path/to/pim-gemv-stack/integrations/llama_cpp/llama-stage5.patch
```

Build with the marker header visible to C and C++:

```bash
cmake -S . -B build-stage5-pim \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_FLAGS="-DPIM_TRACE_STAGE5=1 -I/path/to/pim-gemv-stack/stage5" \
  -DCMAKE_CXX_FLAGS="-DPIM_TRACE_STAGE5=1 -I/path/to/pim-gemv-stack/stage5"
cmake --build build-stage5-pim --target llama-simple -j
```

Set `PIM_TRACE_DECODE_INDEX=0` to select the first single-token decode after
prompt processing.  Use `scripts/run_stage5_llama_trace.sh` to pin the process
to one logical CPU and collect the CPU binary trace plus marker sidecar.

This is a controlled **1 core / 1 application compute thread** baseline.  It
does not claim that production LLM inference is single-threaded, and it does
not model a measured Xeon physical-address mapping.
