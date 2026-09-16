#include "pim_trace_marker.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static float bf16_to_float(uint16_t value) {
  union { uint32_t u; float f; } bits = {(uint32_t)value << 16};
  return bits.f;
}

static uint16_t float_to_bf16(float value) {
  union { uint32_t u; float f; } bits = {.f = value};
  uint32_t lsb = (bits.u >> 16) & 1u;
  return (uint16_t)((bits.u + UINT32_C(0x7fff) + lsb) >> 16);
}

__attribute__((noinline)) static void reference_vmm(
    const pim_trace_gemv_descriptor *descriptor) {
  const uint16_t *matrix = (const uint16_t *)(uintptr_t)descriptor->matrix_va;
  const uint16_t *vector = (const uint16_t *)(uintptr_t)descriptor->vector_va;
  uint16_t *result = (uint16_t *)(uintptr_t)descriptor->result_va;
  for (uint32_t j = 0; j < descriptor->k; ++j) {
    float acc = descriptor->beta ? bf16_to_float(result[j]) : 0.0f;
    for (uint32_t i = 0; i < descriptor->m; ++i)
      acc += bf16_to_float(vector[i]) *
             bf16_to_float(matrix[(size_t)j * descriptor->ldm_elements + i]);
    result[j] = float_to_bf16(acc);
  }
}

__attribute__((noinline)) static uint64_t cpu_background(uint64_t seed) {
  for (unsigned i = 0; i < 257; ++i)
    seed = seed * UINT64_C(6364136223846793005) + i + 1;
  return seed;
}

int main(void) {
  enum { M = 37, K = 65, LDM = 64, PADDED_K = 96 };
  uint16_t *matrix = aligned_alloc(64, (size_t)LDM * PADDED_K * sizeof(*matrix));
  uint16_t *vector = aligned_alloc(64, 64 * sizeof(*vector));
  uint16_t *result = aligned_alloc(64, PADDED_K * sizeof(*result));
  if (!matrix || !vector || !result) return 2;
  for (size_t i = 0; i < (size_t)LDM * PADDED_K; ++i) matrix[i] = UINT16_C(0x3f80);
  for (size_t i = 0; i < 64; ++i) vector[i] = UINT16_C(0x3f80);
  for (size_t i = 0; i < PADDED_K; ++i) result[i] = 0;

  pim_trace_gemv_descriptor descriptor = {
      .abi_version = PIM_TRACE_ABI_VERSION,
      .struct_bytes = sizeof(pim_trace_gemv_descriptor),
      .invocation_id = 1,
      .matrix_va = (uint64_t)(uintptr_t)matrix,
      .vector_va = (uint64_t)(uintptr_t)vector,
      .result_va = (uint64_t)(uintptr_t)result,
      .m = M,
      .k = K,
      .ldm_elements = LDM,
      .accumulator_pairs = 4,
      .beta = 0,
      .result_storage = PIM_TRACE_RESULT_BF16,
  };

  uint64_t checksum = 7;
  pim_trace_roi_begin();
  checksum = cpu_background(checksum);
  pim_trace_gemv_begin(&descriptor);
  reference_vmm(&descriptor);
  pim_trace_gemv_end(descriptor.invocation_id);
  checksum = cpu_background(checksum);
  pim_trace_roi_end();

  for (unsigned j = 0; j < K; ++j) {
    if (bf16_to_float(result[j]) != 37.0f) return 3;
    checksum ^= result[j];
  }
  printf("stage5-reference-ok checksum=%llu\n", (unsigned long long)checksum);
  free(result);
  free(vector);
  free(matrix);
  return 0;
}
