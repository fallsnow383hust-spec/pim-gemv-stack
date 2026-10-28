"""Create an isolated Stage537 source from frozen Stage534, never edit its input."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Unexpected frozen source: ' + old[:90])
    return text.replace(old, new, 1)

def transform_runner(s):
    s = replace_once(s, 'Run simulate_trace(const std::string& path, Config config, mmu::Config mmu_config,',
        '#include "stage537_parametric.inc"\n\nRun simulate_trace(const std::string& path, Config config, mmu::Config mmu_config,')
    s = replace_once(s,
        '{"ordering_footprint", "full operands retained with static functional PA mapping for ordering only; no hidden TLB requests"}',
        '{"ordering_footprint", config.pim_address_mode == "full_pages" ? "all operand bytes derive PA from timed page responses; per-instruction 4KiB mapping reuse" : "full operands retained with static functional PA mapping for ordering only; no hidden TLB requests"}')
    s = replace_once(s,
        '    auto result = (schema == "pim-mixed-trace-v9" || schema == "pim-mixed-trace-v10" || schema == "pim-mixed-trace-v12")',
        '    auto result = schema == "pim-parametric-pilot-v1"\n'
        '      ? simulate_parametric(argv[3], c, pim::mmu::Config::read(argv[2]), core, memory, summary_only, max_cycles)\n'
        '      : (schema == "pim-mixed-trace-v9" || schema == "pim-mixed-trace-v10" || schema == "pim-mixed-trace-v12")')
    return s

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--parent', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    source = args.parent.resolve()
    dest = args.out.resolve()
    if source == dest or source in dest.parents or dest.exists():
        raise ValueError('Destination must be new and outside the frozen source')
    files = [p for p in (source/'native').rglob('*') if p.is_file()]
    if sum(p.stat().st_size for p in files) > 16 * 1024**2:
        raise ValueError('Source copy exceeds 16 MiB limit')
    expected = json.loads((HERE/'base-source.json').read_text())
    for rel, digest in expected.items():
        if hashlib.sha256((source/rel).read_bytes()).hexdigest() != digest:
            raise ValueError('Frozen source hash mismatch: '+rel)
    dest.mkdir(parents=True)
    shutil.copytree(source/'native', dest/'native')
    path = dest/'native/champsim_stage3/pim_pipeline.h'
    s = path.read_text()
    s = replace_once(s, '  std::vector<Access> ordering_addresses;',
        '  std::vector<Access> ordering_addresses;\n'
        '  // Stage537: bounded per-instruction 4KiB mapping reuse, no global oracle.\n'
        '  std::vector<unsigned> footprint_translation;\n'
        '  bool full_page_translation = false;')
    path.write_text(s,encoding='utf-8',newline='\n')
    path = dest/'native/champsim_stage3/pim_pipeline.cc'
    s = path.read_text()
    s = replace_once(s, 'require(pim_address_mode == "expanded" || pim_address_mode == "matrix_base_vector" ||',
        'require(pim_address_mode == "expanded" || pim_address_mode == "full_pages" || pim_address_mode == "matrix_base_vector" ||')
    old = '''      for (unsigned j = 0; j < valid_k; ++j)
        for (unsigned i = 0; i < 32; ++i)
          append(matrix + i * matrix_row_stride + 2 * j, 2, false, static_cast<int>(j));'''
    new = '''      if (mode == "full_pages") {
        // All padded reduction rows, contiguous live output bytes per row.
        // This is a translation-footprint coalescer, not a numerical reordering.
        for (unsigned i = 0; i < 32; ++i)
          append(matrix + i * matrix_row_stride, 2 * valid_k, false, 0);
      } else {
        for (unsigned j = 0; j < valid_k; ++j)
          for (unsigned i = 0; i < 32; ++i)
            append(matrix + i * matrix_row_stride + 2 * j, 2, false, static_cast<int>(j));
      }'''
    s = replace_once(s, old, new)
    s = replace_once(s, '  if (kind == Kind::Pim && mode != "expanded") {', '''  if (kind == Kind::Pim && mode == "full_pages") {
    full_page_translation = true;
    ordering_addresses = std::move(addresses);
    addresses.clear();
    // Finite: at most 66 page fragments for a full tile and vector.
    // ASID/permissions are common within this read-only PIM instruction.
    for (const auto& footprint : ordering_addresses) {
      auto found = std::find_if(addresses.begin(), addresses.end(), [&](const Access& prior) {
        return (prior.va >> 12) == (footprint.va >> 12) && prior.write == footprint.write;
      });
      unsigned index = static_cast<unsigned>(std::distance(addresses.begin(), found));
      if (found == addresses.end()) addresses.push_back(footprint);
      footprint_translation.push_back(index);
    }
  } else if (kind == Kind::Pim && mode != "expanded") {''')
    old = '''    for (auto& footprint : r.ordering_addresses) {
      const auto mapped = ideal_response(r, footprint);
      require(!mapped.fault, "base-address mode requires mapped readable omitted operand pages");
      footprint.pa = mapped.pa; footprint.page_shift = mapped.page_shift;
    }'''
    new = '''    if (r.full_page_translation) {
      require(r.footprint_translation.size() == r.ordering_addresses.size(), "missing footprint translation owner");
      for (unsigned i = 0; i < r.ordering_addresses.size(); ++i) {
        auto& footprint = r.ordering_addresses[i];
        const auto& translated = r.addresses.at(r.footprint_translation[i]);
        require(translated.returned, "footprint used an unfinished translation");
        footprint.returned = true; footprint.fault = translated.fault;
        footprint.page_shift = translated.page_shift;
        footprint.submitted = translated.submitted; footprint.completed = translated.completed;
        footprint.path = translated.path;
        if (!translated.fault)
          footprint.pa = (translated.pa - (translated.va & 4095)) + (footprint.va & 4095);
      }
    } else {
      for (auto& footprint : r.ordering_addresses) {
        const auto mapped = ideal_response(r, footprint);
        require(!mapped.fault, "base-address mode requires mapped readable omitted operand pages");
        footprint.pa = mapped.pa; footprint.page_shift = mapped.page_shift;
      }
    }'''
    s = replace_once(s, old, new)
    path.write_text(s,encoding='utf-8',newline='\n')
    path = dest/'native/champsim_stage3/tests.cc'
    s = path.read_text()
    marker = '  test("stage534_partial_product_before_accumulator_no_early_consumer", [] {'
    s = replace_once(s, marker, '#include "stage537_tests.inc"\n'+marker)
    path.write_text(s,encoding='utf-8',newline='\n')
    shutil.copy2(HERE/'stage537_tests.inc', path.parent/'stage537_tests.inc')
    path = dest/'native/champsim_stage3/runner.cc'
    path.write_text(transform_runner(path.read_text()),encoding='utf-8',newline='\n')
    shutil.copy2(HERE/'stage537_parametric.inc', path.parent/'stage537_parametric.inc')
    manifest = {'schema':'stage537-isolated-source-v1','parent_hashes':expected,
                'generated_hashes':{str(p.relative_to(dest)):hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted((dest/'native').rglob('*')) if p.is_file()}}
    (dest/'source-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({'source_files':len(manifest['generated_hashes']),'output':str(dest)}))

if __name__ == '__main__':
    main()
