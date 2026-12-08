#include "mmu.h"

#include <algorithm>
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace {
using namespace pim::mmu;
constexpr u64 never = ~u64{0};
constexpr u64 physical_offset = 0x40000000;
constexpr u64 page_size = 4096;

void require(bool condition, const char* message)
{
  if (!condition) throw std::runtime_error(message);
}

struct Fixture {
  std::string name;
  unsigned tiles, matrix_pages, cpu_pages;
  u64 spacing, lead, overlap, vpn_stride = 8;
};

struct Variant {
  std::string name;
  bool perfect = false, atp = false, retain = false;
  unsigned dtlb = 8, stlb = 16, pending = 4, walkers = 4, ptw_mshr = 4, latency = 50;
  unsigned prefetch_queue = 64, prefetch_inflight = 4;
};

struct Demand {
  Request request;
  u64 arrival;
  u64 completion = never;
  std::string path;
};

u64 matrix_address(const Fixture& f, unsigned tile, unsigned column)
{
  return page_size * (8 + (tile * f.matrix_pages + column) * f.vpn_stride);
}

void append_demand(std::vector<Demand>& demands, u64 va, u64 arrival, unsigned tile, bool matrix)
{
  Request request{demands.size() + 1, 0, va};
  request.pc = matrix ? 0x400200 : 0x400300;
  request.instruction = tile + 1;
  request.pim = matrix;
  request.operand_role = matrix ? 1 : 0;
  demands.push_back({request, arrival, never, {}});
}

struct Result {
  u64 exposed = 0, pb_hits = 0, saved_by_retention = 0;
};

void field(std::ostream& out, u64 cycle)
{
  if (cycle != never) out << cycle;
  out << ',';
}

Result run(const Config& reference, const Fixture& f, const Variant& variant, std::ostream& audit)
{
  Config config = reference;
  config.l1_mshrs = variant.dtlb;
  config.stlb_mshrs = variant.stlb;
  config.ptw_queue_entries = variant.pending;
  config.ptw_concurrent_walks = variant.walkers;
  config.ptw_mshr_size = variant.ptw_mshr;
  config.memory_latency = variant.latency;
  PrefetchConfig pf;
  pf.scope = "pim";
  pf.exact_timing = "cross"; // drive the ordinary audited candidate path from this fixture
  pf.policy = variant.atp ? "atp_sbfp" : "none";
  pf.queue = variant.prefetch_queue;
  pf.outstanding = variant.prefetch_inflight;
  pf.audit_prefetch_lifecycle = true;
  pf.retain_evicted_4k = variant.retain;
  // No external cache attached. The MMU still uses its ordinary finite
  // pipelines, PWC, PTE line merging and positive fixed memory latency.
  Model mmu(config, nullptr, pf);

  std::vector<Demand> demands;
  std::map<u64, std::size_t> demand_by_page;
  const u64 first_demand = f.name == "retention" ? 8000 : 256;
  const u64 cpu_base = 0x02000000;
  const u64 mapped_size = matrix_address(f, f.tiles, 0) + 8 * page_size;
  for (u64 va = 0; va < mapped_size; va += page_size)
    mmu.map({0, va, physical_offset + va, 12});
  for (unsigned tile = 0; tile < f.tiles; ++tile) {
    const u64 start = first_demand + tile * f.spacing;
    for (unsigned c = 0; c < f.cpu_pages; ++c) {
      const u64 va = cpu_base + (tile * f.cpu_pages + c) * 8 * page_size;
      mmu.map({0, va, physical_offset + va, 12});
      append_demand(demands, va, start - 16, tile, false);
    }
    for (unsigned c = 0; c < f.matrix_pages; ++c) {
      const u64 va = matrix_address(f, tile, c);
      demand_by_page.emplace(va, demands.size());
      append_demand(demands, va, start, tile, true);
    }
  }

  unsigned launched = 0, completed = 0;
  std::size_t next_demand = 0, retained_peak = 0;
  const u64 last_arrival = first_demand + (f.tiles - 1) * f.spacing;
  while (mmu.cycle() < 50000) {
    const u64 now = mmu.cycle();
    if (variant.perfect && launched < f.tiles && now + f.lead == first_demand + launched * f.spacing) {
      Request source{0, 0, 0};
      source.pim = true;
      source.pc = 0x400200;
      source.operand_role = 1;
      std::vector<u64> candidates;
      for (unsigned c = 0; c < f.matrix_pages; ++c)
        candidates.push_back(matrix_address(f, launched, c));
      mmu.exact_expanded_candidates(source, candidates, 8);
      ++launched;
    }
    while (next_demand < demands.size() && demands[next_demand].arrival == now)
      require(mmu.submit(demands[next_demand++].request), "fixture demand rejected at ingress");
    mmu.tick();
    retained_peak = std::max(retained_peak, mmu.retained_prefetch_entries());
    for (const auto& reply : mmu.take_completed()) {
      if (reply.kind == Kind::Prefetch) continue;
      auto& demand = demands.at(reply.tag - 1);
      require(demand.completion == never && reply.submitted == demand.arrival && !reply.fault &&
              reply.va == demand.request.va && reply.pa == physical_offset + reply.va,
              "incorrect, duplicate or mistimed demand translation");
      demand.completion = reply.completed;
      demand.path = reply.path;
      ++completed;
    }
    if (now >= last_arrival && mmu.idle()) break;
  }
  require(completed == demands.size() && (!variant.perfect || launched == f.tiles) && mmu.idle() &&
          mmu.occupancy() == std::array<u64, 5>{}, "fixture failed to finish and drain");

  std::vector<u64> last_by_tile(f.tiles), tails;
  u64 cpu_sum = 0, cpu_max = 0;
  Result result;
  for (const auto& demand : demands) {
    if (!demand.request.pim) {
      const u64 latency = demand.completion - demand.arrival;
      cpu_sum += latency;
      cpu_max = std::max(cpu_max, latency);
      continue;
    }
    auto& last = last_by_tile.at(demand.request.instruction - 1);
    last = std::max(last, demand.completion);
    result.pb_hits += demand.path == "pb";
  }
  for (unsigned tile = 0; tile < f.tiles; ++tile) {
    const u64 arrival = first_demand + tile * f.spacing;
    const u64 ready_without_translation = arrival + f.overlap;
    tails.push_back(last_by_tile[tile] - arrival);
    if (last_by_tile[tile] > ready_without_translation)
      result.exposed += last_by_tile[tile] - ready_without_translation;
  }
  std::sort(tails.begin(), tails.end());
  const u64 p95 = tails[(95 * tails.size() + 99) / 100 - 1];
  const auto& stats = mmu.stats();
  const auto& pf_stats = mmu.prefetch_stats();
  u64 ready = 0, late = 0, evicted = 0, wrong = 0, past = 0;
  for (const auto& event : mmu.prefetch_audit()) {
    const auto& timeline = mmu.prefetch_timeline().at(event.ticket - 1);
    const auto it = demand_by_page.find(event.va);
    const Demand* demand = it == demand_by_page.end() ? nullptr : &demands[it->second];
    wrong += !demand;
    past += demand && event.generated >= demand->arrival;
    ready += event.outcome == "timely" && demand && event.ready <= demand->arrival;
    late += event.outcome == "late";
    evicted += demand && timeline.capacity_evicted < demand->arrival;
    result.saved_by_retention += event.outcome == "timely" && timeline.capacity_evicted != never;
    audit << f.name << ',' << variant.name << ',' << event.ticket << ',' << event.va / page_size
          << ',' << event.source << ',' << event.outcome << ',';
    field(audit, event.generated);
    field(audit, event.issued);
    field(audit, timeline.ptw_wait);
    field(audit, timeline.ptw_admitted);
    field(audit, timeline.walk_started);
    field(audit, event.ready);
    field(audit, timeline.capacity_evicted);
    field(audit, event.first_use);
    field(audit, demand ? demand->arrival : never);
    field(audit, demand ? demand->completion : never);
    field(audit, demand ? last_by_tile.at(demand->request.instruction - 1) : never);
    field(audit, demand ? demand->arrival + f.overlap : never);
    audit << (demand ? demand->path : "") << '\n';
  }
  require(mmu.prefetch_audit().size() + pf_stats.invalid == pf_stats.candidates,
          "candidate audit does not reconcile");
  if (variant.perfect) require(!wrong && !past, "exact oracle target was not a future demand");
  require(!variant.retain || mmu.retained_prefetch_entries() == 0, "shadow entries survived their first demand");

  std::cout << f.name << ',' << variant.name << ',' << f.lead << ',' << f.tiles << ',' << demands.size() << ','
            << result.exposed << ',' << p95 << ',' << cpu_sum << ',' << cpu_max << ',' << pf_stats.candidates << ','
            << pf_stats.issued << ',' << stats.prefetch_completed << ',' << pf_stats.queue_dropped << ','
            << pf_stats.duplicate << ',' << wrong << ',' << past << ',' << ready << ',' << late << ','
            << result.pb_hits << ',' << evicted << ',' << result.saved_by_retention << ',' << retained_peak << ','
            << stats.l1_full_cycles << ',' << stats.stlb_full_cycles << ',' << stats.ptw_queue_full_cycles << ','
            << stats.walker_saturated_cycles << ',' << stats.ptw_mshr_blocked_cycles << ','
            << stats.ptw_admission_wait_sum << ',' << stats.ptw_queue_wait_sum << ','
            << stats.walks << ',' << stats.memory_transactions << ',' << pf_stats.atp_enabled << '\n';
  return result;
}
} // namespace

