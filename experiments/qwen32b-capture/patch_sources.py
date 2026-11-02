"""Exact, isolated source changes; never edits the frozen Stage513 checkout."""
from pathlib import Path


def replace(path,old,new):
    text=path.read_text();assert text.count(old)==1,(str(path),old[:80],text.count(old))
    path.write_text(text.replace(old,new))


def patch(root):
    source=root/'source';llama=root/'llama-source'
    replace(llama/'src/llama-model.cpp','ml.init_mappings(true,','ml.init_mappings(false,')
    driver=source/'integrations/llama_cpp/stage510_decode.cpp'
    replace(driver,'mp.n_gpu_layers = 0;','mp.n_gpu_layers = 0;\n        mp.load_mode = LLAMA_LOAD_MODE_MMAP;')
    # Final logits are copied only after ROI_END; existing diagnostic copies stay forbidden in traced ROI.
    replace(driver,'routing, logits;','routing, logits, final_logits;')
    replace(driver,'else if (key == "--logits-output")','else if (key == "--final-logits-output") o.final_logits = value;\n        else if (key == "--logits-output")')
    replace(driver,'require_new(o.output); require_new(o.routing); require_new(o.logits);','require_new(o.output); require_new(o.routing); require_new(o.logits); require_new(o.final_logits);\n        if (!o.final_logits.empty() && (o.final_logits == o.output || o.final_logits == o.routing || o.final_logits == o.logits)) throw std::runtime_error("final logits path must be distinct");')
    replace(driver,'pim_trace_roi_end();','''pim_trace_roi_end();
        if (!o.final_logits.empty()) {
            const float* final_values=llama_get_logits_ith(ctx.get(),-1);
            if (!final_values) throw std::runtime_error("missing final logits");
            for(int k=0;k<vocab_size;++k)if(!std::isfinite(final_values[k]))throw std::runtime_error("nonfinite final logits");
            std::ofstream f(o.final_logits,std::ios::binary);
            f.write(reinterpret_cast<const char*>(final_values),size_t(vocab_size)*sizeof(float));
            if(!f)throw std::runtime_error("final logits write failed");
        }''')
    tracer=source/'integrations/champsim/pim_mix_tracer_v10.cpp'
    replace(tracer,'#include <vector>','#include <vector>\n#include <set>\n#include "sample_output.h"')
    replace(tracer,'std::ofstream cpu_output, marker_output;','SampleOutput cpu_output;\nstd::ofstream marker_output;')
    replace(tracer,'void phase_marker(const char* event, UINT64 index)','#include "sample_inventory.inc"\nvoid phase_marker(const char* event, UINT64 index)')
    replace(tracer,'active_invocation = d.invocation_id;','active_invocation = d.invocation_id;\n      sample_gemv_begin(d);')
    replace(tracer,'active_decode = payload_value;','active_decode = payload_value;\n      sample_decode_begin(active_decode);')
    replace(tracer,'const auto& info = *current.info;','const auto& info = *current.info;\n  if (sample_observe_cpu()) {')
    replace(tracer,'if (!cpu_output) fail("CPU trace output failed");','if (!cpu_output) fail("CPU trace output failed");\n  }')
    replace(tracer,'void finish(INT32 code, VOID*)\n{','void finish(INT32 code, VOID*)\n{\n  sample_finish();')
    replace(tracer,'cpu_output.open(KnobOutputFile.Value(), std::ios_base::trunc);','cpu_output.open(KnobOutputFile.Value());\n    cpu_output.validation(KnobValidationFull.Value());')
    native=source/'integrations/champsim/native_pim_pin.inc'
    replace(native,'  cpu_output << "{\\"event\\":\\"PIM_OP\\",','  if (sample_observe_pim(pc,data_regs,addr_regs)) {\n  cpu_output << "{\\"event\\":\\"PIM_OP\\",')
    replace(native,'if (!cpu_output) fail("native PIM trace write failed");','if (!cpu_output) fail("native PIM trace write failed");\n  }')


if __name__=='__main__':
    import sys
    patch(Path(sys.argv[1]).resolve())
