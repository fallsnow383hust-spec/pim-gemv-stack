#include "runner.h"
#include "bounded_json.h"
#include "layout_sha256.h"
#include "physical_layout.h"
#include "stage524_metrics.h"
#include "stage511_metrics.h"
#include "stage518_metrics.h"
#include "stage522_metrics.h"
#include "translation_accounting.h"
#include "host_async.h"
#include "xz_lines.h"
#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <functional>
#include <fstream>
#include <iostream>
#include <numeric>
#include <optional>
#include <set>
#include <stdexcept>
#include <zlib.h>

// The ordinary upstream configuration generator defines these in a generated
// translation unit. The isolated core target fixes line/base-page geometry.
extern const std::size_t NUM_CPUS = 1;
extern const unsigned BLOCK_SIZE = 64;
extern const unsigned PAGE_SIZE = 4096;
extern const unsigned LOG2_BLOCK_SIZE = 6;
extern const unsigned LOG2_PAGE_SIZE = 12;
static const auto wall_start = std::chrono::steady_clock::now();
std::chrono::seconds elapsed_time() { return std::chrono::duration_cast<std::chrono::seconds>(std::chrono::steady_clock::now() - wall_start); }

namespace pim::ooo {
namespace {
void require(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
class TraceLines {
 public:
  explicit TraceLines(const std::string& path) {
    if (path == "-") { standard_input_ = true; return; }
    if (path.size() >= 3 && path.compare(path.size() - 3, 3, ".xz") == 0) {
      xz_ = std::make_unique<XzLines>(path);
    } else if (path.size() >= 3 && path.compare(path.size() - 3, 3, ".gz") == 0) {
      compressed_ = gzopen(path.c_str(), "rb");
      require(compressed_ != nullptr, "cannot open gzip trace");
      if (gzbuffer(compressed_, 256 * 1024) != 0 || gzdirect(compressed_)) {
        gzclose(compressed_); compressed_ = nullptr;
        throw std::runtime_error("invalid gzip trace header or buffer allocation");
      }
    } else {
      plain_.open(path);
      require(plain_.good(), "cannot open trace");
    }
  }
  TraceLines(const TraceLines&) = delete;
  TraceLines& operator=(const TraceLines&) = delete;
  ~TraceLines() { if (compressed_) gzclose(compressed_); }
  bool getline(std::string& line) {
    if (standard_input_) {
      const bool found = static_cast<bool>(std::getline(std::cin, line));
      require(!std::cin.bad(), "error reading streamed trace"); return found;
    }
    if (xz_) return xz_->getline(line);
    line.clear();
    if (!compressed_) {
      const bool found = static_cast<bool>(std::getline(plain_, line));
      require(!plain_.bad(), "error reading plain trace");
      return found;
    }
    // gzgets terminates every successful read; no byte beyond that terminator
    // is inspected. Avoid clearing 64 KiB for each JSONL record.
    std::array<char, 65536> part;
    for (;;) {
      char* value = gzgets(compressed_, part.data(), static_cast<int>(part.size()));
      int code = Z_OK;
      const char* message = gzerror(compressed_, &code);
      if (code != Z_OK && code != Z_STREAM_END)
        throw std::runtime_error(std::string("gzip trace read failed: ") + message);
      if (!value) {
        require(gzeof(compressed_) != 0, "gzip trace ended without EOF");
        return !line.empty();
      }
      const size_t bytes = std::strlen(part.data());
      require(bytes != 0, "NUL byte in gzip JSONL trace");
      line.append(part.data(), bytes);
      if (line.back() == '\n') { line.pop_back(); return true; }
    }
  }
 private:
  bool standard_input_ = false;
  std::unique_ptr<XzLines> xz_;
  std::ifstream plain_;
  gzFile compressed_ = nullptr;
};
int register_id(const std::string& name) {
  require(name.size() > 3 && name.substr(0, 3) == "zmm", "v8 data operands must be ZMMs");
  const int n = std::stoi(name.substr(3)); require(n >= 0 && n < 32, "invalid ZMM"); return 64 + n;
}
json stamp(u64 value) { return value == NEVER ? json(nullptr) : json(value); }
u64 percentile(const std::vector<u64>& samples, unsigned percent) { return latency_suffix(samples).percentile(percent); }
u64 percentile(const ExactLatency& samples, unsigned percent) { return samples.percentile(percent); }
double average(u64 sum, u64 count) { return count ? static_cast<double>(sum) / count : 0.0; }
double average(const std::vector<u64>& samples) {
  return samples.empty() ? 0.0
                         : static_cast<double>(std::accumulate(samples.begin(), samples.end(), u64{0})) / samples.size();
}
}
ooo_model_instr instruction(u64 id, Kind kind, std::vector<int> src, std::vector<int> dst) {
  input_instr raw{}; raw.ip = 0x401000;
  ooo_model_instr result(0, raw);
  result.instr_id = id;
  result.source_registers.assign(src.begin(), src.end()); result.destination_registers.assign(dst.begin(), dst.end());
  result.pim_record = std::make_shared<Record>();
  result.pim_record->id = id; result.pim_record->pc = raw.ip; result.pim_record->kind = kind;
  return result;
}
namespace {
std::vector<int> trace_registers(const json& values) {
  std::vector<int> result;
  for (const auto& value : values)
    result.push_back(value.is_string() ? register_id(value.get<std::string>()) : value.get<int>());
  return result;
}

ooo_model_instr trace_instruction(const json& j, u64 expected_seq, bool mixed, bool wide = false) {
  require(j.at("event_seq").get<u64>() == expected_seq, "trace instruction ordering/schema");
  const auto event = j.at("event").get<std::string>();
  Kind kind = Kind::Alu;
  std::vector<int> address_sources, src, dst;
  input_instr raw{};
  raw.ip = j.at("pc").get<u64>();
  if (event == "CPU_INSTR") {
    require(mixed, "CPU_INSTR requires v9 mixed trace");
    raw.is_branch = j.value("is_branch", false);
    raw.branch_taken = j.value("branch_taken", false);
    src = trace_registers(j.at("source_registers"));
    dst = trace_registers(j.at("destination_registers"));
    require(wide || (src.size() <= std::size(raw.source_registers) && dst.size() <= std::size(raw.destination_registers)),
            "CPU register operand count exceeds input_instr");
    require(std::all_of(src.begin(), src.end(), [](int reg) { return reg >= 0 && reg <= 255; }) &&
            std::all_of(dst.begin(), dst.end(), [](int reg) { return reg >= 0 && reg <= 255; }),
            "CPU register ID exceeds input_instr encoding");
    for (std::size_t i = 0; i < std::size(raw.source_registers); ++i)
      if (i < src.size()) raw.source_registers[i] = static_cast<unsigned char>(src[i]);
    for (std::size_t i = 0; i < std::size(raw.destination_registers); ++i)
      if (i < dst.size()) raw.destination_registers[i] = static_cast<unsigned char>(dst[i]);
    if (wide) {
      address_sources = trace_registers(j.at("address_source_registers"));
      require(std::all_of(address_sources.begin(), address_sources.end(), [](int reg) { return reg > 0 && reg < 256; }),
              "CPU address register exceeds dense encoding");
    }
    bool reads = false, writes = false;
    if (wide) {
      for (const auto& a : j.at("memory_accesses")) {
        if (a.at("write").get<bool>()) writes = true; else reads = true;
      }
    } else {
      reads = !j.at("source_memory").empty(); writes = !j.at("destination_memory").empty();
    }
    kind = writes ? Kind::Store : reads ? Kind::Load : Kind::Alu;
  } else {
    require(event == "PIM_OP" || event == "CPU_OP", "unknown trace instruction event");
    const std::string op = j.at("operation");
    if (event == "PIM_OP") kind = Kind::Pim;
    else if (op == "VPMOVZXWD" && j.at("valid_lanes").get<unsigned>() > 0) kind = Kind::Load;
    else if (op == "VMOVDQU16" || op == "VMOVUPS") kind = Kind::Store;
    else require(op == "VXORPS" || op == "VPSLLD" || op == "VCVTNE2PS2BF16" || op == "VPMOVZXWD",
                 "unsupported compute-slice opcode");
    if (j.contains("address_source_registers")) address_sources = trace_registers(j.at("address_source_registers"));
    else if (kind == Kind::Pim) address_sources = {128, 129, 130};
    else if (kind == Kind::Load || kind == Kind::Store) address_sources = {131};
    src = trace_registers(j.at("source_registers"));
    dst = trace_registers(j.at("destination_registers"));
  }
  std::vector<int> all_sources = address_sources;
  all_sources.insert(all_sources.end(), src.begin(), src.end());
  if (wide && event == "CPU_INSTR") {
    // The constructor only needs presence bits to classify branches. Full
    // (possibly >4/>2) dependency lists are installed immediately afterwards.
    const auto present = [](const std::vector<int>& regs, int reg) {
      return std::find(regs.begin(), regs.end(), reg) != regs.end();
    };
    std::fill(std::begin(raw.source_registers), std::end(raw.source_registers), 0);
    std::fill(std::begin(raw.destination_registers), std::end(raw.destination_registers), 0);
    unsigned index = 0;
    for (int reg : {6, 25, 26}) if (present(all_sources, reg)) raw.source_registers[index++] = reg;
    if (std::any_of(all_sources.begin(), all_sources.end(), [](int reg) { return reg != 6 && reg != 25 && reg != 26; }))
      raw.source_registers[index] = 1;
    if (present(dst, 6)) raw.destination_registers[0] = 6;
    if (present(dst, 26)) raw.destination_registers[1] = 26;
  }
  ooo_model_instr result(0, raw);
  result.instr_id = expected_seq + 1;
  result.source_registers.assign(all_sources.begin(), all_sources.end());
  result.destination_registers.assign(dst.begin(), dst.end());
  result.pim_record = std::make_shared<Record>();
  auto& r = *result.pim_record;
  r.id = result.instr_id; r.pc = raw.ip; r.kind = kind; r.asid = j.value("asid", 1ULL);
  r.address_sources = static_cast<unsigned>(address_sources.size());
  if (event == "CPU_INSTR") {
    if (wide) {
      r.cpu_opcode = j.at("cpu_opcode").get<std::string>();
      for (const auto& a : j.at("memory_accesses"))
        r.cpu_operands.push_back({a.at("va").get<u64>(), a.at("bytes").get<unsigned>(), a.at("write").get<bool>()});
      if (j.contains("amx")) {
        const auto& a = j.at("amx");
        r.amx_rows = a.value("rows", 0u); r.amx_col_bytes = a.value("col_bytes", 0u);
        r.amx_reduction_pairs = a.value("reduction_pairs", 0u);
      }
    } else {
      for (const auto& address : j.at("source_memory")) r.cpu_operands.push_back({address.get<u64>(), 1, false});
      for (const auto& address : j.at("destination_memory")) r.cpu_operands.push_back({address.get<u64>(), 1, true});
    }
  } else if (kind == Kind::Pim) {
    require(dst.size() == 2 && src.size() == 2 && src[0] == dst[0] && src[1] == dst[1],
            "PIM requires read/write of the same two ZMMs");
    require(!j.contains("result_va"), "PIM must not have a result memory operand");
    r.matrix = j.at("matrix_va"); r.vector = j.at("vector_va");
    const auto layout = j.value("matrix_layout", std::string("column-major"));
    require(layout == "column-major" || layout == "row-major", "unsupported PIM matrix layout");
    r.matrix_row_major = layout == "row-major";
    if (r.matrix_row_major) {
      require(!j.contains("matrix_column_stride_bytes"), "row-major trace has ambiguous column stride");
      r.matrix_row_stride = j.at("matrix_row_stride_bytes");
    } else {
      require(!j.contains("matrix_row_stride_bytes"), "column-major trace has ambiguous row stride");
      r.stride = j.at("matrix_column_stride_bytes");
    }
    r.valid_m = j.at("valid_m"); r.valid_k = j.at("valid_outputs");
  } else if (r.memory()) {
    r.cpu_va = j.at("result_va");
    if (j.contains("memory_bytes")) r.cpu_bytes = j.at("memory_bytes");
    else if (kind == Kind::Load) r.cpu_bytes = 2 * j.at("valid_lanes").get<unsigned>();
    else r.cpu_bytes = 2 * j.at("valid_outputs").get<unsigned>();
  }
  return result;
}

void append_mappings(std::vector<mmu::Entry>& mappings, const json& j, bool native_layout = false) {
  require(j.at("event") == "VM_MAP" || (native_layout && j.at("event") == "VM_PAGES"), "VA-only inventory requires native layout");
  for (const auto& s : j.at("segments")) {
    u64 size = s.at("page_size"), length = s.at("length");
    require(size == 4096 || size == 2097152 || size == 1073741824, "invalid page size");
    require(length % size == 0 && length > 0, "mapping length");
    const u64 va = s.at("va_base");
    require(va <= ~u64{0} - (length - 1), "virtual range overflow");
    if (!native_layout) require(s.at("pa_base").get<u64>() <= ~u64{0} - (length - 1), "physical range overflow");
    unsigned shift = size == 4096 ? 12 : size == 2097152 ? 21 : 30;
    for (u64 offset = 0; offset < length; offset += size)
      mappings.push_back({j.at("asid"), s.at("va_base").get<u64>() + offset,
                          native_layout ? 0 : s.at("pa_base").get<u64>() + offset, shift});
  }
}
}
Workload load_trace(const std::string& path) {
  TraceLines input(path);
  Workload w; std::string line; bool header = false;
  while (input.getline(line)) {
    const auto j = json::parse(line);
    const auto event = j.at("event").get<std::string>();
    if (event == "TRACE_HEADER") {
      require(!header && j.at("schema") == "pim-vmm-trace-v8", "expected one v8 trace header"); header = true;
    } else if (event == "VM_MAP") {
      require(w.instructions.empty(), "late VM map");
      append_mappings(w.mappings, j);
    } else if (event == "PIM_OP" || event == "CPU_OP") {
      require(header, "trace instruction before header");
      // Footprints, derived pages/PAs, mb/kb/group, assembly and dependencies
      // from the trace are deliberately not consumed by this timing model.
      w.instructions.push_back(trace_instruction(j, w.instructions.size(), false));
    } else require(event == "PIM_PLAN", "unknown trace event");
  }
  require(header && !w.instructions.empty(), "empty trace");
  return w;
}
namespace {
void map_trace_code(Pipeline& pipeline, const std::vector<mmu::Entry>& mappings, const CodePages& code) {
  // Legacy trace layouts can include large data leaves. Keep those mappings and
  // choose free physical pages for code-only mappings below the reserved PT region.
  std::map<std::pair<u64,u64>,const mmu::Entry*> by_va;
  std::map<u64,u64> physical_ends;
  for(const auto& e:mappings) {
    by_va.emplace(std::make_pair(e.asid,e.va),&e);
    auto& end=physical_ends[e.pa];
    end=std::max(end,e.pa+(u64{1}<<e.shift));
  }
  u64 next_pa=0;
  auto frame=physical_ends.begin();
  for(const auto& key:code) {
    auto it=by_va.upper_bound(key);
    if(it!=by_va.begin()) {
      const auto& e=*std::prev(it)->second;
      if(e.asid==key.first && key.second-e.va<(u64{1}<<e.shift)) continue;
    }
    while(frame!=physical_ends.end() && frame->first<=next_pa) {
      next_pa=std::max(next_pa,frame->second); ++frame;
    }
    require(next_pa<0x000F000000000000ULL,"no physical frame for instruction page");
    pipeline.map({key.first,key.second,next_pa,12,true,false});
    next_pa+=4096;
  }
}
CodePages trace_code_pages(const std::string& path,const json& header,u64 instruction_limit) {
  CodePages code;
  if(header.contains("instruction_pages")) {
    for(const auto& row:header.at("instruction_pages")) {
      require(row.is_array() && row.size()==2 && row.at(0).is_number_unsigned() &&
              row.at(1).is_number_unsigned(),"invalid instruction_pages entry");
      const u64 va=row.at(1);
      require(!(va&4095) && mmu::PageTable::canonical(va),"invalid instruction page VA");
      code.emplace(row.at(0).get<u64>(),va);
    }
    return code;
  }
  require(path!="-","streamed ITLB trace needs instruction_pages [[ASID,page_base],...] in TRACE_HEADER");
  TraceLines scan(path);
  std::string line;
  require(scan.getline(line) && scan.getline(line),"trace lacks header or VM map");
  u64 count=0;
  while(count<instruction_limit && scan.getline(line)) {
    if(line.empty()) continue;
    const auto row=json::parse(line);
    code.emplace(row.value("asid",1ULL),row.at("pc").get<u64>()&~u64{4095});
    ++count;
  }
  return code;
}
json ifetch_counts(const mmu::Stats& end,const mmu::Stats& start) {
  return {{"requests",end.itlb_requests-start.itlb_requests},{"completed",end.itlb_completed-start.itlb_completed},
          {"hits",end.itlb_hits-start.itlb_hits},{"misses",end.itlb_misses-start.itlb_misses},
          {"walks",end.itlb_walks-start.itlb_walks},{"stlb_cross_merges",end.stlb_cross_merges-start.stlb_cross_merges}};
}
Run simulate_source(std::vector<mmu::Entry> mappings,
                    std::function<std::optional<ooo_model_instr>()> source,
                    Config config, mmu::Config mmu_config, CoreConfig core_config,
                    MemoryConfig memory_config, bool summary_only, u64 max_cycles, u64 measurement_begin = NEVER,
                    const CodePages& code_pages = {}) {
  require(core_config.rob && core_config.registers >= 8 && core_config.registers <= 32767 && core_config.width && core_config.scheduler && core_config.buffer, "invalid core config");
  // Bound packets waiting for MMU admission by the core's fetch-buffer capacity.
  // A full channel returns false to O3 so that its fetch stage retries the line.
  champsim::channel fetch=mmu_config.model_itlb
    ? champsim::channel(core_config.buffer,0,0,champsim::data::bits{6},false)
    : champsim::channel{};
  champsim::channel data;
  O3_CPU cpu{champsim::core_builder{}
    .clock_period(champsim::chrono::picoseconds{500})
    .ifetch_buffer_size(core_config.buffer).decode_buffer_size(core_config.buffer).dispatch_buffer_size(core_config.buffer)
    .dib_hit_buffer_size(core_config.buffer).dib_set(1).dib_way(1).dib_window(1)
    .register_file_size(core_config.registers).rob_size(core_config.rob).lq_size(64).sq_size(64)
    .fetch_queues(&fetch).data_queues(&data)
    .fetch_width(champsim::bandwidth::maximum_type{core_config.width})
    .decode_width(champsim::bandwidth::maximum_type{core_config.width})
    .dispatch_width(champsim::bandwidth::maximum_type{core_config.width})
    .dib_inorder_width(champsim::bandwidth::maximum_type{core_config.width})
    .schedule_width(champsim::bandwidth::maximum_type{core_config.scheduler})
    .execute_width(champsim::bandwidth::maximum_type{core_config.width})
    .retire_width(champsim::bandwidth::maximum_type{core_config.width})
    .decode_latency(1).dispatch_latency(1).schedule_latency(1).execute_latency(1)};
  cpu.warmup = false; cpu.show_heartbeat = false;
  if (config.bounded()) {
    require(memory_config.enabled, "bounded backend requires enabled memory hierarchy for address decoding");
    require(config.bounded_backend.return_lanes == memory_config.channels, "return lanes must match physical channels");
    (void)bounded::route_group(0, 0, memory_config.channels, config.bounded_backend.groups);
  }
  std::unique_ptr<SharedHierarchy> hierarchy;
  if (memory_config.enabled) hierarchy = std::make_unique<SharedHierarchy>(memory_config);
  cpu.pim_backend = std::make_shared<Pipeline>(config, mmu_config,
    memory_config.pte_shared ? hierarchy.get() : nullptr, hierarchy.get());
  json layout_metadata;
  require(memory_config.layout.policy == "trace" || memory_config.layout.policy == "champsim", "unknown layout policy");
  if (memory_config.layout.policy == "champsim") {
    require(hierarchy != nullptr && memory_config.pte_shared, "native layout requires shared memory hierarchy");
    const auto layout = make_physical_layout(std::move(mappings), hierarchy->layout_memory(), memory_config.layout,code_pages);
    for (const auto& row : layout.rows) cpu.pim_backend->map_at(row.entry, row.ptes);
    layout_metadata = layout.metadata;
  } else {
    require(!memory_config.layout.seed && memory_config.layout.manifest_in.empty() && memory_config.layout.manifest_out.empty(),
            "layout seed/manifest requires native layout");
    for (const auto& map : mappings) cpu.pim_backend->map(map);
    if(mmu_config.model_itlb) map_trace_code(*cpu.pim_backend,mappings,code_pages);
  }
  cpu.initialize(); cpu.begin_phase();
  Run run;
  // O3 groups adjacent instructions by VA line and tags the DIB by PC. A core
  // changes contexts only after draining fetch packets and prior instructions.
  const auto empty_dib=cpu.DIB;
  std::optional<u64> fetch_asid;
  std::optional<ooo_model_instr> held_input;
  std::map<u64,champsim::channel::request_type> outstanding_fetch;
  u64 next_fetch_tag=0;
  const auto fetch_idle=[&]{return outstanding_fetch.empty() && fetch.RQ.empty() && fetch.returned.empty();};
  u64 fed = 0, ticks = 0, peak_rob = 0, peak_lq = 0, free_min = core_config.registers;
  bool fault = false, source_done = false;
  std::map<std::string, u64> partition;
  Stats warm_stats;
  bounded::Stats warm_bounded;
  mmu::Stats warm_mmu;
  mmu::NeighborhoodStats warm_neighborhood;
  mmu::PrefetchStats warm_prefetch;
  HierarchyStats warm_hierarchy;
  std::array<CacheTrafficStats, 3> warm_caches{};
  DramTrafficStats warm_dram;
  std::map<std::string, u64> warm_partition;
  std::array<u64, 2> translation_head_cycles{}, warm_translation_head_cycles{};
  u64 measurement_tick = 0;
  u64 next_progress = 1;
  bool measuring = measurement_begin == NEVER || measurement_begin == 0;
  for (; ticks < max_cycles; ++ticks) {
    if (!measuring && fed == measurement_begin && static_cast<u64>(cpu.num_retired) == fed &&
        cpu.pim_backend->drained() && (!mmu_config.model_itlb || fetch_idle()) && (!hierarchy || hierarchy->idle())) {
      // Drain only in-flight work. Never invoke fast warmup or clear cache/TLB/PSC.
      warm_stats = cpu.pim_backend->stats(); warm_mmu = cpu.pim_backend->mmu_stats();
      warm_neighborhood = cpu.pim_backend->neighborhood_stats();
      if (config.bounded()) warm_bounded = cpu.pim_backend->bounded_stats();
      warm_prefetch = cpu.pim_backend->prefetch_stats();
      if (hierarchy) {
        warm_hierarchy = hierarchy->stats();
        warm_caches = {hierarchy->l1d_stats(), hierarchy->l2_stats(), hierarchy->llc_stats()};
        warm_dram = hierarchy->dram_stats();
      }
      warm_partition = partition; measurement_tick = ticks; measuring = true;
      warm_translation_head_cycles = translation_head_cycles;
    }
    while (!source_done && (measuring || fed < measurement_begin) &&
           cpu.input_queue.size() < static_cast<std::size_t>(cpu.IN_QUEUE_SIZE)) {
      if(!held_input) held_input=source();
      if(!held_input) { source_done = true; break; }
      if(mmu_config.model_itlb) {
        const u64 asid=held_input->pim_record->asid;
        if(fetch_asid && *fetch_asid!=asid) {
          if(static_cast<u64>(cpu.num_retired)!=fed || !fetch_idle()) break;
          cpu.DIB=empty_dib;
        }
        fetch_asid=asid;
        require(code_pages.count({asid,held_input->ip.to<u64>()&~u64{4095}})!=0,"instruction PC missing from code-page inventory");
      }
      if (!summary_only) run.records.push_back(held_input->pim_record);
      cpu.input_queue.push_back(std::move(*held_input)); held_input.reset(); ++fed;
    }
    if (fed >= next_progress && summary_only) {
      std::cerr << "STAGE511_PROGRESS " << json{{"fed", fed}, {"retired", cpu.num_retired},
        {"cycles", ticks}, {"measuring", measuring}}.dump() << '\n';
      next_progress = fed + 10000000;
    }
    if (hierarchy) hierarchy->tick();
    const auto before = cpu.num_retired;
    const auto reason = cpu.ROB.empty() ? "front_end_or_empty" :
      cpu.ROB.front().completed ? "retire_ready" : cpu.pim_backend->head_reason(*cpu.ROB.front().pim_record);
    const bool pim_head = config.stage522_diagnostics && !cpu.ROB.empty() &&
      cpu.ROB.front().pim_record->kind == Kind::Pim;
    cpu._operate(); // the actual upstream O3_CPU::operate, not a replacement core
    if (config.stage522_diagnostics && cpu.num_retired == before && std::string(reason) == "translation")
      ++translation_head_cycles[pim_head ? 1 : 0];
    ++partition[cpu.num_retired > before ? "retirement_progress" : reason];
    peak_rob = std::max(peak_rob, static_cast<u64>(cpu.ROB.size()));
    peak_lq = std::max(peak_lq, static_cast<u64>(std::count_if(cpu.LQ.begin(), cpu.LQ.end(), [](auto& x) { return x.has_value(); })));
    free_min = std::min(free_min, static_cast<u64>(cpu.reg_allocator.count_free_registers()));
    if(mmu_config.model_itlb) {
      for(const auto& reply:cpu.pim_backend->take_ifetch_responses()) {
        const auto it=outstanding_fetch.find(reply.tag);
        require(it!=outstanding_fetch.end(),"unowned instruction translation response");
        require(!reply.fault,"instruction fetch translation fault");
        require(it->second.v_address.to<u64>()==reply.va,"instruction response VA mismatch");
        // The core matches virtual lines and dynamic IDs. Instruction bytes use
        // ideal service after translation; retain the translated address as well.
        it->second.address=champsim::address{reply.pa};
        fetch.returned.emplace_back(it->second);
        outstanding_fetch.erase(it);
      }
      while(!fetch.RQ.empty()) {
        auto& packet=fetch.RQ.front();
        require(fetch_asid.has_value(),"instruction request has no active context");
        if(!cpu.pim_backend->submit_ifetch(next_fetch_tag,*fetch_asid,packet.v_address.to<u64>())) break;
        outstanding_fetch.emplace(next_fetch_tag++,std::move(packet));
        fetch.RQ.pop_front();
      }
    } else {
      for (auto& request : fetch.RQ) fetch.returned.emplace_back(request);
      fetch.RQ.clear();
    }
    require(data.RQ.empty() && data.WQ.empty() && data.PQ.empty(), "unexpected bypass of isolation data MMU");
    // Both halves are made valid by a single complete_inflight_instruction call.
    for (auto& instr : cpu.ROB) if (instr.pim_record->kind == Kind::Pim && instr.scheduled) {
      require(instr.destination_registers.size() == 2, "PIM macroinstruction split");
      bool lo = cpu.reg_allocator.isValid(instr.destination_registers[0]);
      bool hi = cpu.reg_allocator.isValid(instr.destination_registers[1]);
      require(lo == hi && lo == instr.completed, "non-atomic dual-ZMM completion");
    }
    if (!cpu.ROB.empty() && cpu.ROB.front().pim_record->fault) { fault = true; ++ticks; break; }
    if (source_done && static_cast<u64>(cpu.num_retired) == fed && (!mmu_config.model_itlb || fetch_idle())) { ++ticks; break; }
  }
  require(fed > 0, "empty trace");
  require(measuring && (measurement_begin == NEVER || fed > measurement_begin), "missing or empty measurement region");
  require(ticks < max_cycles, "O3_CPU failed to drain before max_cycles");
  // Architectural ROI ends at last retirement. Drain already issued
  // speculative work separately; never add this tail to application cycles.
  cpu.pim_backend->stop_prefetch();
  u64 drain_ticks = 0;
  while (!fault && !cpu.pim_backend->drained() && drain_ticks < 1000000) {
    if (hierarchy) hierarchy->tick();
    cpu.pim_backend->begin_cycle(ticks + ++drain_ticks);
    cpu.pim_backend->finish_cycle();
  }
  require(fault || cpu.pim_backend->drained(), "leaked translation/ready/execution resources");
  cpu.end_phase(0);
  const auto& s = cpu.pim_backend->stats(); const auto& m = cpu.pim_backend->mmu_stats();
  run.summary = {{"status", fault ? "precise_fault_stop" : "passed"}, {"cycles", ticks},
    {"retired", cpu.num_retired}, {"instructions", fed}, {"ipc", static_cast<double>(cpu.num_retired) / ticks},
    {"peak_rob", peak_rob}, {"peak_stock_lq", peak_lq}, {"minimum_free_physical_registers", free_min},
    {"peak_translation_queue", s.peak_tq}, {"peak_ready_queue", s.peak_rq}, {"peak_pim_inflight", s.peak_inflight},
    {"translation_requests", s.translation_requests}, {"translation_responses", s.translation_responses},
    {"data_requests", s.data_requests}, {"data_responses", s.data_responses}, {"data_port_rejections", s.data_port_rejections},
    {"pim_issued", s.issued_pim}, {"tq_full_cycles", s.tq_full_cycles}, {"rq_full_cycles", s.rq_full_cycles},
    {"engine_blocked_cycles", s.engine_blocked_cycles}, {"cycle_partition", partition},
    {"tq_entry_cycles", s.tq_entry_cycles}, {"tq_blocked_entry_cycles", s.tq_blocked_entry_cycles},
    {"shared_dtlb_request_width", mmu_config.l1_ports},
    {"dtlb_request_slots", s.dtlb_request_slots}, {"dtlb_ingress_block_cycles", s.dtlb_ingress_block_cycles},
    {"translation_groups_started", s.translation_groups_started},
    {"mmu_config", {{"l1_ports", mmu_config.l1_ports},
      {"pim_leaf_pte_l1_hit_latency", config.pim_leaf_pte_l1_hit_latency},
      {"pim_leaf_pte_l2_hit_latency", config.pim_leaf_pte_l2_hit_latency},
      {"pim_leaf_pte_llc_hit_latency", config.pim_leaf_pte_llc_hit_latency}}},
    {"prefetch_drain_cycles", drain_ticks}, {"perfect_l1_counterfactual", config.perfect_l1},
    {"mmu", {{"walks", m.walks}, {"l1_hits", m.l1_hits}, {"pb_hits", m.pb_hits}, {"stlb_hits", m.stlb_hits},
      {"pte_references", m.pte_references}, {"memory_transactions", m.memory_transactions}, {"request_merges", m.request_merges},
      {"pim_perfect_pwc_walks", m.pim_perfect_pwc_walks},
      {"pim_leaf_pte_l1_hits", m.pim_leaf_pte_l1_hits},
      {"pim_leaf_pte_l2_hits", m.pim_leaf_pte_l2_hits},
      {"pim_leaf_pte_llc_hits", m.pim_leaf_pte_llc_hits},
      {"memory_line_merges", m.memory_line_merges}, {"memory_port_rejections", m.memory_port_rejections},
      {"memory_latency_sum", m.memory_latency_sum}, {"memory_latency_max", m.memory_latency_max},
      {"demand_completed", m.demand_completed}, {"prefetch_completed", m.prefetch_completed}, {"demand_l1_misses", m.demand_l1_misses},
      {"demand_walks", m.demand_walks}, {"prefetch_walks", m.prefetch_walks},
      {"demand_pte_references", m.demand_pte_references}, {"prefetch_pte_references", m.prefetch_pte_references},
      {"peak_l1_mshrs", m.peak_l1}, {"peak_stlb_mshrs", m.peak_stlb},
      {"l1_mshr_full_cycles", m.l1_full_cycles}, {"stlb_mshr_full_cycles", m.stlb_full_cycles},
      {"ptw_queue_enqueues", m.ptw_queue_enqueues}, {"peak_ptw_queue", m.peak_ptw_queue},
      {"ptw_queue_full_cycles", m.ptw_queue_full_cycles},
      {"ptw_admission_wait_count", m.ptw_admission_wait_count},
      {"ptw_admission_wait_cycles_sum", m.ptw_admission_wait_sum},
      {"ptw_admission_wait_cycles_avg", average(m.ptw_admission_wait_sum, m.ptw_admission_wait_count)},
      {"ptw_admission_wait_cycles_p50", percentile(m.ptw_admission_wait_samples, 50)},
      {"ptw_admission_wait_cycles_p95", percentile(m.ptw_admission_wait_samples, 95)},
      {"ptw_admission_wait_cycles_max", m.ptw_admission_wait_max},
      {"ptw_queue_wait_count", m.ptw_queue_wait_count},
      {"ptw_queue_wait_cycles_sum", m.ptw_queue_wait_sum},
      {"ptw_queue_wait_cycles_avg", average(m.ptw_queue_wait_sum, m.ptw_queue_wait_count)},
      {"ptw_queue_wait_cycles_p50", percentile(m.ptw_queue_wait_samples, 50)},
      {"ptw_queue_wait_cycles_p95", percentile(m.ptw_queue_wait_samples, 95)},
      {"ptw_queue_wait_cycles_max", m.ptw_queue_wait_max},
      {"peak_walkers", m.peak_walkers}, {"walker_busy_cycles", m.walker_busy_cycles},
      {"walker_saturated_cycles", m.walker_saturated_cycles}, {"walker_blocked_cycles", m.walker_full_cycles},
      {"walk_service_count", m.walk_service_count}, {"walk_service_cycles_sum", m.walk_service_sum},
      {"walk_service_cycles_avg", average(m.walk_service_sum, m.walk_service_count)},
      {"walk_service_cycles_p50", percentile(m.walk_service_samples, 50)},
      {"walk_service_cycles_p95", percentile(m.walk_service_samples, 95)},
      {"walk_service_cycles_max", m.walk_service_max},
      {"peak_memory", m.peak_memory}, {"pte_memory_full_cycles", m.memory_full_cycles}}},
    {"model", memory_config.enabled ? "actual ChampSim O3_CPU with CPU-data cache/DRAM hierarchy" :
                                      "actual ChampSim O3_CPU / compute-slice translation isolation"},
    {"pte_path", !memory_config.enabled || !memory_config.pte_shared ? "finite fixed-latency MMU backing" :
                                                                       "shared L1D/L2/LLC/DRAM hierarchy"},
    {"summary_only", summary_only},
    {"ideal_translation_oracle", config.ideal_translation}, {"early_translation", config.early_translation}};
  if (mmu_config.memory_slots == 0)
    run.summary["mmu_config"]["pte_line_limit"] = nullptr;
  const auto neighborhood_json = [&](const mmu::NeighborhoodStats& all, const mmu::NeighborhoodStats& before) {
    json result = {{"enabled", config.neighborhood.enabled}, {"scan_width", config.neighborhood.scan_width},
      {"scan_latency", config.neighborhood.scan_latency}};
    result["line_events"] = all.line_events - before.line_events;
    result["candidates"] = all.candidates - before.candidates;
    result["scanned"] = all.scanned - before.scanned;
    result["updates"] = all.updates - before.updates;
    result["nonleaf_updates"] = all.nonleaf_updates - before.nonleaf_updates;
    result["leaf_completions"] = all.leaf_completions - before.leaf_completions;
    result["faults"] = all.faults - before.faults;
    result["levels_advanced"] = all.levels_advanced - before.levels_advanced;
    result["walker_holds"] = all.walker_holds - before.walker_holds;
    result["resumed_walks"] = all.resumed_walks - before.resumed_walks;
    result["slot_stalls"] = all.slot_stalls - before.slot_stalls;
    result["scan_cycles"] = all.scan_cycles - before.scan_cycles;

    result["updates_by_level"] = json::array();
    for (unsigned i=0; i<mmu::page_table_levels; ++i) result["updates_by_level"].push_back(all.by_level[i]-before.by_level[i]);
    return result;
  };
  run.summary["neighborhood"] = neighborhood_json(cpu.pim_backend->neighborhood_stats(), {});
  run.summary["neighborhood"]["candidates_peak"] = cpu.pim_backend->neighborhood_stats().candidates_peak;
  run.summary["neighborhood"]["scan_jobs_peak"] = cpu.pim_backend->neighborhood_stats().scan_jobs_peak;
  run.summary["mmu_final_occupancy"] = cpu.pim_backend->mmu_occupancy();
  if(mmu_config.model_itlb) {
    run.summary["instruction_translation"]=ifetch_counts(m,mmu::Stats{});
    auto& fi=run.summary["instruction_translation"];
    fi["itlb_entries"]=mmu_config.itlb.entries; fi["itlb_ways"]=mmu_config.itlb.ways;
    fi["itlb_latency"]=mmu_config.itlb.latency; fi["itlb_mshrs"]=mmu_config.itlb_mshrs;
    fi["itlb_ports"]=mmu_config.itlb_ports; fi["code_pages"]=code_pages.size();
    fi["peak_itlb_mshrs"]=m.peak_itlb_mshrs;
    fi["fetch_channel_entries"]=core_config.buffer;
    fi["final_itlb_mshrs"]=cpu.pim_backend->itlb_occupancy();
    fi["instruction_bytes"]="ideal after timed address translation";
    fi["permissions"]="instruction fetch uses the leaf read permission; the page model has no execute/NX bit";
    fi["request_unit"]="accepted O3 instruction-fetch packet; one packet may cover several instructions on a virtual cache line; DIB hits can skip fetch";
    fi["walk_attribution"]="walks count launches led by instruction fetch; stlb_cross_merges count joins in either I/D direction";
    fi["cpu_accounting"]="CPU-origin MMU accounting and Stage522 CPU L1 probes include instruction fetches and CPU data. mmu.l1_hits, mmu.demand_l1_misses and the first mmu_final_occupancy element cover only the data side.";
    fi["stlb_miss_path"]="instruction fetch proceeds to shared STLB MSHR; the data prefetch buffer is data-side only";
  }
  run.summary["mmu"]["walker_occupancy_sum"] = m.walker_occupancy_sum;
  const auto leaf_wait_report = [&](const mmu::Stats& prior) {
    const auto& a = m.leaf_wait;
    const auto& b = prior.leaf_wait;
    json out = {{"release_on_accept", mmu_config.pwc_leaf_wait_release},
      {"held_slot_cycles", m.walker_occupancy_sum - prior.walker_occupancy_sum},
      {"eligible_leaf_held_cycles", a.eligible_held - b.eligible_held},
      {"release_count", a.releases - b.releases}, {"release_completed", a.releases_completed - b.releases_completed},
      {"full_with_queue_cycles", m.walker_full_cycles - prior.walker_full_cycles},
      {"full_with_queue_and_held_leaf_cycles", a.queued_with_held_leaf - b.queued_with_held_leaf}};
    const char* names[] = {"dram", "l1d", "l2", "llc", "unattributed_or_fixed_backing", "legacy_timer_oracle"};
    for (unsigned i = 0; i < a.held.size(); ++i) {
      out["by_return_source"][names[i]] = {{"leaf_requests", a.leaf_returns[i] - b.leaf_returns[i]},
        {"leaf_held_cycles", a.held[i] - b.held[i]}, {"leaf_detached_cycles", a.detached[i] - b.detached[i]},
        {"upper_pending_cycles", a.upper[i] - b.upper[i]}};
    }
    return out;
  };
  run.summary["mmu"]["leaf_wait"] = leaf_wait_report({});
  const auto group_report = [&](const mmu::GroupStats& prior) {
    const auto& g = m.group;
    return json{{"tagged_matrix_requests",g.tagged-prior.tagged},{"tagged_l1_hits",g.hits-prior.hits},
      {"entries_allocated",g.allocations-prior.allocations},{"entries_freed",g.frees-prior.frees},
      {"members_admitted",g.admitted-prior.admitted},{"members_completed",g.completed-prior.completed},
      {"members_expanded",g.expanded-prior.expanded},{"lookup_blocked_cycles",g.lookup_blocked-prior.lookup_blocked},
      {"ordinary_entry_cycles",g.ordinary_entry_cycles-prior.ordinary_entry_cycles},
      {"group_entry_cycles",g.group_entry_cycles-prior.group_entry_cycles},{"member_cycles",g.member_cycles-prior.member_cycles},
      {"lookup_cycles",g.lookup_cycles-prior.lookup_cycles}};
  };
  if (mmu_config.l1_stride_compression) {
    run.summary["mmu"]["l1_stride_compression"] = group_report({});
    run.summary["mmu"]["l1_stride_peaks"] = {{"groups",m.group.peak_groups},
      {"members",m.group.peak_members},{"shared_lookup_refs",m.group.peak_lookups}};
  }
  run.summary["mmu"]["memory_line_merges"] = m.memory_line_merges;
  run.summary["mmu_resources"] = {{"l1_mshrs", mmu_config.l1_mshrs}, {"stlb_mshrs", mmu_config.stlb_mshrs},
    {"pending_queue", mmu_config.ptw_queue_entries}, {"walkers", mmu_config.walkers}, {"page_table_levels", mmu::page_table_levels}};
  if (mmu_config.ptw_mshr_size) {
    auto& resources = run.summary["mmu_resources"];
    resources["ptw_concurrent_walks"] = mmu_config.ptw_concurrent_walks;
    resources["ptw_mshr_size"] = mmu_config.ptw_mshr_size;
    run.summary["mmu"]["peak_ptw_mshrs"] = m.peak_ptw_mshrs;
    run.summary["mmu"]["ptw_mshr_blocked_cycles"] = m.ptw_mshr_blocked_cycles;
    run.summary["mmu"]["final_ptw_mshrs"] = cpu.pim_backend->ptw_mshr_occupancy();
  }
  if (config.pim_perfect_l1) run.summary["pim_perfect_l1_counterfactual"] = true;
  if (mmu_config.all_demand_l1_hit) run.summary["all_demand_l1_hit"] = true;
  if (config.pim_perfect_pwc) run.summary["pim_perfect_pwc_counterfactual"] = true;
  if (config.pim_leaf_pte_l1_hit) run.summary["pim_leaf_pte_l1_hit_counterfactual"] = true;
  if (config.pim_leaf_pte_l2_hit) run.summary["pim_leaf_pte_l2_hit_counterfactual"] = true;
  if (config.pim_leaf_pte_llc_hit) run.summary["pim_leaf_pte_llc_hit_counterfactual"] = true;
  if (config.memory_ordering != "legacy_conservative") {
    run.summary["memory_ordering"] = config.memory_ordering;
    run.summary["coherence_assumption"] = "ideal CPU/PIM visibility after CPU data completion; address-dependent ordering, not a cache-coherence or fence protocol";
  }
  const auto psc_json = [](const mmu::PscStats& value) {
    const auto rate = [&](u64 count) -> json {
      return value.queries ? json(static_cast<double>(count) / value.queries) : json(nullptr);
    };
    json levels = json::object(), deepest = json::object();
    std::vector<std::string> names{"pml4", "pdp", "pd"};
    if constexpr (mmu::page_table_levels == 5) names.insert(names.begin(), "pml5");
    u64 skipped = 0;
    for (unsigned i = 0; i < names.size(); ++i) skipped += (i+1) * value.deepest_hits[i];
    for (unsigned i = 0; i < names.size(); ++i) {
      levels[names[i]] = {{"queries", value.queries}, {"hits", value.level_hits[i]},
        {"misses", value.queries - value.level_hits[i]}, {"hit_rate", rate(value.level_hits[i])}};
      deepest[names[i]] = value.deepest_hits[i];
    }
    return json{{"queries", value.queries}, {"any_hits", value.queries - value.all_misses},
      {"any_hit_rate", rate(value.queries - value.all_misses)}, {"all_misses", value.all_misses},
      {"all_miss_rate", rate(value.all_misses)}, {"levels", levels}, {"deepest_hits", deepest},
      {"skipped_levels", skipped}};
  };
  run.summary["mmu"]["psc_hits"] = m.psc_hits;
  run.summary["mmu"]["psc"] = {
    {"schema", "psc-query-v1"},
    {"query_unit", (mmu::page_table_levels==4 ? "one actual walker launch; three parallel level probes" : "one actual walker launch; four parallel level probes")},
    {"origin_rule", "original request of walk leader; disjoint CPU/PIM/prefetch"},
    {"consumer_rule", "distinct completed walks with demand waiters; includes late merges and faults; CPU/PIM overlap"},
    {"all", psc_json(m.psc_all)},
    {"by_walk_origin", {{"cpu", psc_json(m.psc_by_origin[0])}, {"pim", psc_json(m.psc_by_origin[1])},
                       {"prefetch", psc_json(m.psc_by_origin[2])}}},
    {"by_demand_consumer", {{"cpu", psc_json(m.psc_by_demand_consumer[0])},
                           {"pim", psc_json(m.psc_by_demand_consumer[1])}}},
    {"shared_cpu_pim_walks", m.psc_shared_cpu_pim_walks}};
  const auto source_json = [&](const TranslationSourceStats& value) {
    const u64 dtlb_misses = value.completed - value.l1_hits;
    const u64 stlb_accesses = value.stlb_hits + value.stlb_misses;
    return json{{"requests", value.requests}, {"completed", value.completed},
      {"l1_dtlb_hits", value.l1_hits}, {"l1_dtlb_misses", dtlb_misses},
      {"l1_dtlb_miss_rate", value.completed ? static_cast<double>(dtlb_misses) / value.completed : 0.0},
      {"prefetch_buffer_hits", value.pb_hits}, {"stlb_hits", value.stlb_hits},
      {"stlb_misses", value.stlb_misses},
      {"stlb_miss_rate", stlb_accesses ? static_cast<double>(value.stlb_misses) / stlb_accesses : 0.0},
      {"service_cycles_sum", value.service_cycles_sum},
      {"service_cycles_avg", average(value.service_cycles_sum, value.completed)},
      {"service_cycles_max", value.service_cycles_max}};
  };
  const auto& critical = s.pim_critical;
  const auto& pim_isa = s.pim_isa;
  run.summary["translation_bottleneck"] = {
    {"cpu", source_json(s.cpu_translation)}, {"pim", source_json(s.pim_translation)},
    {"pim_matrix_base", {
      {"requests", s.pim_matrix_base_translation.requests},
      {"completed", s.pim_matrix_base_translation.completed},
      {"l1_dtlb_hits", s.pim_matrix_base_translation.l1_hits},
      {"l1_dtlb_misses", s.pim_matrix_base_translation.completed - s.pim_matrix_base_translation.l1_hits},
      {"l1_dtlb_miss_rate", s.pim_matrix_base_translation.completed ?
        static_cast<double>(s.pim_matrix_base_translation.completed - s.pim_matrix_base_translation.l1_hits) /
          s.pim_matrix_base_translation.completed : 0.0},
      {"prefetch_buffer_hits", s.pim_matrix_base_translation.pb_hits},
      {"stlb_hits", s.pim_matrix_base_translation.stlb_hits},
      {"stlb_misses", s.pim_matrix_base_translation.stlb_misses},
      {"stlb_miss_rate", s.pim_matrix_base_translation.stlb_hits + s.pim_matrix_base_translation.stlb_misses ?
        static_cast<double>(s.pim_matrix_base_translation.stlb_misses) /
          (s.pim_matrix_base_translation.stlb_hits + s.pim_matrix_base_translation.stlb_misses) : 0.0},
      {"service_cycles_sum", s.pim_matrix_base_translation.service_cycles_sum},
      {"service_cycles_avg", average(s.pim_matrix_base_translation.service_cycles_sum,
                                     s.pim_matrix_base_translation.completed)},
      {"service_cycles_p50", percentile(s.pim_matrix_base_translation.service_samples, 50)},
      {"service_cycles_p95", percentile(s.pim_matrix_base_translation.service_samples, 95)},
      {"service_cycles_max", s.pim_matrix_base_translation.service_cycles_max}
    }},
    {"cpu_instructions", s.cpu_instructions}, {"cpu_memory_instructions", s.cpu_memory_instructions},
    {"pim_instructions", s.pim_instructions},
    {"cpu_tq_entry_cycles", s.cpu_tq_entry_cycles}, {"pim_tq_entry_cycles", s.pim_tq_entry_cycles},
    {"pim_isa", {
      {"completed", pim_isa.completed},
      {"address_ready_to_complete_cycles_avg", average(pim_isa.address_to_complete_sum, pim_isa.completed)},
      {"address_ready_to_complete_cycles_p50", percentile(pim_isa.address_to_complete_samples, 50)},
      {"address_ready_to_complete_cycles_p95", percentile(pim_isa.address_to_complete_samples, 95)},
      {"address_ready_to_complete_cycles_max", pim_isa.address_to_complete_max},
      {"translations_done_to_issue_cycles_avg", average(pim_isa.translation_to_issue_sum, pim_isa.completed)},
      {"translations_done_to_issue_cycles_p50", percentile(pim_isa.translation_to_issue_samples, 50)},
      {"translations_done_to_issue_cycles_p95", percentile(pim_isa.translation_to_issue_samples, 95)},
      {"translations_done_to_issue_cycles_max", pim_isa.translation_to_issue_max},
      {"translations_done_to_complete_cycles_avg", average(pim_isa.translation_to_complete_sum, pim_isa.completed)},
      {"translations_done_to_complete_cycles_p50", percentile(pim_isa.translation_to_complete_samples, 50)},
      {"translations_done_to_complete_cycles_p95", percentile(pim_isa.translation_to_complete_samples, 95)},
      {"translations_done_to_complete_cycles_max", pim_isa.translation_to_complete_max}
    }},
    {"pim_critical_subaddress", {
      {"instructions", critical.instructions}, {"matrix", critical.matrix}, {"vector", critical.vector},
      {"matrix_base", critical.matrix_base}, {"matrix_base_unique", critical.matrix_base_unique},
      {"matrix_base_fraction", critical.instructions ?
        static_cast<double>(critical.matrix_base) / critical.instructions : 0.0},
      {"matrix_base_unique_fraction", critical.instructions ?
        static_cast<double>(critical.matrix_base_unique) / critical.instructions : 0.0},
      {"matrix_base_slowest_gap_cycles_avg", average(critical.matrix_base_slowest_gap_sum,
                                                     critical.matrix_base)},
      {"matrix_base_slowest_gap_cycles_max", critical.matrix_base_slowest_gap_max},
      {"matrix_column_counts", critical.matrix_columns},
      {"path_counts", critical.paths},
      {"submission_wait_cycles_avg", average(critical.submission_wait_sum, critical.instructions)},
      {"submission_wait_cycles_p50", percentile(critical.submission_wait_samples, 50)},
      {"submission_wait_cycles_p95", percentile(critical.submission_wait_samples, 95)},
      {"submission_wait_cycles_max", critical.submission_wait_max},
      {"service_cycles_avg", average(critical.service_sum, critical.instructions)},
      {"service_cycles_p50", percentile(critical.service_samples, 50)},
      {"service_cycles_p95", percentile(critical.service_samples, 95)},
      {"service_cycles_max", critical.service_max},
      {"all_translation_cycles_avg", average(critical.all_translation_sum, critical.instructions)},
      {"all_translation_cycles_p50", percentile(critical.all_translation_samples, 50)},
      {"all_translation_cycles_p95", percentile(critical.all_translation_samples, 95)},
      {"all_translation_cycles_max", critical.all_translation_max},
      {"slowest_only_tail_cycles_avg", average(critical.slowest_gap_sum, critical.instructions)},
      {"slowest_only_tail_cycles_p50", percentile(critical.slowest_gap_samples, 50)},
      {"slowest_only_tail_cycles_p95", percentile(critical.slowest_gap_samples, 95)},
      {"slowest_only_tail_cycles_max", critical.slowest_gap_max}
    }}
  };
  const auto& ps = cpu.pim_backend->prefetch_stats();
  const json empty_outcomes = {{"timely", 0}, {"late", 0}, {"redundant", 0}, {"fault", 0}, {"evicted", 0},
                              {"resident", 0}, {"cancelled", 0}, {"not_admitted", 0}};
  json outcomes = empty_outcomes;
  json outcomes_by_trigger = {{"cpu", outcomes}, {"pim", outcomes}};
  json outcomes_by_source = json::object();
  json outcomes_by_target_footprint = {{"cpu_trigger", empty_outcomes},
    {"pim_known_instruction_page", empty_outcomes}, {"pim_outside_instruction_page", empty_outcomes}};
  json issued_by_target_footprint = {{"cpu_trigger", 0}, {"pim_known_instruction_page", 0},
                                    {"pim_outside_instruction_page", 0}};
  const json empty_useful = {{"timely", 0}, {"late", 0}};
  json useful_by_consumer = {{"same_pim_instruction", empty_useful},
                            {"other_pim_instruction", empty_useful}, {"cpu", empty_useful}};
  std::vector<u64> candidate_queue_wait, timely_lead, late_remaining;
  for (const auto& a : cpu.pim_backend->prefetch_audit()) {
    require(outcomes.contains(a.outcome), "prefetch ticket was not drained/classified");
    outcomes[a.outcome] = outcomes[a.outcome].get<u64>() + 1;
    auto& source_outcomes = outcomes_by_trigger[a.trigger_pim ? "pim" : "cpu"];
    source_outcomes[a.outcome] = source_outcomes[a.outcome].get<u64>() + 1;
    if (!outcomes_by_source.contains(a.source)) outcomes_by_source[a.source] = empty_outcomes;
    outcomes_by_source[a.source][a.outcome] = outcomes_by_source[a.source][a.outcome].get<u64>() + 1;
    const std::string footprint = !a.trigger_pim ? "cpu_trigger" :
      (a.target_known_pim_page ? "pim_known_instruction_page" : "pim_outside_instruction_page");
    auto& footprint_outcomes = outcomes_by_target_footprint[footprint];
    footprint_outcomes[a.outcome] = footprint_outcomes[a.outcome].get<u64>() + 1;
    if (a.issued != NEVER) issued_by_target_footprint[footprint] = issued_by_target_footprint[footprint].get<u64>() + 1;
    if (a.outcome == "timely" || a.outcome == "late") {
      const auto count_consumer = [&](const std::string& key, bool consumed) {
        if (consumed) useful_by_consumer[key][a.outcome] = useful_by_consumer[key][a.outcome].get<u64>() + 1;
      };
      count_consumer("same_pim_instruction", a.first_use_same_pim_instruction);
      count_consumer("other_pim_instruction", a.first_use_other_pim_instruction);
      count_consumer("cpu", a.first_use_cpu);
    }
    if (a.issued != NEVER) candidate_queue_wait.push_back(a.issued - a.generated);
    if (a.outcome == "timely" && a.filled != NEVER && a.first_use != NEVER)
      timely_lead.push_back(a.first_use - a.filled);
    if (a.outcome == "late" && a.demand_arrived != NEVER && a.first_use != NEVER)
      late_remaining.push_back(a.first_use - a.demand_arrived);
    // MMU tick C executes in core begin_cycle(C+1). Demand observation occurs
    // afterwards at core finish_cycle, when the MMU counter already advanced.
    const auto core_stamp = [](u64 cycle) { return stamp(cycle == NEVER ? NEVER : cycle + 1); };
    const bool generated_in_mmu_tick = a.source == "adjacent_pte" || a.source == "sbfp" || a.source.rfind("atp_", 0) == 0;
    if (!summary_only) run.prefetch_events.push_back({{"ticket", a.ticket}, {"asid", a.asid}, {"pc", a.pc}, {"instruction", a.instruction},
      {"trigger_va", a.trigger_va}, {"va", a.va}, {"generated", a.generated + (generated_in_mmu_tick ? 1 : 0)}, {"issued", core_stamp(a.issued)},
      {"filled", core_stamp(a.filled)}, {"ready", core_stamp(a.ready)},
      {"demand_arrived", core_stamp(a.demand_arrived)}, {"first_use", core_stamp(a.first_use)},
      {"page_shift", a.shift}, {"trigger_source", a.trigger_pim ? "pim" : "cpu"}, {"source", a.source},
      {"target_known_pim_page", a.target_known_pim_page},
      {"first_use_same_pim_instruction", a.first_use_same_pim_instruction},
      {"first_use_other_pim_instruction", a.first_use_other_pim_instruction}, {"first_use_cpu", a.first_use_cpu},
      {"free_distance", a.free_distance}, {"target_occurrence", stamp(a.target_occurrence)},
      {"semantic_outcome", a.semantic_outcome}, {"outcome", a.outcome}});
  }
  const auto timely = outcomes["timely"].get<u64>(), late = outcomes["late"].get<u64>();
  const auto issued = ps.issued;
  const auto ratio = [](u64 numerator, u64 denominator) -> json {
    return denominator ? json(static_cast<double>(numerator) / denominator) : json(nullptr);
  };
  run.summary["prefetch"] = {{"policy", config.prefetch.policy}, {"candidates", ps.candidates}, {"duplicate", ps.duplicate},
    {"suppress_known_pim_pages", config.prefetch.suppress_known_pim_pages},
    {"known_demand_duplicate", ps.known_demand_duplicate},
    {"queue_dropped", ps.queue_dropped}, {"invalid", ps.invalid}, {"issued", ps.issued}, {"walk_requests", ps.walk_requests},
    {"adjacent_installs", ps.adjacent_installs}, {"peak_queue", ps.peak_queue}, {"peak_outstanding", ps.peak_outstanding},
    {"outcomes", outcomes}, {"outcomes_by_trigger", outcomes_by_trigger}, {"outcomes_by_source", outcomes_by_source},
    {"outcomes_by_target_footprint", outcomes_by_target_footprint},
    {"issued_by_target_footprint", issued_by_target_footprint}, {"useful_by_consumer", useful_by_consumer},
    {"atp", {{"tlb_misses", ps.atp_tlb_misses}, {"enabled", ps.atp_enabled}, {"disabled", ps.atp_disabled},
      {"selected", ps.atp_selected}, {"fpq_hits", ps.atp_fpq_hits}, {"component_candidates", ps.atp_component_candidates},
      {"final_enable_counter", ps.atp_enable_counter}, {"final_select1_counter", ps.atp_select1_counter},
      {"final_select2_counter", ps.atp_select2_counter}}},
    {"sbfp", {{"lines", ps.sbfp_lines}, {"free_considered", ps.sbfp_free_considered}, {"to_pq", ps.sbfp_to_pq},
      {"to_sampler", ps.sbfp_to_sampler}, {"installs", ps.sbfp_installs}, {"sampler_hits", ps.sbfp_sampler_hits},
      {"pq_hits", ps.sbfp_pq_hits}, {"decays", ps.sbfp_decays}, {"final_fdt", ps.sbfp_fdt}}},
    {"matrix_base", {{"observations", ps.base_observations}, {"raw_predictions", ps.base_raw_predictions},
      {"queued_predictions", ps.base_queued_predictions}, {"evaluated", ps.base_evaluated},
      {"correct", ps.base_correct}, {"wrong", ps.base_wrong}, {"timely", ps.base_timely},
      {"late", ps.base_late}, {"unresolved", ps.base_unresolved},
      {"address_accuracy", ratio(ps.base_correct, ps.base_evaluated)},
      {"semantic_timeliness", ratio(ps.base_timely, ps.base_correct)},
      {"admission_coverage", ratio(ps.base_queued_predictions, ps.base_raw_predictions)}}},
    {"strict_accuracy", ratio(timely, issued)}, {"useful_accuracy", ratio(timely + late, issued)},
    {"timeliness", ratio(timely, timely + late)},
    {"candidate_queue_wait_cycles_avg", average(candidate_queue_wait)},
    {"candidate_queue_wait_cycles_p50", percentile(candidate_queue_wait, 50)},
    {"candidate_queue_wait_cycles_p95", percentile(candidate_queue_wait, 95)},
    {"candidate_queue_wait_cycles_max", candidate_queue_wait.empty() ? 0 : *std::max_element(candidate_queue_wait.begin(), candidate_queue_wait.end())},
    {"timely_lead_cycles_avg", average(timely_lead)}, {"timely_lead_cycles_p50", percentile(timely_lead, 50)},
    {"timely_lead_cycles_p95", percentile(timely_lead, 95)},
    {"timely_lead_cycles_max", timely_lead.empty() ? 0 : *std::max_element(timely_lead.begin(), timely_lead.end())},
    {"late_remaining_cycles_avg", average(late_remaining)}, {"late_remaining_cycles_p50", percentile(late_remaining, 50)},
    {"late_remaining_cycles_p95", percentile(late_remaining, 95)},
    {"late_remaining_cycles_max", late_remaining.empty() ? 0 : *std::max_element(late_remaining.begin(), late_remaining.end())}};
  if (hierarchy) {
    const auto& hs = hierarchy->stats();
    const auto cache_json = [](const CacheTrafficStats& value) {
      return json{{"translation_hits", value.translation_hits}, {"translation_misses", value.translation_misses},
                  {"data_hits", value.data_hits}, {"data_misses", value.data_misses}, {"miss_merges", value.miss_merges},
                  {"total_miss_latency", value.total_miss_latency}};
    };
    const auto ds = hierarchy->dram_stats();
    run.summary["memory_hierarchy"] = {
      {"pte_issued", hs.pte_issued}, {"pte_completed", hs.pte_completed}, {"pte_rejected", hs.pte_rejected},
      {"pte_latency_sum", hs.pte_latency_sum}, {"pte_latency_avg", average(hs.pte_latency_sum, hs.pte_completed)},
      {"pte_latency_p50", percentile(hs.pte_latency_samples, 50)},
      {"pte_latency_p95", percentile(hs.pte_latency_samples, 95)}, {"pte_latency_max", hs.pte_latency_max},
      {"data_issued", hs.data_issued}, {"data_completed", hs.data_completed}, {"data_rejected", hs.data_rejected},
      {"data_merges", hs.data_merges}, {"data_latency_sum", hs.data_latency_sum},
      {"data_latency_avg", average(hs.data_latency_sum, hs.data_completed)},
      {"data_latency_p50", percentile(hs.data_latency_samples, 50)},
      {"data_latency_p95", percentile(hs.data_latency_samples, 95)}, {"data_latency_max", hs.data_latency_max},
      {"l1d", cache_json(hierarchy->l1d_stats())}, {"l2", cache_json(hierarchy->l2_stats())}, {"llc", cache_json(hierarchy->llc_stats())},
      {"dram", {{"read_row_hits", ds.read_row_hits}, {"read_row_misses", ds.read_row_misses},
                  {"write_row_hits", ds.write_row_hits}, {"write_row_misses", ds.write_row_misses},
                  {"congested_cycles", ds.congested_cycles}, {"congested_events", ds.congested_events},
                  {"write_queue_full", ds.write_queue_full}}}
    };
  }
  if (config.prefetch.scope != "all") run.summary["prefetch"]["scope"] = config.prefetch.scope;
  run.summary["rootcause"] = stage518::rootcause(m.rootcause);
  if (config.stage522_diagnostics) {
    run.summary["stage522"] = {
      {"pim_address_mode", config.pim_address_mode}, {"pim_perfect_stlb", config.pim_perfect_stlb},
      {"pim_all_pte_hit", config.pim_all_pte_hit}, {"pim_all_pte_hit_latency", config.pim_all_pte_hit_latency},
      {"full_ordering_footprint_ranges", s.stage522_ordering_ranges},
      {"ordering_footprint", config.pim_address_mode == "full_pages" ? "all operand bytes derive PA from timed page responses; per-instruction 4KiB mapping reuse" : "full operands retained with static functional PA mapping for ordering only; no hidden TLB requests"},
      {"mshr_waits", stage522::waits(m)},
      {"translation_blocked_rob_head_cycles_cpu_pim", translation_head_cycles},
      {"prefetch_by_operand_role", stage522::prefetch_roles(cpu.pim_backend->prefetch_audit())}};
  }
  if (config.stage524_diagnostics && hierarchy) {
    run.summary["stage524"] = stage524::metrics(config, hierarchy->stats(),
      {hierarchy->l1d_stats(), hierarchy->l2_stats(), hierarchy->llc_stats()});
  }
  if (measurement_begin != NEVER) {
    const auto map_delta = [](const std::map<std::string, u64>& after, const std::map<std::string, u64>& before) {
      auto result = after;
      for (const auto& [key, value] : before) result[key] -= value;
      return result;
    };
    const auto samples = [](const auto& all, const auto& warm) { return stage511::samples(all, warm); };
    const auto psc_delta = [&](const mmu::PscStats& a, const mmu::PscStats& b) {
      auto d = a; d.queries -= b.queries; d.all_misses -= b.all_misses;
      for (unsigned i = 0; i < mmu::psc_levels; ++i) { d.level_hits[i] -= b.level_hits[i]; d.deepest_hits[i] -= b.deepest_hits[i]; }
      return psc_json(d);
    };
    const auto translation_delta = [&](const auto& a, const auto& b) {
      TranslationSourceStats d;
      d.requests = a.requests - b.requests; d.completed = a.completed - b.completed;
      d.l1_hits = a.l1_hits - b.l1_hits; d.pb_hits = a.pb_hits - b.pb_hits;
      d.stlb_hits = a.stlb_hits - b.stlb_hits; d.stlb_misses = a.stlb_misses - b.stlb_misses;
      d.service_cycles_sum = a.service_cycles_sum - b.service_cycles_sum;
      auto result = source_json(d);
      result.erase("service_cycles_max"); // Whole-run maxima cannot be differenced.
      return result;
    };
    json measured = {{"policy", "drained boundary; cache/TLB/PSC/predictor state retained"},
      {"warmup_instructions", measurement_begin}, {"warmup_cycles", measurement_tick},
      {"instructions", fed - measurement_begin}, {"retired", static_cast<u64>(cpu.num_retired) - measurement_begin},
      {"cycles", ticks - measurement_tick}, {"cycle_partition", map_delta(partition, warm_partition)},
      {"cpu_instructions", s.cpu_instructions - warm_stats.cpu_instructions},
      {"cpu_memory_instructions", s.cpu_memory_instructions - warm_stats.cpu_memory_instructions},
      {"pim_instructions", s.pim_instructions - warm_stats.pim_instructions},
      {"translation_requests", s.translation_requests - warm_stats.translation_requests},
      {"translation_responses", s.translation_responses - warm_stats.translation_responses},
      {"data_requests", s.data_requests - warm_stats.data_requests},
      {"data_responses", s.data_responses - warm_stats.data_responses},
      {"data_port_rejections", s.data_port_rejections - warm_stats.data_port_rejections},
      {"dtlb_ingress_block_cycles", s.dtlb_ingress_block_cycles - warm_stats.dtlb_ingress_block_cycles},
      {"dtlb_request_slots", s.dtlb_request_slots - warm_stats.dtlb_request_slots},
      {"cpu_tq_entry_cycles", map_delta(s.cpu_tq_entry_cycles, warm_stats.cpu_tq_entry_cycles)},
      {"pim_tq_entry_cycles", map_delta(s.pim_tq_entry_cycles, warm_stats.pim_tq_entry_cycles)},
      {"translation", {{"cpu", translation_delta(s.cpu_translation, warm_stats.cpu_translation)},
                        {"pim", translation_delta(s.pim_translation, warm_stats.pim_translation)}}},
      {"pim_matrix_base_translation", translation_delta(s.pim_matrix_base_translation, warm_stats.pim_matrix_base_translation)},
      {"pim_isa", {
        {"completed", s.pim_isa.completed - warm_stats.pim_isa.completed},
        {"address_ready_to_complete_cycles", samples(s.pim_isa.address_to_complete_samples, warm_stats.pim_isa.address_to_complete_samples)},
        {"translations_done_to_issue_cycles", samples(s.pim_isa.translation_to_issue_samples, warm_stats.pim_isa.translation_to_issue_samples)},
        {"translations_done_to_complete_cycles", samples(s.pim_isa.translation_to_complete_samples, warm_stats.pim_isa.translation_to_complete_samples)}}},
      {"pim_critical_subaddress", {
        {"instructions", s.pim_critical.instructions - warm_stats.pim_critical.instructions},
        {"path_counts", map_delta(s.pim_critical.paths, warm_stats.pim_critical.paths)},
        {"submission_wait_cycles", samples(s.pim_critical.submission_wait_samples, warm_stats.pim_critical.submission_wait_samples)},
        {"service_cycles", samples(s.pim_critical.service_samples, warm_stats.pim_critical.service_samples)},
        {"all_translation_cycles", samples(s.pim_critical.all_translation_samples, warm_stats.pim_critical.all_translation_samples)},
        {"slowest_only_tail_cycles", samples(s.pim_critical.slowest_gap_samples, warm_stats.pim_critical.slowest_gap_samples)}}},
      {"amx_opcode_issues", map_delta(s.amx_opcode_issues, warm_stats.amx_opcode_issues)},
      {"amx_resource_blocked_cycles", s.amx_resource_blocked_cycles - warm_stats.amx_resource_blocked_cycles},
      {"mmu", {
        {"walks", m.walks - warm_mmu.walks}, {"pte_references", m.pte_references - warm_mmu.pte_references},
        {"pim_perfect_pwc_walks", m.pim_perfect_pwc_walks - warm_mmu.pim_perfect_pwc_walks},
        {"pim_leaf_pte_l1_hits", m.pim_leaf_pte_l1_hits - warm_mmu.pim_leaf_pte_l1_hits},
        {"pim_leaf_pte_l2_hits", m.pim_leaf_pte_l2_hits - warm_mmu.pim_leaf_pte_l2_hits},
        {"pim_leaf_pte_llc_hits", m.pim_leaf_pte_llc_hits - warm_mmu.pim_leaf_pte_llc_hits},
        {"demand_walks", m.demand_walks - warm_mmu.demand_walks},
        {"prefetch_walks", m.prefetch_walks - warm_mmu.prefetch_walks},
        {"demand_pte_references", m.demand_pte_references - warm_mmu.demand_pte_references},
        {"prefetch_pte_references", m.prefetch_pte_references - warm_mmu.prefetch_pte_references},
        {"late_prefetch_merges", m.late_prefetch_merges - warm_mmu.late_prefetch_merges},
        {"memory_transactions", m.memory_transactions - warm_mmu.memory_transactions},
        {"memory_latency_sum", m.memory_latency_sum - warm_mmu.memory_latency_sum},
        {"request_merges", m.request_merges - warm_mmu.request_merges},
        {"l1_mshr_full_cycles", m.l1_full_cycles - warm_mmu.l1_full_cycles},
        {"stlb_mshr_full_cycles", m.stlb_full_cycles - warm_mmu.stlb_full_cycles},
        {"memory_port_rejections", m.memory_port_rejections - warm_mmu.memory_port_rejections},
        {"pte_memory_full_cycles", m.memory_full_cycles - warm_mmu.memory_full_cycles},
        {"ptw_queue_full_cycles", m.ptw_queue_full_cycles - warm_mmu.ptw_queue_full_cycles},
        {"walker_busy_cycles", m.walker_busy_cycles - warm_mmu.walker_busy_cycles},
        {"walker_saturated_cycles", m.walker_saturated_cycles - warm_mmu.walker_saturated_cycles},
        {"ptw_admission_wait_cycles", samples(m.ptw_admission_wait_samples, warm_mmu.ptw_admission_wait_samples)},
        {"ptw_queue_wait_cycles", samples(m.ptw_queue_wait_samples, warm_mmu.ptw_queue_wait_samples)},
        {"walk_service_cycles", samples(m.walk_service_samples, warm_mmu.walk_service_samples)},
        {"psc", {{"all", psc_delta(m.psc_all, warm_mmu.psc_all)},
          {"shared_cpu_pim_walks", m.psc_shared_cpu_pim_walks - warm_mmu.psc_shared_cpu_pim_walks},
          {"by_walk_origin", {{"cpu", psc_delta(m.psc_by_origin[0], warm_mmu.psc_by_origin[0])},
                               {"pim", psc_delta(m.psc_by_origin[1], warm_mmu.psc_by_origin[1])},
                               {"prefetch", psc_delta(m.psc_by_origin[2], warm_mmu.psc_by_origin[2])}}},
          {"by_demand_consumer", {{"cpu", psc_delta(m.psc_by_demand_consumer[0], warm_mmu.psc_by_demand_consumer[0])},
                                   {"pim", psc_delta(m.psc_by_demand_consumer[1], warm_mmu.psc_by_demand_consumer[1])}}}}}}}};
    if (hierarchy) {
      const auto& hs = hierarchy->stats();
      auto cache_delta = [](const CacheTrafficStats& a, const CacheTrafficStats& b) {
        return json{{"translation_hits", a.translation_hits - b.translation_hits},
          {"translation_misses", a.translation_misses - b.translation_misses},
          {"data_hits", a.data_hits - b.data_hits}, {"data_misses", a.data_misses - b.data_misses},
          {"miss_merges", a.miss_merges - b.miss_merges}};
      };
      const auto ds = hierarchy->dram_stats();
      measured["memory_hierarchy"] = {
        {"pte_latency_cycles", samples(hs.pte_latency_samples, warm_hierarchy.pte_latency_samples)},
        {"data_latency_cycles", samples(hs.data_latency_samples, warm_hierarchy.data_latency_samples)},
        {"l1d", cache_delta(hierarchy->l1d_stats(), warm_caches[0])},
        {"l2", cache_delta(hierarchy->l2_stats(), warm_caches[1])},
        {"llc", cache_delta(hierarchy->llc_stats(), warm_caches[2])},
        {"dram_read_row_hits", ds.read_row_hits - warm_dram.read_row_hits},
        {"dram_read_row_misses", ds.read_row_misses - warm_dram.read_row_misses}};
    }
    measured["prefetch"] = stage511::prefetch_cohort(cpu.pim_backend->prefetch_audit(), measurement_begin, measurement_tick);
    measured["prefetch"]["policy"] = config.prefetch.policy;
    measured["prefetch"]["suppress_known_pim_pages"] = config.prefetch.suppress_known_pim_pages;
    if (config.prefetch.scope != "all") measured["prefetch"]["scope"] = config.prefetch.scope;
    measured["prefetch"]["event_counters"] = stage511::prefetch_delta(ps, warm_prefetch);
    if (config.prefetch.policy == "perfect_pim_sequence") {
      auto depths = ps.exact_batches_at_depth;
      for (std::size_t i = 0; i < depths.size(); ++i)
        depths[i] -= warm_prefetch.exact_batches_at_depth[i];
      measured["prefetch"]["perfect_pim_sequence"] = {
        {"timing", config.prefetch.exact_timing}, {"depth", config.prefetch.distance},
        {"confirmed_demand", ps.exact_confirmed - warm_prefetch.exact_confirmed},
        {"completed", ps.exact_completed - warm_prefetch.exact_completed},
        {"faults", ps.exact_faults - warm_prefetch.exact_faults},
        {"queue_cancelled", ps.exact_cancelled - warm_prefetch.exact_cancelled},
        {"batches_at_depth_8_16_24", depths}};
      if (config.prefetch.exact_timing == "cross") {
        auto& cross = measured["prefetch"]["perfect_pim_sequence"];
        cross["dynamic_pim_distance"] = config.prefetch.cross_distance;
        cross["same_loop_next_pc"] = config.prefetch.cross_loop_only;
        cross["target_selection"] = config.prefetch.cross_disjoint ? "distinct_disjoint_matrix_pages" : "dynamic_offset";
        cross["anchor_count"] = ps.cross_batches - warm_prefetch.cross_batches;
        cross["trigger"] = "after_last_demand_translation_submit";
        cross["demand_groups_triggered"] = s.cross_demand_groups - warm_stats.cross_demand_groups;
        cross["current_instruction_page_skips"] = s.cross_same_page_skips - warm_stats.cross_same_page_skips;
        cross["submitted_target_page_skips"] = s.cross_submitted_target_skips - warm_stats.cross_submitted_target_skips;
        cross["repeated_target_page_skips"] = s.cross_repeated_target_skips - warm_stats.cross_repeated_target_skips;
        cross["already_covered_pages"] = ps.cross_resident_skips - warm_prefetch.cross_resident_skips;
        cross["pb_hits_ready_by_demand"] = ps.cross_pb_before_demand - warm_prefetch.cross_pb_before_demand;
        cross["pb_hits_filled_after_submit"] = ps.cross_pb_after_submit - warm_prefetch.cross_pb_after_submit;
      }
      require(ps.candidates == ps.exact_confirmed && ps.invalid == 0 && ps.exact_faults == 0,
              "perfect PIM sequence candidate did not match actual later demand");
      require(ps.issued == ps.exact_completed &&
              ps.candidates == ps.issued + ps.duplicate + ps.queue_dropped + ps.exact_cancelled,
              "perfect PIM sequence queue accounting did not drain");
    }
    if (config.prefetch.policy == "ideal_pim_pb")
      measured["prefetch"]["ideal_pim_pb"] = {
        {"fills", ps.ideal_pb_fills - warm_prefetch.ideal_pb_fills},
        {"fill_blocked", ps.ideal_pb_fill_blocked - warm_prefetch.ideal_pb_fill_blocked}};
    measured["rootcause"] = stage518::rootcause(m.rootcause, warm_mmu.rootcause);
    if (config.stage522_diagnostics) {
      measured["stage522"] = {{"mshr_waits", stage522::waits(m, warm_mmu)},
        {"full_ordering_footprint_ranges", s.stage522_ordering_ranges - warm_stats.stage522_ordering_ranges},
        {"translation_blocked_rob_head_cycles_cpu_pim", {
          translation_head_cycles[0] - warm_translation_head_cycles[0],
          translation_head_cycles[1] - warm_translation_head_cycles[1]}},
        {"prefetch_by_operand_role", stage522::prefetch_roles(cpu.pim_backend->prefetch_audit(), measurement_begin)}};
    }
    if (config.stage524_diagnostics && hierarchy) {
      measured["stage524"] = stage524::metrics(config, hierarchy->stats(),
        {hierarchy->l1d_stats(), hierarchy->l2_stats(), hierarchy->llc_stats()}, warm_hierarchy, warm_caches);
    }
    if (config.split_pim()) measured["translation_accounting"] = accounting::report(
        m.accounting, warm_mmu.accounting, static_cast<u64>(cpu.num_retired) - measurement_begin);
    measured["neighborhood"] = neighborhood_json(cpu.pim_backend->neighborhood_stats(), warm_neighborhood);
    measured["mmu"]["walker_occupancy_sum"] = m.walker_occupancy_sum - warm_mmu.walker_occupancy_sum;
    measured["mmu"]["leaf_wait"] = leaf_wait_report(warm_mmu);
    if (mmu_config.ptw_mshr_size)
      measured["mmu"]["ptw_mshr_blocked_cycles"] = m.ptw_mshr_blocked_cycles - warm_mmu.ptw_mshr_blocked_cycles;
    if (mmu_config.l1_stride_compression)
      measured["mmu"]["l1_stride_compression"] = group_report(warm_mmu.group);
    measured["mmu"]["memory_line_merges"] = m.memory_line_merges - warm_mmu.memory_line_merges;
    if(mmu_config.model_itlb) measured["instruction_translation"]=ifetch_counts(m,warm_mmu);
    run.summary["measurement"] = std::move(measured);
    run.summary["amx_opcode_issues"] = s.amx_opcode_issues;
    run.summary["amx_timing"] = json::object();
    for (const auto& [opcode, timing] : config.amx_timing)
      run.summary["amx_timing"][opcode] = {{"latency", timing.latency}, {"initiation_interval", timing.initiation_interval}, {"unit", timing.unit}};
  }
  if (config.split_pim()) run.summary["translation_accounting"] = accounting::report(m.accounting, {}, cpu.num_retired);
  if (!layout_metadata.is_null()) run.summary["physical_layout"] = layout_metadata;
  if (config.bounded()) {
    const auto& s = cpu.pim_backend->bounded_stats();
    const auto cfg = bounded::configuration(config.bounded_backend);
    run.summary["bounded_backend"] = {
      {"schema", config.split_pim() ? "stage534-bounded-pim-v2" : "stage533-bounded-pim-v1"}, {"cpu_clock_ps", 500}, {"config", cfg},
      {"config_sha256", layout_sha256(cfg.dump())},
      {"route", "matrix_base_PA -> native_DRAM_channel_and_bankgroup -> fixed_group; no free-group selection"},
      {"model_scope", "fixed data preparation + nonoverlapping compute; independent abstract return lanes; CPU merge"},
      {"pim_data_pte_contention_modeled", false}, {"pim_row_buffer_or_vector_reuse_modeled", false},
      {"return_lanes_share_cpu_dram_bus", false}, {"full_tile_result_bytes_including_tails", 128},
      {"counters", bounded::counters(s, {}, config.split_pim())},
      {"measurement_counters", bounded::counters(s, warm_bounded, config.split_pim())},
      {"whole_run_peaks", {{"inflight", s.peak_inflight}, {"queued", s.peak_queued},
                           {"results", s.peak_results}, {"computing", s.peak_computing}}},
      {"wait_semantics", "stage sums are per completed instruction, not a global cycle partition; blocked-cycle counters may overlap"}};
    if (config.split_pim()) {
      const auto& ps = cpu.pim_backend->stats();
      auto& out = run.summary["bounded_backend"];
      out["model_scope"] = "finite compute pipeline; independent partial product; accumulator-gated CPU addition; abstract data and return paths";
      out["product_slots"] = {{"capacity", config.inflight}, {"reservation", "in-order dispatch through final completion; each instruction owns 128 B"},
        {"peak_reserved", ps.peak_product_reservations}, {"capacity_block_cycles", ps.product_capacity_block_cycles}};
      out["merge_wait_partition"] = "accumulator_wait + merge_resource_wait = merge_wait; do not add both children and parent";
      out["accumulator_notification"] = "core readiness observed after backend tick; newly ready additions may start on the next cycle";
    }
  }
  return run;
}
} // namespace

Run simulate(Workload w, Config config, mmu::Config mmu_config, CoreConfig core_config, MemoryConfig memory_config) {
  auto instructions = std::make_shared<std::vector<ooo_model_instr>>(std::move(w.instructions));
  CodePages code;
  if(mmu_config.model_itlb) for(const auto& i:*instructions)
    code.emplace(i.pim_record->asid,i.ip.to<u64>()&~u64{4095});
  auto cursor = std::make_shared<std::size_t>(0);
  auto source = [instructions, cursor]() mutable -> std::optional<ooo_model_instr> {
    if (*cursor == instructions->size()) return std::nullopt;
    return std::move(instructions->at((*cursor)++));
  };
  return simulate_source(std::move(w.mappings), source, config, mmu_config, core_config, memory_config,
                         false, 10000000,NEVER,code);
}

#include "stage537_parametric.inc"

class CrossPimSequence {
public:
  CrossPimSequence(unsigned distance, bool loop_only, u64 warm, bool disjoint)
      : distance_(distance), loop_only_(loop_only), warm_(warm), disjoint_(disjoint) {
    const char* path = std::getenv("PIM_CROSS_HINTS");
    require(path && *path, "cross-instruction oracle requires PIM_CROSS_HINTS");
    input_.open(path);
    require(input_.is_open(), "cannot open cross-instruction oracle hints");
    if (disjoint_) {
      const char* targets = std::getenv("PIM_DISJOINT_HINTS");
      require(targets && *targets, "disjoint oracle requires PIM_DISJOINT_HINTS");
      targets_.open(targets);
      require(targets_.is_open(), "cannot open disjoint oracle targets");
    }
    refill();
  }

