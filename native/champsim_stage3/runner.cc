#include "runner.h"
#include <algorithm>
#include <fstream>
#include <iostream>
#include <numeric>
#include <set>
#include <stdexcept>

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
int register_id(const std::string& name) {
  require(name.size() > 3 && name.substr(0, 3) == "zmm", "v8 data operands must be ZMMs");
  const int n = std::stoi(name.substr(3)); require(n >= 0 && n < 32, "invalid ZMM"); return 64 + n;
}
json stamp(u64 value) { return value == NEVER ? json(nullptr) : json(value); }
u64 percentile(std::vector<u64> samples, unsigned percent) {
  if (samples.empty()) return 0;
  std::sort(samples.begin(), samples.end());
  const std::size_t rank = (static_cast<std::size_t>(percent) * samples.size() + 99) / 100;
  return samples[std::max<std::size_t>(1, rank) - 1];
}
double average(u64 sum, u64 count) { return count ? static_cast<double>(sum) / count : 0.0; }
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
Workload load_trace(const std::string& path) {
  std::ifstream input(path); require(input.good(), "cannot read trace");
  Workload w; std::string line; bool header = false;
  while (std::getline(input, line)) {
    const auto j = json::parse(line);
    const auto event = j.at("event").get<std::string>();
    if (event == "TRACE_HEADER") {
      require(!header && j.at("schema") == "pim-vmm-trace-v8", "expected one v8 trace header"); header = true;
    } else if (event == "VM_MAP") {
      require(w.instructions.empty(), "late VM map");
      for (const auto& s : j.at("segments")) {
        u64 size = s.at("page_size"), length = s.at("length");
        require(size == 4096 || size == 2097152 || size == 1073741824, "invalid page size");
        require(length % size == 0, "mapping length");
        unsigned shift = size == 4096 ? 12 : size == 2097152 ? 21 : 30;
        for (u64 offset = 0; offset < length; offset += size)
          w.mappings.push_back({j.at("asid"), s.at("va_base").get<u64>() + offset, s.at("pa_base").get<u64>() + offset, shift});
      }
    } else if (event == "PIM_OP" || event == "CPU_OP") {
      require(header && j.at("event_seq").get<u64>() == w.instructions.size(), "trace instruction ordering/schema");
      Kind kind = Kind::Alu;
      const std::string op = j.at("operation");
      if (event == "PIM_OP") kind = Kind::Pim;
      else if (op == "VPMOVZXWD" && j.at("valid_lanes").get<unsigned>() > 0) kind = Kind::Load;
      else if (op == "VMOVDQU16") kind = Kind::Store;
      else require(op == "VXORPS" || op == "VPSLLD" || op == "VCVTNE2PS2BF16" || op == "VPMOVZXWD", "unsupported compute-slice opcode");
      std::vector<int> src, dst;
      if (kind == Kind::Pim) src = {128, 129, 130}; // supplied r8/r9/r10 live-ins
      else if (kind == Kind::Load || kind == Kind::Store) src = {131}; // supplied result-address live-in
      const unsigned address_count = static_cast<unsigned>(src.size());
      for (const auto& reg : j.at("source_registers")) src.push_back(register_id(reg));
      for (const auto& reg : j.at("destination_registers")) dst.push_back(register_id(reg));
      auto instr = instruction(w.instructions.size() + 1, kind, src, dst);
      instr.ip = champsim::address{j.at("pc").get<u64>()};
      auto& r = *instr.pim_record; r.pc = j.at("pc"); r.asid = j.at("asid"); r.address_sources = address_count;
      if (kind == Kind::Pim) {
        require(dst.size() == 2 && src.size() == 5 && src[3] == dst[0] && src[4] == dst[1], "PIM requires read/write of the same two ZMMs");
        require(!j.contains("result_va"), "PIM must not have a result memory operand");
        r.matrix = j.at("matrix_va"); r.vector = j.at("vector_va"); r.stride = j.at("matrix_column_stride_bytes");
        r.valid_m = j.at("valid_m"); r.valid_k = j.at("valid_outputs");
      } else if (r.memory()) {
        r.cpu_va = j.at("result_va"); r.cpu_bytes = 2 * j.at(kind == Kind::Load ? "valid_lanes" : "valid_outputs").get<unsigned>();
      }
      // Footprints, derived pages/PAs, mb/kb/group, assembly and dependencies
      // from the trace are deliberately not consumed by this timing model.
      w.instructions.push_back(std::move(instr));
    } else require(event == "PIM_PLAN", "unknown trace event");
  }
  require(header && !w.instructions.empty(), "empty trace");
  return w;
}
Run simulate(Workload w, Config config, mmu::Config mmu_config, CoreConfig core_config, MemoryConfig memory_config) {
  require(core_config.rob && core_config.registers >= 8 && core_config.registers <= 32767 && core_config.width && core_config.scheduler && core_config.buffer, "invalid core config");
  champsim::channel fetch, data;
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
  std::unique_ptr<SharedHierarchy> hierarchy;
  if (memory_config.enabled) hierarchy = std::make_unique<SharedHierarchy>(memory_config);
  cpu.pim_backend = std::make_shared<Pipeline>(config, mmu_config, hierarchy.get(), hierarchy.get());
  for (const auto& map : w.mappings) cpu.pim_backend->map(map);
  cpu.initialize(); cpu.begin_phase();
  Run run;
  for (auto& instr : w.instructions) run.records.push_back(instr.pim_record);
  u64 next = 0, ticks = 0, peak_rob = 0, peak_lq = 0, free_min = core_config.registers;
  bool fault = false;
  std::map<std::string, u64> partition;
  for (; ticks < 10000000; ++ticks) {
    while (next < w.instructions.size() && cpu.input_queue.size() < static_cast<std::size_t>(cpu.IN_QUEUE_SIZE))
      cpu.input_queue.push_back(std::move(w.instructions[next++]));
    if (hierarchy) hierarchy->tick();
    const auto before = cpu.num_retired;
    const auto reason = cpu.ROB.empty() ? "front_end_or_empty" :
      cpu.ROB.front().completed ? "retire_ready" : cpu.pim_backend->head_reason(*cpu.ROB.front().pim_record);
    cpu._operate(); // the actual upstream O3_CPU::operate, not a replacement core
    ++partition[cpu.num_retired > before ? "retirement_progress" : reason];
    peak_rob = std::max(peak_rob, static_cast<u64>(cpu.ROB.size()));
    peak_lq = std::max(peak_lq, static_cast<u64>(std::count_if(cpu.LQ.begin(), cpu.LQ.end(), [](auto& x) { return x.has_value(); })));
    free_min = std::min(free_min, static_cast<u64>(cpu.reg_allocator.count_free_registers()));
    // Ideal instruction-cache service, one cycle after the request. The CPU
    // still goes through its own fetch/decode/dispatch stages and bandwidths.
    for (auto& request : fetch.RQ) fetch.returned.emplace_back(request);
    fetch.RQ.clear();
    require(data.RQ.empty() && data.WQ.empty() && data.PQ.empty(), "unexpected bypass of isolation data MMU");
    // Both halves are made valid by a single complete_inflight_instruction call.
    for (auto& instr : cpu.ROB) if (instr.pim_record->kind == Kind::Pim && instr.scheduled) {
      require(instr.destination_registers.size() == 2, "PIM macroinstruction split");
      bool lo = cpu.reg_allocator.isValid(instr.destination_registers[0]);
      bool hi = cpu.reg_allocator.isValid(instr.destination_registers[1]);
      require(lo == hi && lo == instr.completed, "non-atomic dual-ZMM completion");
    }
    if (!cpu.ROB.empty() && cpu.ROB.front().pim_record->fault) { fault = true; ++ticks; break; }
    if (static_cast<std::size_t>(cpu.num_retired) == run.records.size()) { ++ticks; break; }
  }
  require(ticks < 10000000, "O3_CPU failed to drain (deadlock)");
  // Architectural ROI ends at last retirement. Drain already issued
  // speculative work separately; never add this tail to application cycles.
  cpu.pim_backend->stop_prefetch();
  u64 drain_ticks = 0;
  while (!fault && !cpu.pim_backend->drained() && drain_ticks < 100000) {
    if (hierarchy) hierarchy->tick();
    cpu.pim_backend->begin_cycle(ticks + ++drain_ticks);
    cpu.pim_backend->finish_cycle();
  }
  require(fault || cpu.pim_backend->drained(), "leaked translation/ready/execution resources");
  cpu.end_phase(0);
  const auto& s = cpu.pim_backend->stats(); const auto& m = cpu.pim_backend->mmu_stats();
  run.summary = {{"status", fault ? "precise_fault_stop" : "passed"}, {"cycles", ticks},
    {"retired", cpu.num_retired}, {"instructions", run.records.size()}, {"ipc", static_cast<double>(cpu.num_retired) / ticks},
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
    {"mmu_config", {{"l1_ports", mmu_config.l1_ports}}},
    {"prefetch_drain_cycles", drain_ticks}, {"perfect_l1_counterfactual", config.perfect_l1},
    {"mmu", {{"walks", m.walks}, {"l1_hits", m.l1_hits}, {"pb_hits", m.pb_hits}, {"stlb_hits", m.stlb_hits},
      {"pte_references", m.pte_references}, {"memory_transactions", m.memory_transactions}, {"request_merges", m.request_merges},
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
    {"model", memory_config.enabled ? "actual ChampSim O3_CPU with shared PTE/data cache-DRAM hierarchy" :
                                      "actual ChampSim O3_CPU / compute-slice translation isolation"},
    {"ideal_translation_oracle", config.ideal_translation}, {"early_translation", config.early_translation}};
  const auto& ps = cpu.pim_backend->prefetch_stats();
  json outcomes = {{"timely", 0}, {"late", 0}, {"redundant", 0}, {"fault", 0}, {"evicted", 0}, {"resident", 0}, {"cancelled", 0}};
  for (const auto& a : cpu.pim_backend->prefetch_audit()) {
    require(outcomes.contains(a.outcome), "prefetch ticket was not drained/classified");
    outcomes[a.outcome] = outcomes[a.outcome].get<u64>() + 1;
    // MMU tick C executes in core begin_cycle(C+1). Demand observation occurs
    // afterwards at core finish_cycle, when the MMU counter already advanced.
    const auto core_stamp = [](u64 cycle) { return stamp(cycle == NEVER ? NEVER : cycle + 1); };
    run.prefetch_events.push_back({{"ticket", a.ticket}, {"asid", a.asid}, {"pc", a.pc}, {"instruction", a.instruction},
      {"trigger_va", a.trigger_va}, {"va", a.va}, {"generated", a.generated + (a.source == "adjacent_pte" ? 1 : 0)}, {"issued", core_stamp(a.issued)},
      {"filled", core_stamp(a.filled)}, {"first_use", core_stamp(a.first_use)}, {"page_shift", a.shift}, {"source", a.source}, {"outcome", a.outcome}});
  }
  run.summary["prefetch"] = {{"policy", config.prefetch.policy}, {"candidates", ps.candidates}, {"duplicate", ps.duplicate},
    {"known_demand_duplicate", ps.known_demand_duplicate},
    {"queue_dropped", ps.queue_dropped}, {"invalid", ps.invalid}, {"issued", ps.issued}, {"walk_requests", ps.walk_requests},
    {"adjacent_installs", ps.adjacent_installs}, {"peak_queue", ps.peak_queue}, {"peak_outstanding", ps.peak_outstanding}, {"outcomes", outcomes}};
  if (hierarchy) {
    const auto hs = hierarchy->stats();
    const auto cache_json = [](const CacheTrafficStats& value) {
      return json{{"translation_hits", value.translation_hits}, {"translation_misses", value.translation_misses},
                  {"data_hits", value.data_hits}, {"data_misses", value.data_misses}, {"miss_merges", value.miss_merges},
                  {"total_miss_latency", value.total_miss_latency}};
    };
    const auto ds = hierarchy->dram_stats();
    run.summary["memory_hierarchy"] = {
      {"pte_issued", hs.pte_issued}, {"pte_completed", hs.pte_completed}, {"pte_rejected", hs.pte_rejected},
      {"pte_latency_sum", hs.pte_latency_sum}, {"pte_latency_max", hs.pte_latency_max},
      {"data_issued", hs.data_issued}, {"data_completed", hs.data_completed}, {"data_rejected", hs.data_rejected},
      {"data_merges", hs.data_merges}, {"data_latency_sum", hs.data_latency_sum}, {"data_latency_max", hs.data_latency_max},
      {"l1d", cache_json(hierarchy->l1d_stats())}, {"l2", cache_json(hierarchy->l2_stats())}, {"llc", cache_json(hierarchy->llc_stats())},
      {"dram", {{"read_row_hits", ds.read_row_hits}, {"read_row_misses", ds.read_row_misses},
                  {"write_row_hits", ds.write_row_hits}, {"write_row_misses", ds.write_row_misses},
                  {"congested_cycles", ds.congested_cycles}, {"congested_events", ds.congested_events},
                  {"write_queue_full", ds.write_queue_full}}}
    };
  }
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
    if (argc == 2 && std::string(argv[1]) == "--self-test") return self_test();
    if (argc != 5) throw std::invalid_argument("usage: pim_ooo PIPELINE_JSON MMU_CONFIG TRACE_JSONL OUTPUT_JSON | --self-test");
    std::ifstream cfgfile(argv[1]); const auto j = json::parse(cfgfile);
    Config c; CoreConfig core;
    const auto& p = j.at("pim");
    c.translation_queue = p.at("translation_queue"); c.ready_queue = p.at("ready_queue");
    c.data_ports = p.value("data_ports", 1u);
    c.latency = p.at("latency"); c.initiation_interval = p.at("initiation_interval"); c.engines = p.at("engines"); c.inflight = p.at("inflight");
    c.cpu_memory_latency = p.at("cpu_memory_latency"); c.early_translation = p.at("early_translation"); c.ideal_translation = p.at("ideal_translation");
    c.perfect_l1 = p.value("perfect_l1", false);
    if (j.contains("translation_prefetch")) {
      const auto& f = j.at("translation_prefetch");
      c.prefetch.policy = f.at("policy"); c.prefetch.distance = f.at("distance"); c.prefetch.queue = f.at("queue");
      c.prefetch.outstanding = f.at("outstanding"); c.prefetch.issue_ports = f.at("issue_ports");
      c.prefetch.history = f.at("history"); c.prefetch.adjacent_latency = f.at("adjacent_latency");
    }
    const auto& q = j.at("core"); core.rob = q.at("rob"); core.registers = q.at("registers"); core.width = q.at("width");
    core.scheduler = q.at("scheduler"); core.buffer = q.at("buffer");
    MemoryConfig memory;
    if (j.contains("memory_hierarchy")) {
      const auto& h = j.at("memory_hierarchy"); memory.enabled = h.at("enabled");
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
    auto result = simulate(load_trace(argv[3]), c, pim::mmu::Config::read(argv[2]), core, memory);
    std::ofstream out(argv[4]); if (!out) throw std::runtime_error("cannot open output");
    out << serialize(result).dump(2) << '\n';
    std::cout << result.summary.dump() << '\n';
    return result.summary.at("status") == "passed" ? 0 : 2;
  } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
