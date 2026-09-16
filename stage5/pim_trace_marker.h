#ifndef PIM_TRACE_MARKER_H
#define PIM_TRACE_MARKER_H

#include <stddef.h>
#include <stdint.h>

#if !defined(__x86_64__)
#error "Stage 5 marker ABI currently supports x86-64 only"
#endif

#define PIM_TRACE_ABI_VERSION 2u
#define PIM_TRACE_MAGIC_BASE UINT64_C(0x50494d5400000000)
#define PIM_TRACE_ROI_BEGIN (PIM_TRACE_MAGIC_BASE | UINT64_C(0x01))
#define PIM_TRACE_ROI_END (PIM_TRACE_MAGIC_BASE | UINT64_C(0x02))
#define PIM_TRACE_GEMV_BEGIN (PIM_TRACE_MAGIC_BASE | UINT64_C(0x10))
#define PIM_TRACE_GEMV_END (PIM_TRACE_MAGIC_BASE | UINT64_C(0x11))
#define PIM_TRACE_RESULT_BF16 0u
#define PIM_TRACE_RESULT_FP32 1u

typedef struct pim_trace_gemv_descriptor {
  uint32_t abi_version;
  uint32_t struct_bytes;
  uint64_t invocation_id;
  uint64_t matrix_va;
  uint64_t vector_va;
  uint64_t result_va;
  uint32_t m;
  uint32_t k;
  uint32_t ldm_elements;
  uint32_t accumulator_pairs;
  uint32_t beta;
  uint32_t result_storage;
} pim_trace_gemv_descriptor;

static inline __attribute__((always_inline)) void
pim_trace_magic(uint64_t command, const void *payload) {
  register uintptr_t marker_payload __asm__("r14") = (uintptr_t)payload;
  register uint64_t marker_command __asm__("r15") = command;
  __asm__ volatile(".byte 0x66, 0x87, 0xdb"
                   : "+r"(marker_payload), "+r"(marker_command)
                   :
                   : "memory");
}

static inline void pim_trace_roi_begin(void) {
  pim_trace_magic(PIM_TRACE_ROI_BEGIN, NULL);
}

static inline void pim_trace_roi_end(void) {
  pim_trace_magic(PIM_TRACE_ROI_END, NULL);
}

static inline void pim_trace_gemv_begin(const pim_trace_gemv_descriptor *descriptor) {
  /* These are the architectural address operands of the proposed PIM ISA.
     Keeping them live at the marker makes the surrounding compiler-generated
     address preparation visible in the CPU trace. */
  register uintptr_t matrix __asm__("r8") = (uintptr_t)descriptor->matrix_va;
  register uintptr_t vector __asm__("r9") = (uintptr_t)descriptor->vector_va;
  register uintptr_t stride __asm__("r10") = (uintptr_t)descriptor->ldm_elements * 2u;
  register uintptr_t result __asm__("r11") = (uintptr_t)descriptor->result_va;
  register uintptr_t marker_payload __asm__("r14") = (uintptr_t)descriptor;
  register uint64_t marker_command __asm__("r15") = PIM_TRACE_GEMV_BEGIN;
  __asm__ volatile(".byte 0x66, 0x87, 0xdb"
                   : "+r"(matrix), "+r"(vector), "+r"(stride), "+r"(result),
                     "+r"(marker_payload), "+r"(marker_command)
                   :
                   : "memory");
}

static inline void pim_trace_gemv_end(uint64_t invocation_id) {
  pim_trace_magic(PIM_TRACE_GEMV_END, (const void *)(uintptr_t)invocation_id);
}

#endif