  void attach(Record& record) {
    if (record.kind != Kind::Pim) return;
    require(!rows_.empty(), "cross-instruction oracle ended before PIM demand");
    const auto& current = rows_.front();
    require(current.id == record.id && current.pc == record.pc && current.asid == record.asid &&
            current.matrix == record.matrix && current.vector == record.vector &&
            current.stride == record.stride && current.rows == record.valid_m &&
            current.columns == record.valid_k && !record.matrix_row_major,
            "cross-instruction oracle hint does not match actual PIM record");
    if (disjoint_) {
      u64 anchor = 0;
      CrossPimHint future{};
      require(bool(targets_ >> anchor >> future.id) && anchor == current.id,
              "disjoint oracle target row does not match current PIM record");
      if (future.id) {
        read_shape(targets_, future);
        require(future.id > current.id && future.asid == current.asid &&
                (future.id <= warm_) == (current.id <= warm_),
                "disjoint oracle target must be younger and in same ASID and phase");
        record.cross_hint = future;
      }
    } else if (rows_.size() > distance_) {
      const auto& future = rows_[distance_];
      const bool same_loop_next_pc = future.pc != current.pc && future.vector == current.vector &&
        future.stride == current.stride && future.rows == current.rows &&
        future.matrix > current.matrix && future.matrix - current.matrix == 32 * current.stride;
      if (future.asid == current.asid && (future.id <= warm_) == (current.id <= warm_) &&
          (!loop_only_ || same_loop_next_pc))
        record.cross_hint = future;
    }
    rows_.pop_front();
    refill();
  }

