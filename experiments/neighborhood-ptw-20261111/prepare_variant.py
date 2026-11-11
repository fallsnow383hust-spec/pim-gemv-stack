"""Apply an auditable optional neighborhood extension to the frozen ChampSim MMU.

The dirty canonical tree, old binaries and formal results are never edited.
"""
import argparse,difflib,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
root=Path(__file__).resolve().parent;out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
manifest=json.loads((root/'BASE.json').read_text());original={}
for name,v in manifest['files'].items():
 data=(root/'reference'/name).read_bytes();assert hashlib.sha256(data).hexdigest()==v['sha256'],name
 original[name]=data.decode().replace('\r\n','\n')
changes=dict(original)
def edit(name,old,new):
 assert changes[name].count(old)==1,(name,old[:85],changes[name].count(old))
 changes[name]=changes[name].replace(old,new,1)
edit('mmu.h','class Model {', '''struct NeighborhoodConfig {
  bool enabled = false;
  unsigned scan_width = 1, scan_latency = 1;
};
struct NeighborhoodStats {
  u64 line_events = 0, candidates = 0, scanned = 0, updates = 0;
  u64 nonleaf_updates = 0, leaf_completions = 0, faults = 0, levels_advanced = 0;
  u64 walker_holds = 0, resumed_walks = 0, slot_stalls = 0;
  u64 scan_jobs_peak = 0, candidates_peak = 0, scan_cycles = 0;
  std::array<u64, page_table_levels> by_level{};
};

class Model {''')
edit('mmu.h','PrefetchConfig prefetch = {});','PrefetchConfig prefetch = {}, NeighborhoodConfig neighborhood = {});')
edit('mmu.h','return operations_.empty() && prefetch_queue_.empty();','return operations_.empty() && prefetch_queue_.empty() && neighbor_scans_.empty();')
edit('mmu.h','  const Stats& stats() const { return stats_; }','  const Stats& stats() const { return stats_; }\n  const NeighborhoodStats& neighborhood_stats() const { return neighbor_stats_; }')
edit('mmu.h','    unsigned level = page_table_levels;','    unsigned level = page_table_levels;\n    bool neighbor_progress = false;')
edit('mmu.h','  Config config_;','''  // PWST information is reused from active walker records, not the ingress.
  struct NeighborProvider { u64 asid, va; unsigned level; };
  struct NeighborScan {
    u64 line, ready;
    std::array<Descriptor, 8> descriptors;
    std::vector<NeighborProvider> providers;
    std::vector<u64> candidates;
    std::size_t next = 0;
  };
  NeighborhoodConfig neighborhood_;
  NeighborhoodStats neighbor_stats_;
  std::deque<NeighborScan> neighbor_scans_;
  bool neighbor_pending(const Operation&) const;
  bool neighbor_match(const Operation&, const NeighborProvider&) const;
  bool neighbor_blocked(const Operation&);
  void capture_neighbor_line(const MemoryRead&);
  void scan_neighbors();
  Config config_;''')
edit('mmu.cc','Model::Model(Config c, MemoryPort* memory_port, PrefetchConfig prefetch) : config_(c),','Model::Model(Config c, MemoryPort* memory_port, PrefetchConfig prefetch, NeighborhoodConfig neighborhood) : neighborhood_(neighborhood), config_(c),')
edit('mmu.cc','  config_.validate(); prefetch_.validate();','''  config_.validate(); prefetch_.validate();
  require(neighborhood_.scan_width && neighborhood_.scan_latency, "positive neighborhood scan resources required");
  require(!neighborhood_.enabled || (prefetch_.policy == "none" && !config_.pim_perfect_l1 &&
      !config_.pim_perfect_stlb && !config_.pim_perfect_pwc && config_.pim_all_pte_hit == "none" &&
      config_.pim_pte_cache_hit == "none" && !config_.pim_leaf_pte_l1_hit &&
      !config_.pim_leaf_pte_l2_hit && !config_.pim_leaf_pte_llc_hit),
      "neighborhood prototype cannot be mixed with prefetch/Oracle");''')