int main(int argc, char** argv)
{
  try {
    require(argc == 3, "usage: prefetch_diagnosis MMU_CFG AUDIT_CSV");
    const auto config = Config::read(argv[1]);
    require(page_table_levels == 4 && config.l1_mshrs == 8 && config.stlb_mshrs == 16 &&
            config.walkers == 1 && config.ptw_concurrent_walks == 4 && config.ptw_queue_entries == 4 &&
            config.ptw_mshr_size == 4 && config.walk_ports == 1 && config.pb.entries == 64,
            "fixture requires the four-level 8/16 shared-PTW reference");
    std::ofstream audit(argv[2]);
    require(bool(audit), "could not open per-ticket audit");
    audit << "fixture,variant,ticket,vpn,source,outcome,generated,issued,ptw_wait,ptw_admitted,walk_started,ready,"
             "capacity_eviction,first_use,target_demand_arrival,target_demand_completion,tile_last_completion,tile_nontranslation_ready,target_demand_path\n";
    std::cout << "fixture,variant,lead,tiles,demands,exposed_tile_cycles_sum,translation_tail_p95,"
                 "cpu_translation_cycles_sum,cpu_translation_cycles_max,candidates,issued,completed,queue_dropped,"
                 "duplicates,never_demanded,already_demanded,ready_at_demand,late_merged,matrix_pb_hits,"
                 "evicted_before_demand,recovered_evicted,shadow_peak,dtlb_full_cycles,stlb_full_cycles,"
                 "ptw_queue_full_cycles,walker_saturated_cycles,ptw_mshr_blocked_cycles,ptw_admission_wait_sum,"
                 "ptw_queue_wait_sum,walks,pte_transactions,atp_enabled\n";

    const Fixture pressure{"pressure", 16, 16, 8, 200, 128, 48};
    const Fixture short_lead{"pressure_short_lead", 16, 16, 8, 200, 32, 48};
    run(config, pressure, {"none"}, audit);
    run(config, pressure, {"atp_sbfp", false, true}, audit);
    run(config, pressure, {"perfect", true}, audit);
    run(config, short_lead, {"perfect", true}, audit);

    for (const auto& resource : std::array{
           Variant{"dtlb32", false, false, false, 32},
           Variant{"stlb64", false, false, false, 8, 64},
           Variant{"pending16", false, false, false, 8, 16, 16},
           Variant{"walkers16", false, false, false, 8, 16, 4, 16},
           Variant{"ptw_mshr16", false, false, false, 8, 16, 4, 4, 16},
           Variant{"pte4cycles", false, false, false, 8, 16, 4, 4, 4, 4},
           Variant{"prefetch_queue256", false, false, false, 8, 16, 4, 4, 4, 50, 256},
           Variant{"prefetch_inflight16", false, false, false, 8, 16, 4, 4, 4, 50, 64, 16}}) {
      auto with_prefetch = resource;
      with_prefetch.name = "perfect_" + resource.name;
      with_prefetch.perfect = true;
      run(config, pressure, resource, audit);
      run(config, pressure, with_prefetch, audit);
    }

    const Fixture atp_training{"atp_training", 320, 1, 0, 72, 32, 16, 1};
    run(config, atp_training, {"none"}, audit);
    run(config, atp_training, {"atp_sbfp", false, true}, audit);

    const Fixture retention{"retention", 80, 1, 0, 72, 8000, 16};
    run(config, retention, {"none"}, audit);
    const auto finite = run(config, retention, {"perfect", true}, audit);
    const auto preserved = run(config, retention, {"perfect_retain", true, false, true}, audit);
    require(finite.pb_hits == 64 && preserved.pb_hits == 80 && preserved.saved_by_retention == 16 &&
            preserved.exposed < finite.exposed, "retention counterfactual failed to recover the 16 forced evictions");
    audit.flush();
    require(bool(audit) && bool(std::cout), "failed to write diagnostic results");
    return 0;
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