  void verify_drained() {
    require(rows_.empty() && input_.eof(), "unused cross-instruction oracle hints");
    if (disjoint_)
      require((targets_ >> std::ws).eof(), "unused disjoint oracle targets");
  }

private:
  static void read_shape(std::istream& input, CrossPimHint& row) {
    require(bool(input >> row.pc >> row.asid >> row.matrix >> row.vector >> row.stride >>
                 row.rows >> row.columns), "truncated cross-instruction oracle row");
  }

  void refill() {
    while (rows_.size() <= (disjoint_ ? 0u : distance_)) {
      CrossPimHint row{};
      if (!(input_ >> row.id)) {
        require(input_.eof(), "invalid cross-instruction oracle sequence ID");
        break;
      }
      read_shape(input_, row);
      require(row.id > last_id_, "cross-instruction oracle IDs must be ordered");
      last_id_ = row.id;
      rows_.push_back(row);
    }
  }

  std::ifstream input_;
  std::ifstream targets_;
  std::deque<CrossPimHint> rows_;
  unsigned distance_;
  bool loop_only_;
  u64 warm_;
  bool disjoint_;
  u64 last_id_ = 0;
};

Run simulate_trace(const std::string& path, Config config, mmu::Config mmu_config,
                   CoreConfig core_config, MemoryConfig memory_config,
                   bool summary_only, u64 max_cycles, unsigned measured_decode_tokens) {
  auto input = std::make_shared<TraceLines>(path);
  std::string line;
  require(input->getline(line), "empty trace");
  const auto header = json::parse(line);
  const bool wide = header.at("schema") == "pim-mixed-trace-v10" || header.at("schema") == "pim-mixed-trace-v12";
  require(header.at("event") == "TRACE_HEADER" && (wide || header.at("schema") == "pim-mixed-trace-v9"),
          "expected v9/v10 mixed trace header");
  // Host-only bounded source: stop at a validated, closed decode window.
  // Zero leaves the existing full-trace path and JSON byte-for-byte unchanged.
  u64 instruction_limit = header.value("host_instruction_limit", NEVER);
  const bool host_bounded = instruction_limit != NEVER;
  if (host_bounded) require(wide && measured_decode_tokens == 0 &&
    instruction_limit > header.at("measurement_begin_event_seq").get<u64>(),
    "invalid host sampling limit");
  json selected_windows = wide ? header.at("decode_windows") : json::array();
  unsigned warmup_tokens = 0;
  if (measured_decode_tokens) {
    require(wide && selected_windows.is_array() && !selected_windows.empty(), "decode prefix requires window metadata");
    unsigned measured = 0; u64 previous_end = 0; bool started_measurement = false;
    json prefix = json::array();
    for (const auto& window : selected_windows) {
      require(window.at("decode_index").get<unsigned>() == prefix.size(), "non-contiguous decode windows");
      const auto begin = window.at("begin_event_seq").get<u64>();
      const auto end = window.at("end_event_seq").get<u64>();
      require(begin >= previous_end && end > begin, "invalid decode window interval");
      const auto phase = window.at("phase").get<std::string>();
      if (phase == "warmup") {
        require(!started_measurement, "warmup after measurement"); ++warmup_tokens;
        require(end <= header.at("measurement_begin_event_seq").get<u64>(), "warmup overlaps measurement");
      } else {
        require(phase == "measured" && warmup_tokens > 0, "invalid decode phase or absent warmup");
        require(begin >= header.at("measurement_begin_event_seq").get<u64>(), "measured window before boundary");
        started_measurement = true; ++measured;
      }
      prefix.push_back(window); previous_end = end;
      if (measured == measured_decode_tokens) { instruction_limit = end; break; }
    }
    require(instruction_limit != NEVER, "requested measured decode windows unavailable");
    selected_windows = std::move(prefix);
  }
  require(input->getline(line), "mixed trace lacks VM map");
  const auto map = json::parse(line);
  const bool native_layout = memory_config.layout.policy == "champsim";
  std::vector<mmu::Entry> mappings; append_mappings(mappings, map, native_layout);
  const auto code=mmu_config.model_itlb ? trace_code_pages(path,header,instruction_limit) : CodePages{};
  auto event_seq = std::make_shared<u64>(0);
  auto pending = std::make_shared<std::optional<json>>();
  auto read_direct = [input]() -> std::optional<json> {
    std::string record;
    while (input->getline(record)) if (!record.empty()) return json::parse(record);
    return std::nullopt;
  };
  std::function<std::optional<json>()> read_json = read_direct;
  // JSON mode is retained as an explicit control. Typed mode destroys the
  // transient JSON tree on its producing thread instead of transferring it.
  const bool background_enabled = host_flag("PIM_HOST_ASYNC_TRACE");
  const bool typed_background = host_flag("PIM_HOST_TYPED_TRACE");
  if (background_enabled && !typed_background) {
    auto background = std::make_shared<HostAsync<json>>(read_direct);
    read_json = [background] { return background->next(); };
  }
  *pending = read_json();
  std::shared_ptr<CrossPimSequence> cross;
  if (config.prefetch.policy == "perfect_pim_sequence" && config.prefetch.exact_timing == "cross")
    cross = std::make_shared<CrossPimSequence>(config.prefetch.cross_distance, config.prefetch.cross_loop_only,
                                              header.at("measurement_begin_event_seq").get<u64>(),
                                              config.prefetch.cross_disjoint);
  auto source = [event_seq, pending, read_json, wide, instruction_limit, cross]() mutable -> std::optional<ooo_model_instr> {
    if (*event_seq == instruction_limit) return std::nullopt;
    if (!*pending) return std::nullopt;
    json current = std::move(**pending);
    *pending = read_json();
    auto result = trace_instruction(current, *event_seq, true, wide);
    if (cross) cross->attach(*result.pim_record);
    if (result.is_branch && result.branch_taken && *pending)
      result.branch_target = champsim::address{(**pending).at("pc").get<u64>()};
    ++*event_seq;
    return result;
  };
  std::function<std::optional<ooo_model_instr>()> instruction_source = source;
  if (background_enabled && typed_background) {
    // The closure above only constructs trace records, checks the sequence and
    // resolves the same one-record branch lookahead. No model state is touched.
    auto background = std::make_shared<HostAsync<ooo_model_instr>>(std::move(source));
    instruction_source = [background] { return background->next(); };
  }
  auto run = simulate_source(std::move(mappings), instruction_source, config, mmu_config, core_config,
                            memory_config, summary_only, max_cycles,
                            wide ? header.at("measurement_begin_event_seq").get<u64>() : NEVER,code);
  if (cross) cross->verify_drained();
  if (measured_decode_tokens) {
    require(*event_seq == instruction_limit, "trace ended before requested complete decode window");
    require(run.summary.at("retired").get<u64>() == instruction_limit, "decode prefix retirement mismatch");
    run.summary["host_decode_prefix"] = {{"warmup_tokens", warmup_tokens}, {"measured_tokens", measured_decode_tokens},
      {"exclusive_end_event_seq", instruction_limit}, {"stop_kind", "closed_decode_window_then_full_drain"},
      {"original_vm_map_retained", !native_layout}, {"original_branch_lookahead_retained", true}};
  }
  if (host_bounded) {
    require(*event_seq == instruction_limit && run.summary.at("retired").get<u64>() == instruction_limit,
            "stream ended before its declared instruction limit");
    run.summary["host_sample_limit"] = instruction_limit;
  }
  if (wide) run.summary["decode_windows"] = selected_windows;
  return run;
}
json serialize(const Run& run) {
  json out = {{"summary", run.summary}, {"instructions", json::array()}, {"prefetch_events", run.prefetch_events}};
  for (const auto& record : run.records) {
    const auto& r = *record;
    json j = {{"id", r.id}, {"pc", r.pc}, {"kind", static_cast<unsigned>(r.kind)},
      {"dispatched", stamp(r.dispatched)}, {"renamed", stamp(r.renamed)}, {"address_ready", stamp(r.address_ready)},
      {"data_ready", stamp(r.data_ready)}, {"translation_issue_start", stamp(r.translation_issue_start)},
      {"translation_issue_done", stamp(r.translation_issue_done)},
      {"translation_issue_span_cycles", r.translation_issue_done == NEVER ? json(nullptr) : json(r.translation_issue_done - r.translation_issue_start + 1)},
      {"translations_done", stamp(r.translations_done)}, {"ready_queued", stamp(r.ready_queued)},
      {"issued", stamp(r.issued)}, {"completed", stamp(r.completed)}, {"retired", stamp(r.retired)},
      {"physical_sources", r.physical_sources}, {"physical_destinations", r.physical_destinations}, {"source_producers", r.producers},
      {"translation_only_wait", r.translation_only_wait}, {"raw_only_wait", r.raw_only_wait}, {"joint_wait", r.joint_wait},
      {"engine", r.engine}, {"fault", r.fault}, {"addresses", json::array()}, {"data_accesses", json::array()}};
    if (!r.cpu_opcode.empty()) {
      j["cpu_opcode"] = r.cpu_opcode;
      if (r.amx_rows) j["amx"] = {{"rows", r.amx_rows}, {"col_bytes", r.amx_col_bytes},
        {"reduction_pairs", r.amx_reduction_pairs}};
    }
    if (r.bounded_ticket) j["bounded_backend"] = bounded::timeline(*r.bounded_ticket);
    for (const auto& a : r.addresses) j["addresses"].push_back({{"va", a.va}, {"pa", a.pa}, {"bytes", a.bytes},
      {"write", a.write}, {"submitted", stamp(a.submitted)}, {"submission_order", stamp(a.submission_order)}, {"completed", stamp(a.completed)},
      {"returned", a.returned}, {"fault", a.fault}, {"page_shift", a.page_shift}, {"path", a.path}});
    for (const auto& a : r.data_accesses) j["data_accesses"].push_back({{"token", a.token}, {"pa", a.pa}, {"bytes", a.bytes},
      {"write", a.write}, {"submitted", stamp(a.submitted)}, {"completed", stamp(a.completed)}});
    out["instructions"].push_back(std::move(j));
  }
  return out;
}
} // namespace pim::ooo

int main(int argc, char** argv) {
  using namespace pim::ooo;
  try {
    if (argc == 2 && std::string(argv[1]) == "--bounded-self-test") return bounded_self_test();
    if (argc == 2 && std::string(argv[1]) == "--layout-self-test") return layout_self_test();
    if (argc == 2 && std::string(argv[1]) == "--self-test") {
      const int legacy = self_test(), amx = amx_self_test(), wide = wide_trace_self_test(), oracle = oracle_self_test();
      return legacy || amx || wide || oracle;
    }
    if (argc != 5) throw std::invalid_argument("usage: pim_ooo PIPELINE_JSON MMU_CONFIG TRACE_JSONL OUTPUT_JSON | --self-test");
    std::ifstream cfgfile(argv[1]); const auto j = json::parse(cfgfile);
    Config c; CoreConfig core;
    if (j.contains("neighborhood")) {
      const auto& n = j.at("neighborhood");
      c.neighborhood.enabled = n.value("enabled", false);
      c.neighborhood.scan_width = n.value("scan_width", 1u);
      c.neighborhood.scan_latency = n.value("scan_latency", 1u);
    }
    const auto& p = j.at("pim");
    c.translation_queue = p.at("translation_queue"); c.ready_queue = p.at("ready_queue");
    c.data_ports = p.value("data_ports", 1u);
    c.inflight = p.at("inflight");
    c.execution_model = p.value("execution_model", std::string("legacy_fixed"));
    if (c.bounded()) {
      for (const auto* key : {"latency", "initiation_interval", "engines"})
        if (p.contains(key)) throw std::invalid_argument(std::string("legacy PIM field forbidden in bounded mode: ") + key);
      c.bounded_backend = bounded::parse(p.at("bounded_backend"), c.inflight, c.split_pim());
    } else {
      if (p.contains("bounded_backend")) throw std::invalid_argument("bounded_backend requires execution_model=bounded_v1");
      c.latency = p.at("latency"); c.initiation_interval = p.at("initiation_interval"); c.engines = p.at("engines");
    }
    c.cpu_memory_latency = p.at("cpu_memory_latency"); c.early_translation = p.at("early_translation"); c.ideal_translation = p.at("ideal_translation");
    c.perfect_l1 = p.value("perfect_l1", false);
    c.pim_perfect_l1 = p.value("pim_perfect_l1", false);
    c.pim_perfect_stlb = p.value("pim_perfect_stlb", false);
    c.tlb_oracle_normal_lookup = p.value("tlb_oracle_normal_lookup", false);
    c.stage524_diagnostics = p.value("stage524_diagnostics", false);
    c.pim_pte_cache_hit = p.value("pim_pte_cache_hit", std::string("none"));
    c.pim_address_mode = p.value("pim_address_mode", std::string("expanded"));
    c.stage522_diagnostics = p.value("stage522_diagnostics", false);
    c.pim_all_pte_hit = p.value("pim_all_pte_hit", std::string("none"));
    c.pim_all_pte_hit_latency = p.value("pim_all_pte_hit_latency", 4u);
    c.pim_perfect_pwc = p.value("pim_perfect_pwc", false);
    c.pim_leaf_pte_l1_hit = p.value("pim_leaf_pte_l1_hit", false);
    c.pim_leaf_pte_l2_hit = p.value("pim_leaf_pte_l2_hit", false);
    c.pim_leaf_pte_llc_hit = p.value("pim_leaf_pte_llc_hit", false);
    c.pim_leaf_pte_l1_hit_latency = p.value("pim_leaf_pte_l1_hit_latency", 4u);
    c.pim_leaf_pte_l2_hit_latency = p.value("pim_leaf_pte_l2_hit_latency", 14u);
    c.pim_leaf_pte_llc_hit_latency = p.value("pim_leaf_pte_llc_hit_latency", 40u);
    c.memory_ordering = p.value("memory_ordering", std::string("legacy_conservative"));
    if (j.contains("amx_timing")) for (const auto& [opcode, value] : j.at("amx_timing").items()) {
      c.amx_timing[opcode] = {value.at("latency").get<unsigned>(),
        value.at("initiation_interval").get<unsigned>(), value.at("unit").get<std::string>()};
    }
    if (j.contains("translation_prefetch")) {
      const auto& f = j.at("translation_prefetch");
      c.prefetch.policy = f.at("policy"); c.prefetch.distance = f.at("distance"); c.prefetch.queue = f.at("queue");
      c.prefetch.scope = f.value("scope", std::string("all"));
      c.prefetch.exact_timing = f.value("exact_timing", std::string("fixed"));
      c.prefetch.cross_distance = f.value("cross_distance", 1u);
      c.prefetch.cross_loop_only = f.value("cross_loop_only", false);
      c.prefetch.cross_disjoint = f.value("cross_disjoint", false);
      c.prefetch.outstanding = f.at("outstanding"); c.prefetch.issue_ports = f.at("issue_ports");
      c.prefetch.history = f.at("history"); c.prefetch.adjacent_latency = f.at("adjacent_latency");
      c.prefetch.fpq_entries = f.value("fpq_entries", c.prefetch.fpq_entries);
      c.prefetch.sampler_entries = f.value("sampler_entries", c.prefetch.sampler_entries);
      c.prefetch.fdt_threshold = f.value("fdt_threshold", c.prefetch.fdt_threshold);
      c.prefetch.atp_enable_init = f.value("atp_enable_init", c.prefetch.atp_enable_init);
      c.prefetch.atp_select1_init = f.value("atp_select1_init", c.prefetch.atp_select1_init);
      c.prefetch.atp_select2_init = f.value("atp_select2_init", c.prefetch.atp_select2_init);
      c.prefetch.suppress_known_pim_pages = f.value("suppress_known_pim_pages", c.prefetch.suppress_known_pim_pages);
    }
    const auto& q = j.at("core"); core.rob = q.at("rob"); core.registers = q.at("registers"); core.width = q.at("width");
    core.scheduler = q.at("scheduler"); core.buffer = q.at("buffer");
    MemoryConfig memory;
    if (j.contains("memory_hierarchy")) {
      const auto& h = j.at("memory_hierarchy"); memory.enabled = h.at("enabled");
      memory.pte_shared = h.value("pte_shared", true);
      const auto load_cache = [](const json& value, CacheLevelConfig& out) {
        out.sets = value.at("sets"); out.ways = value.at("ways"); out.mshrs = value.at("mshrs");
        out.hit_latency = value.at("hit_latency"); out.fill_latency = value.at("fill_latency");
        out.tag_ports = value.at("tag_ports"); out.fill_ports = value.at("fill_ports");
      };
      load_cache(h.at("l1d"), memory.l1d); load_cache(h.at("l2"), memory.l2); load_cache(h.at("llc"), memory.llc);
      for (const auto& [key, target] : std::vector<std::pair<std::string, unsigned*>>{
             {"upper_rq", &memory.upper_rq}, {"upper_wq", &memory.upper_wq}, {"interconnect_rq", &memory.interconnect_rq},
             {"interconnect_wq", &memory.interconnect_wq}, {"dram_rq", &memory.dram_rq}, {"dram_wq", &memory.dram_wq},
             {"channels", &memory.channels}, {"channel_width", &memory.channel_width}, {"rows", &memory.rows}, {"columns", &memory.columns},
             {"ranks", &memory.ranks}, {"bankgroups", &memory.bankgroups}, {"banks", &memory.banks}, {"trp", &memory.trp},
             {"trcd", &memory.trcd}, {"tcas", &memory.tcas}, {"tras", &memory.tras}, {"refreshes", &memory.refreshes}})
        *target = h.at(key);
      memory.clock_ps = h.at("clock_ps"); memory.data_bus_ps = h.at("data_bus_ps"); memory.refresh_us = h.at("refresh_us");
      memory.validate();
    }
    if (j.contains("physical_layout")) {
      const auto& l=j.at("physical_layout");
      for(const auto& item:l.items()) if(item.key()!="policy" && item.key()!="seed" && item.key()!="manifest_in" && item.key()!="manifest_out")
        throw std::invalid_argument("unknown physical_layout field: "+item.key());
      memory.layout.policy=l.at("policy");
      if(l.contains("seed") && !l.at("seed").is_null()) {
        if(!l.at("seed").is_number_unsigned())throw std::invalid_argument("layout seed must be a nonnegative integer or null");
        memory.layout.seed=l.at("seed").get<u64>();
      }
      memory.layout.manifest_in=l.value("manifest_in",std::string{});
      memory.layout.manifest_out=l.value("manifest_out",std::string{});
    }
    bool summary_only = true; u64 max_cycles = 1000000000ULL; unsigned measured_decode_tokens = 0;
    if (j.contains("simulation")) {
      summary_only = j.at("simulation").value("summary_only", true);
      max_cycles = j.at("simulation").value("max_cycles", max_cycles);
      measured_decode_tokens = j.at("simulation").value("measured_decode_tokens", 0u);
    }
    std::string schema = "pim-mixed-trace-v12";
    if (std::string(argv[3]) != "-") {
      TraceLines trace_header(argv[3]); std::string first_line;
      if (!trace_header.getline(first_line)) throw std::runtime_error("empty trace");
      schema = json::parse(first_line).at("schema").get<std::string>();
    } // stdin is validated once by simulate_trace, without consuming a probe header.
    auto result = schema == "pim-parametric-pilot-v1"
      ? simulate_parametric(argv[3], c, pim::mmu::Config::read(argv[2]), core, memory, summary_only, max_cycles)
      : (schema == "pim-mixed-trace-v9" || schema == "pim-mixed-trace-v10" || schema == "pim-mixed-trace-v12")
      ? simulate_trace(argv[3], c, pim::mmu::Config::read(argv[2]), core, memory, summary_only, max_cycles, measured_decode_tokens)
      : simulate(load_trace(argv[3]), c, pim::mmu::Config::read(argv[2]), core, memory);
    std::ofstream out(argv[4]); if (!out) throw std::runtime_error("cannot open output");
    out << serialize(result).dump(2) << '\n';
    std::cout << result.summary.dump() << '\n';
    return result.summary.at("status") == "passed" ? 0 : 2;
  } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
