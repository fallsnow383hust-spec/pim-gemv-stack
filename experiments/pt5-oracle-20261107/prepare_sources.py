"""Create an isolated, reproducible 4/5-level source overlay; never edit its inputs."""
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FROZEN = REPO / 'reports/stage537-scale-pilot/local-final-source-check'
OUT = REPO / 'reports/pt5-oracle-20261107'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace(text, old, new, count=1):
    actual = text.count(old)
    if actual != count:
        raise ValueError(f'patch anchor count {actual} != {count}: {old[:100]!r}')
    return text.replace(old, new)


def transform(name, text):
    r = lambda a, b, n=1: replace(text, a, b, n)
    if name == 'native/mmu/mmu.h':
        text = r('using u64 = std::uint64_t;', '''using u64 = std::uint64_t;
#ifndef PIM_PAGE_TABLE_LEVELS
#define PIM_PAGE_TABLE_LEVELS 4
#endif
inline constexpr unsigned page_table_levels = PIM_PAGE_TABLE_LEVELS;
static_assert(page_table_levels == 4 || page_table_levels == 5);
inline constexpr unsigned psc_levels = page_table_levels - 1;
inline constexpr unsigned virtual_address_bits = 12 + 9 * page_table_levels;''')
        text = replace(text, 'std::array<CacheConfig, 3> psc{{{2, 2, 2}, {4, 4, 2}, {32, 4, 2}}};', '''#if PIM_PAGE_TABLE_LEVELS == 5
  std::array<CacheConfig, psc_levels> psc{{{1, 1, 2}, {2, 2, 2}, {4, 4, 2}, {32, 4, 2}}};
#else
  std::array<CacheConfig, psc_levels> psc{{{2, 2, 2}, {4, 4, 2}, {32, 4, 2}}};
#endif''')
        text = replace(text, 'std::array<u64,4>', 'std::array<u64,page_table_levels>', 2)
        text = replace(text, 'std::array<u64, 3> level_hits{}, deepest_hits{}; // PML4, PDP, PD', 'std::array<u64, psc_levels> level_hits{}, deepest_hits{}; // root through PD')
        text = replace(text, 'for (unsigned i = 0; i < 3; ++i) if (mask', 'for (unsigned i = 0; i < psc_levels; ++i) if (mask')
        text = replace(text, 'unsigned level = 4;', 'unsigned level = page_table_levels;')
        text = replace(text, 'std::array<Cache, 3> psc_;', 'std::vector<Cache> psc_;')
        text = text.replace('Real four-level descriptor tree', 'Real compile-time four/five-level descriptor tree')
    elif name == 'native/mmu/mmu.cc':
        text = r('for (auto cache : {l1, stlb, pb, psc[0], psc[1], psc[2]})', 'auto caches = std::vector<CacheConfig>{l1, stlb, pb};\n  caches.insert(caches.end(), psc.begin(), psc.end());\n  for (auto cache : caches)')
        for i in range(3):
            text = replace(text, f'&c.psc[{i}]', f'&c.psc[{i} + page_table_levels - 4]', 2)
        text = replace(text, '  std::ifstream input(path);', '''  if constexpr (page_table_levels == 5) {
    keys.emplace("pml5_entries", &c.psc[0].entries);
    keys.emplace("pml5_ways", &c.psc[0].ways);
  }
  std::ifstream input(path);''')
        text = replace(text, 'for (unsigned shift : {12u, 21u, 30u, 39u})', 'for (unsigned shift = 12; shift < virtual_address_bits; shift += 9)')
        text = replace(text, 'bool PageTable::canonical(u64 va) { return (va >> 47) == 0 || (va >> 47) == 0x1ffff; }', '''bool PageTable::canonical(u64 va) {
  constexpr unsigned sign = virtual_address_bits - 1;
  return (va >> sign) == 0 || (va >> sign) == (std::numeric_limits<u64>::max() >> sign);
}''')
        text = replace(text, 'unsigned level = 4;', 'unsigned level = page_table_levels;', 4)
        text = replace(text, 'std::array<u64,4>', 'std::array<u64,page_table_levels>')
        text = replace(text, 'std::array<Descriptor,4>', 'std::array<Descriptor,page_table_levels>')
        text = replace(text, 'i<4', 'i<page_table_levels', 2)
        text = replace(text, 'level_shift(4-i)', 'level_shift(page_table_levels-i)')
        text = replace(text, 'i==3 ?', 'i==page_table_levels-1 ?')
        text = replace(text, 'psc_{Cache(c.psc[0]), Cache(c.psc[1]), Cache(c.psc[2])}, memory_port_', 'memory_port_')
        text = replace(text, '  config_.validate(); prefetch_.validate();', '  config_.validate(); prefetch_.validate();\n  for (const auto& p : c.psc) psc_.emplace_back(p);')
        text = replace(text, 'psc_[4 - op.level]', 'psc_[page_table_levels - op.level]')
        text = replace(text, '(4 - level)', '(page_table_levels - level)')
        text = replace(text, 'op->level = 4;', 'op->level = page_table_levels;')
        text = text.replace('the three paging-structure caches', 'all non-leaf paging-structure caches')
    elif name in ('native/champsim_stage3/pim_pipeline.h', 'native/champsim_stage3/pim_pipeline.cc'):
        text = r('std::array<u64,4>', 'std::array<u64,mmu::page_table_levels>')
        if name.endswith('.cc'):
            text = replace(text, 'unsigned level = 4;', 'unsigned level = mmu::page_table_levels;')
    elif name == 'native/champsim_stage3/physical_layout.h':
        text = r('std::array<mmu::u64, 4>', 'std::array<mmu::u64, mmu::page_table_levels>')
        text = text.replace('Root (level 4)', 'Root (configured level)')
    elif name == 'native/champsim_stage3/physical_layout.cc':
        text = r('namespace {\n', 'namespace {\nconstexpr unsigned levels = mmu::page_table_levels;\n')
        text = replace(text, '(e.va>>47)==0', '(e.va>>(mmu::virtual_address_bits-1))==0')
        text = replace(text, 'level<=4', 'level<=levels')
        text = replace(text, '{"page_table_levels",4}', '{"page_table_levels",levels}')
        text = replace(text, '"lower_canonical_48bit"', '(levels==4 ? "lower_canonical_48bit" : "lower_canonical_57bit")')
        text = replace(text, '"sorted_asid_va; each page: PTE levels 4,3,2,1 then data"', '(levels==4 ? "sorted_asid_va; each page: PTE levels 4,3,2,1 then data" : "sorted_asid_va; each page: PTE levels 5,4,3,2,1 then data")')
        text = replace(text, 'bytes{page_size},4,', 'bytes{page_size},levels,')
        text = replace(text, 'std::array<u64,4>', 'std::array<u64,levels>', 2)
        text = replace(text, 'i<4', 'i<levels')
        text = replace(text, 'vpn,4-i', 'vpn,levels-i')
        text = replace(text, 'j<4', 'j<levels')
        text = replace(text, 'level=4-j', 'level=levels-j')
    elif name == 'native/champsim_stage3/runner.cc':
        text = r('const std::array<std::string, 3> names{"pml4", "pdp", "pd"};', '''std::vector<std::string> names{"pml4", "pdp", "pd"};
    if constexpr (mmu::page_table_levels == 5) names.insert(names.begin(), "pml5");
    u64 skipped = 0;
    for (unsigned i = 0; i < names.size(); ++i) skipped += (i+1) * value.deepest_hits[i];''')
        text = replace(text, 'value.deepest_hits[0] + 2 * value.deepest_hits[1] + 3 * value.deepest_hits[2]', 'skipped')
        text = replace(text, '"one actual walker launch; three parallel level probes"', '(mmu::page_table_levels==4 ? "one actual walker launch; three parallel level probes" : "one actual walker launch; four parallel level probes")')
        text = replace(text, 'for (unsigned i = 0; i < 3; ++i) { d.level_hits', 'for (unsigned i = 0; i < mmu::psc_levels; ++i) { d.level_hits')
    elif name == 'native/champsim_stage3/layout_tests.cc':
        text = r('namespace {\n', 'namespace {\nconstexpr unsigned levels = mmu::page_table_levels;\n')
        text = replace(text, 'bytes{4096},4,', 'bytes{4096},levels,')
        text = replace(text, 'i<4', 'i<levels')
        text = replace(text, 'vpn,4-i', 'vpn,levels-i')
        text = replace(text, '.ptes[3]', '.ptes[levels-1]', 6)
        text = replace(text, '(pwc?1u:4u)', '(pwc?1u:levels)')
        text = replace(text, 'm.stats().pte_references==4 && h.stats().oracle_issued==4 && h.stats().oracle_completed==4', 'm.stats().pte_references==levels && h.stats().oracle_issued==levels && h.stats().oracle_completed==levels')
        text = replace(text, 'h.stats().oracle_return_levels[target]==4', 'h.stats().oracle_return_levels[target]==levels')
        extra = (Path(__file__).parent/'five_level_tests.inc').read_text(encoding='utf8')
        anchor = '  unsigned failed=0;for(const auto& [name,body]:tests)'
        text = replace(text, anchor, extra+'\n'+anchor)
    return text


def main():
    source = OUT / 'source'
    if source.exists():
        raise FileExistsError(source)
    manifest = {}
    outputs = {}
    for folder in ('native/mmu', 'native/champsim_stage3'):
        for p in sorted((FROZEN/folder).iterdir()):
            if not p.is_file() or p.suffix not in ('.h', '.cc', '.inc'):
                continue
            rel = p.relative_to(FROZEN).as_posix()
            origin = REPO/'reports/stage541-layer-sampling/evidence/runner.cc' if rel.endswith('/runner.cc') else p
            data = origin.read_bytes()
            result = transform(rel, data.decode('utf8').replace('\r\n', '\n')).encode('utf8')
            manifest[rel] = dict(origin=str(origin.relative_to(REPO)), source_sha256=digest(data), output_sha256=digest(result), bytes=len(result))
            outputs[rel] = result
    for rel, result in outputs.items():
        target = source/rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result)
    (OUT/'source-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf8')
    print(json.dumps(dict(files=len(manifest),bytes=sum(v['bytes'] for v in manifest.values()),out=str(source))))


if __name__ == '__main__':
    main()