edit('mmu.cc','          walker_reserved_count_, memory_.size()};','          walker_reserved_count_, memory_.size() + neighbor_scans_.size()};')
edit('mmu.cc','  account_memory(*it, service_level, forced);','  account_memory(*it, service_level, forced);\n  if (neighborhood_.enabled) capture_neighbor_line(*it);')
edit('mmu.cc','    const auto read = std::move(*it);','    if (neighborhood_.enabled) capture_neighbor_line(*it);\n    const auto read = std::move(*it);')
edit('mmu.cc','  unsigned fill_used = 0;','  if (neighborhood_.enabled) scan_neighbors();\n  unsigned fill_used = 0;')
edit('mmu.cc','    auto* op = select(State::WalkWait, 6); if (!op) break;','    auto* op = select(State::WalkWait, 6, [&](const Operation& c) { return !neighborhood_.enabled || !neighbor_blocked(c); }); if (!op) break;')
edit('mmu.cc','    set_state(*op, State::PSCProbe); op->table = table_.root(op->asid); op->level = page_table_levels;','''    set_state(*op, State::PSCProbe);
    if (!op->neighbor_progress) { op->table = table_.root(op->asid); op->level = page_table_levels; }
    else ++neighbor_stats_.resumed_walks;''')
edit('mmu.cc','      op->result = entry;\n      op->psc_hit_mask |= 1u << i;','''      // A cached pointer may advance the saved progress, never roll it back.
      if (!op->neighbor_progress || (entry->shift - 12) / 9 < op->level) op->result = entry;
      op->psc_hit_mask |= 1u << i;''')
edit('mmu.cc','      return memory_.size() < config_.memory_slots || (merge &&','      return occupancy()[4] < config_.memory_slots || (merge &&')
patch=[]
for name,text in changes.items():
 (out/name).write_text(text,encoding='utf8',newline='\n')
 if text!=original[name]:patch.extend(difflib.unified_diff(original[name].splitlines(True),text.splitlines(True),fromfile='a/native/mmu/'+name,tofile='b/native/mmu/'+name))
for name in ['neighborhood.cc','neighborhood_tests.cc']:(out/name).write_bytes((root/name).read_bytes())
(out/'neighborhood.patch').write_text(''.join(patch),encoding='utf8')
cmake='''cmake_minimum_required(VERSION 3.16)
project(neighborhood_ptw LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
add_compile_options(-Wall -Wextra -Wpedantic -Werror)
enable_testing()
'''
for levels in [4,5]:
 cmake+=f'''add_library(mmu{levels} mmu.cc translation_prefetch.cc neighborhood.cc)
target_compile_definitions(mmu{levels} PUBLIC PIM_PAGE_TABLE_LEVELS={levels})
target_include_directories(mmu{levels} PUBLIC .)
add_executable(neighborhood{levels} neighborhood_tests.cc)
target_link_libraries(neighborhood{levels} PRIVATE mmu{levels})
add_test(NAME neighborhood{levels} COMMAND neighborhood{levels})
'''
 # The historical suite hard-codes three PWC counters and is four-level only.
 # Preserve it byte-for-byte rather than silently changing its expectations.
 if levels!=4:continue
 cmake+=f'''add_executable(compat{levels} tests.cc)
target_link_libraries(compat{levels} PRIVATE mmu{levels})
add_test(NAME compat{levels} COMMAND compat{levels})
'''
 # Compile the byte-verified unmodified reference as an independent regression
 # executable. The mode-off stdout must equal this executable's stdout.
 for name in original:
  path=out/'reference'/name;path.parent.mkdir(exist_ok=True);path.write_text(original[name],encoding='utf8',newline='\n')
 cmake+=f'''add_library(reference{levels} reference/mmu.cc reference/translation_prefetch.cc)
target_compile_definitions(reference{levels} PUBLIC PIM_PAGE_TABLE_LEVELS={levels})
target_include_directories(reference{levels} PUBLIC reference)
add_executable(reference_compat{levels} reference/tests.cc)
target_link_libraries(reference_compat{levels} PRIVATE reference{levels})
add_test(NAME reference_compat{levels} COMMAND reference_compat{levels})
'''
(out/'CMakeLists.txt').write_text(cmake)
result={name:hashlib.sha256((out/name).read_bytes()).hexdigest() for name in sorted(p.name for p in out.iterdir() if p.is_file())}
(out/'source-sha256.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(dict(prepared=str(out),source_sha256=result),indent=2))
