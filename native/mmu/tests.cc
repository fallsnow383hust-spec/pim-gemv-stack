#include "mmu.h"
#include <algorithm>
#include <functional>
#include <iostream>
#include <set>
#include <stdexcept>
#include <vector>

using namespace pim::mmu;
namespace {
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
struct ManualMemory final : MemoryPort {
  bool accepting = true;
  std::vector<u64> issued, completed;
  bool issue(u64 line) final {
    if (!accepting) return false;
    issued.push_back(line); return true;
  }
  std::vector<u64> take_completed() final {
    auto result = std::move(completed); completed.clear(); return result;
  }
};
template<class F> void rejects(F f) {
  bool caught = false;
  try { f(); } catch (const std::invalid_argument&) { caught = true; }
  check(caught, "invalid input accepted");
}
Response one(Model& m, Request r = {1, 0, 0x1234}) {
  check(m.submit(r), "unexpected backpressure"); m.run();
  auto result = m.take_completed(); check(result.size() == 1, "response count");
  check(m.occupancy() == std::array<u64, 5>{0, 0, 0, 0, 0}, "resource leak");
  return result[0];
}
Response demand(Model& m, Request r) {
  check(m.submit(r), "unexpected backpressure"); m.run();
  auto result = m.take_completed();
  auto it = std::find_if(result.begin(), result.end(), [](const auto& response) {
    return response.kind == Kind::Demand;
  });
  check(it != result.end() && std::count_if(result.begin(), result.end(), [](const auto& response) {
    return response.kind == Kind::Demand;
  }) == 1, "demand response count");
  return *it;
}
u64 latency(const Response& r) { return r.completed - r.submitted; }
u64 cold(const Config& c, unsigned levels) { return c.l1.latency + c.pb.latency + c.stlb.latency + c.psc_latency + levels * c.memory_latency; }
void map_pages(Model& m, unsigned count, u64 spacing = 4096) {
  for (unsigned n = 0; n < count; ++n) m.map({0, (n + 1) * spacing, 0x100000000ULL + n * 4096ULL, 12});
}
std::vector<std::pair<std::string, std::function<void()>>> tests;
void test(std::string name, std::function<void()> body) { tests.emplace_back(std::move(name), std::move(body)); }
}

int main(int argc, char** argv) {
  Config baseline = argc == 3 && std::string(argv[1]) == "--config" ? Config::read(argv[2]) : Config{};
  test("config_validation", [] {
    Config c; c.l1.ways = 3; rejects([&] { c.validate(); });
    c = {}; c.memory_latency = 0; rejects([&] { Model m(c); });
    c = {}; c.max_waiters = 0; rejects([&] { c.validate(); });
    c = {}; c.ptw_queue_entries = 0; rejects([&] { c.validate(); });
    PrefetchConfig p; p.policy = "pim_column"; rejects([&] { p.validate(); });
  });
  for (unsigned shift : {12u, 21u, 30u}) {
    test("cold_" + std::to_string(u64{1} << shift), [=] {
      Model m(baseline); u64 va = u64{1} << shift, pa = 8ULL << 30;
      m.map({0, va, pa, shift}); auto r = one(m, {1, 0, va + 77});
      auto levels = 4 - (shift - 12) / 9;
      check(!r.fault && r.pa == pa + 77 && r.page_shift == shift, "leaf translation");
      check(latency(r) == cold(baseline, levels), "analytical cold latency");
      check(m.stats().pte_references == levels && m.stats().memory_transactions == levels, "radix walk depth");
    });
  }
  test("l1_hit_latency", [=] {
    Model m(baseline); map_pages(m, 1); one(m);
    auto r = one(m); check(latency(r) == baseline.l1.latency && r.path == "l1", "L1 hit");
    check(m.stats().walks == 1, "L1 hit must not walk");
  });
  test("stlb_hit_latency", [=] {
    Model m(baseline); map_pages(m, 1); one(m); m.clear_translation_caches(true, false, false, false);
    auto r = one(m); check(latency(r) == baseline.l1.latency + baseline.stlb.latency && r.path == "stlb", "STLB hit");
  });
  test("prefetch_buffer_hit_promotion", [=] {
    Model m(baseline); map_pages(m, 1); one(m, {1, 0, 0x1234, Kind::Prefetch});
    auto p = one(m, {2, 0, 0x1234, Kind::Prefetch}); check(p.path == "pb", "prefetch filled L1 instead of PB");
    auto r = one(m); check(latency(r) == baseline.l1.latency + baseline.stlb.latency + baseline.pb.latency && r.path == "pb", "PB hit");
    check(one(m).path == "l1", "PB demand promotion");
    m.clear_translation_caches(true, false, false, false);
    check(one(m).path == "stlb", "PB entry not consumed/promoted");
  });
  for (unsigned shift : {12u, 21u, 30u}) {
    test("psc_deepest_skip_" + std::to_string(shift), [=] {
      Model m(baseline); u64 va = 1ULL << shift;
      m.map({0, va, 8ULL << 30, shift}); one(m, {1, 0, va});
      auto refs = m.stats().pte_references;
      m.clear_translation_caches(true, true, true, false);
      auto r = one(m, {2, 0, va + 100});
      check(latency(r) == cold(baseline, 1), "PSC should skip to correct final table");
      check(m.stats().pte_references == refs + 1 && m.stats().psc_hits == 1, "PSC accidentally cached leaf");
    });
  }
  test("same_4k_merge_offsets", [=] {
    Model m(baseline); map_pages(m, 1);
    for (u64 n = 0; n < 8; ++n) check(m.submit({n, 0, 4096 + n * 64}), "submit");
    m.run(); auto rs = m.take_completed(); check(rs.size() == 8, "merged response fanout");
    for (auto& r : rs) check(!r.fault && r.pa == 0x100000000ULL + r.tag * 64, "merged offset");
    check(m.stats().walks == 1 && m.stats().request_merges == 7, "same-page merge");
    check(m.occupancy() == std::array<u64, 5>{}, "merged resource leak");
  });
  test("late_prefetch_upgrade", [=] {
    Model m(baseline); map_pages(m, 1); check(m.submit({0, 0, 4096, Kind::Prefetch}), "submit");
    for (unsigned i = 0; i < 20; ++i) m.tick();
    check(m.submit({1, 0, 4100}), "submit"); m.run(); auto rs = m.take_completed();
    check(rs.size() == 2 && m.stats().walks == 1 && m.stats().late_prefetch_merges == 1, "demand promotion of in-flight prefetch");
    check(one(m).path == "l1", "upgraded fill destination");
  });
  test("huge_page_no_oracle_merge", [=] {
    Model m(baseline); m.map({0, 0x200000, 0x800000, 21});
    check(m.submit({0, 0, 0x200040}), "submit"); check(m.submit({1, 0, 0x201040}), "submit");
    m.run(); auto rs = m.take_completed();
    check(rs.size() == 2 && m.stats().walks == 2 && m.stats().request_merges == 0, "unknown huge leaf used as early oracle");
    check(rs[0].pa == 0x800040 && rs[1].pa == 0x801040, "huge offsets");
    check(one(m, {2, 0, 0x210040}).path == "l1", "learned huge translation reach");
  });
  test("asid_isolation", [=] {
    Model m(baseline); m.map({1, 4096, 0x100000, 12}); m.map({2, 4096, 0x200000, 12});
    check(one(m, {0, 1, 4200}).pa == 0x100068, "asid1");
    check(one(m, {1, 2, 4200}).pa == 0x200068 && m.stats().walks == 2, "ASID alias");
  });
  test("leaf_permissions_per_waiter", [=] {
    Model m(baseline); m.map({0, 4096, 0x100000, 12, true, false});
    check(m.submit({0, 0, 4100, Kind::Demand, false}), "submit");
    check(m.submit({1, 0, 4100, Kind::Demand, true}), "submit");
    m.run(); auto rs = m.take_completed();
    check(rs.size() == 2 && !rs[0].fault && rs[1].fault && rs[1].pa == 0, "merged permission check");
    auto r = one(m, {2, 0, 4100, Kind::Demand, true});
    check(r.fault && r.path == "l1" && m.stats().faults == 2, "cached permission check");
  });
  test("missing_pte_no_negative_tlb_fill", [=] {
    Model m(baseline); map_pages(m, 1);
    check(one(m, {0, 0, 8192}).fault, "unmapped VA");
    auto n = m.stats().walks; check(one(m, {1, 0, 8192}).fault && m.stats().walks == n + 1, "fault cached as valid");
    check(m.stats().pte_references == 5, "missing PTE depth plus PSC reuse");
  });
  test("invalid_and_immutable_mapping", [] {
    Model m; rejects([&] { m.map({0, 4097, 4096, 12}); });
    rejects([&] { m.map({0, 0x0000800000000000ULL, 4096, 12}); });
    rejects([&] { m.map({0, 0, 4096, 16}); });
    m.map({0, 0, 0, 21}); rejects([&] { m.map({0, 4096, 4096, 12}); });
    check(m.submit({0, 0, 0}), "submit"); rejects([&] { m.map({1, 4096, 4096, 12}); });
    rejects([&] { m.clear_translation_caches(); }); m.run();
  });
  test("canonical_upper_and_noncanonical_fault", [=] {
    Model m(baseline); m.map({0, 0xffff800000001000ULL, 0x2000, 12});
    check(one(m, {0, 0, 0xffff8000000010ffULL}).pa == 0x20ff, "upper canonical mapping");
    auto walks = m.stats().walks;
    auto r = one(m, {1, 0, 0x0000800000000000ULL});
    check(r.fault && latency(r) == baseline.l1.latency && m.stats().walks == walks, "noncanonical rejection");
  });
  test("set_associativity_lru", [] {
    Cache cache({4, 2, 1});
    cache.insert({0, 0, 0, 12}); cache.insert({0, 8192, 8192, 12});
    check(cache.find(0, 0).has_value(), "touch LRU"); cache.insert({0, 16384, 16384, 12});
    check(cache.find(0, 0).has_value() && !cache.find(0, 8192) && cache.find(0, 16384).has_value(), "LRU victim");
    cache.insert({0, 4096, 4096, 12}); check(cache.size() == 3, "set independence");
  });
  test("mixed_page_sizes_share_capacity", [] {
    Cache cache({2, 2, 1});
    cache.insert({0, 0, 0, 12}); cache.insert({0, 0x200000, 0x800000, 21});
    cache.insert({0, 0x40000000, 0x80000000, 30});
    check(cache.size() == 2 && !cache.find(0, 0) && cache.find(0, 0x201000) && cache.find(0, 0x41000000), "hidden per-size capacity");
  });
  test("inflight_pte_line_merge_not_resident_cache", [=] {
    Config c = baseline; c.merge_memory_lines = true;
    Model m(c); map_pages(m, 2);
    check(m.submit({0, 0, 4096}), "submit"); check(m.submit({1, 0, 8192}), "submit");
    m.run(); m.take_completed();
    check(m.stats().pte_references == 8 && m.stats().memory_transactions == 4 && m.stats().memory_line_merges == 4, "64B in-flight line merge");
    auto transactions = m.stats().memory_transactions;
    m.clear_translation_caches(); one(m);
    check(m.stats().memory_transactions == transactions + 4, "unconfigured PTE residency");
  });
  test("pte_line_merge_disable", [=] {
    Config c = baseline; c.merge_memory_lines = false;
    Model m(c); map_pages(m, 2);
    check(m.submit({0, 0, 4096}), "submit"); check(m.submit({1, 0, 8192}), "submit");
    m.run(); check(m.stats().memory_transactions == 8 && m.stats().memory_line_merges == 0, "line merge off");
  });
  test("adjacent_pte_not_automatically_prefetched", [=] {
    Model m(baseline); map_pages(m, 2); one(m, {0, 0, 4096, Kind::Prefetch});
    auto r = one(m, {1, 0, 8192});
    check(r.path == "walk" && m.stats().walks == 2, "unrequested adjacent translation inserted");
  });
  test("finite_ingress_backpressure", [] {
    Config c; c.ingress = 2; Model m(c); map_pages(m, 3);
    check(m.submit({0, 0, 4096}) && m.submit({1, 0, 8192}), "early rejection");
    check(!m.submit({2, 0, 12288}), "queue overflow"); m.run(); m.take_completed();
    check(!one(m, {2, 0, 12288}).fault && m.stats().completed == 3 && m.stats().rejected == 1, "retry semantics");
  });
  test("bounded_merge_waiters", [] {
    Config c; c.max_waiters = 2; Model m(c); map_pages(m, 1);
    for (u64 n = 0; n < 8; ++n) check(m.submit({n, 0, 4096}), "submit");
    m.run(); check(m.stats().completed == 8 && m.stats().walks == 4 && m.stats().request_merges == 4, "waiter bound not enforced");
  });
  for (unsigned resource = 0; resource < 5; ++resource) {
    test("resource_saturation_" + std::to_string(resource), [=] {
      Config c; c.merge_memory_lines = false; c.memory_latency = 5;
      c.l1_mshrs = 12; c.stlb_mshrs = 12; c.ptw_queue_entries = 8;
      c.walkers = 4; c.memory_slots = 8;
      if (resource == 0) c.l1_mshrs = 1;
      if (resource == 1) c.stlb_mshrs = 1;
      if (resource == 2) { c.ptw_queue_entries = 1; c.walkers = 1; }
      if (resource == 3) c.walkers = 1;
      if (resource == 4) c.memory_slots = 1;
      Model m(c); map_pages(m, 20, 1ULL << 21);
      for (u64 n = 0; n < 20; ++n) check(m.submit({n, 0, (n + 1) << 21}), "submit");
      m.run(); auto s = m.stats();
      check(s.completed == 20 && !s.faults, "lost requests under saturation");
      check(s.peak_l1 <= c.l1_mshrs && s.peak_stlb <= c.stlb_mshrs &&
            s.peak_ptw_queue <= c.ptw_queue_entries && s.peak_walkers <= c.walkers &&
            s.peak_memory <= c.memory_slots, "capacity exceeded");
      std::array<u64, 5> blocked{s.l1_full_cycles, s.stlb_full_cycles, s.ptw_queue_full_cycles,
                                 s.walker_full_cycles, s.memory_full_cycles};
      check(blocked[resource] > 0, "resource did not exert backpressure");
      check(m.occupancy() == std::array<u64, 5>{}, "drain leak");
      for (std::size_t n = 1; n < s.walk_start_cycles.size(); ++n)
        check(s.walk_start_cycles[n] > s.walk_start_cycles[n - 1], "more than one walk started per cycle");
    });
  }
  test("ptw_queue_wait_and_walker_service_are_separate", [] {
    Config c; c.ingress = 16; c.l1_mshrs = 8; c.stlb_mshrs = 8;
    c.ptw_queue_entries = 2; c.walkers = 1; c.walk_ports = 1;
    c.memory_latency = 7; c.memory_slots = 1; c.merge_memory_lines = false;
    Model m(c); map_pages(m, 8, 1ULL << 21);
    for (u64 n = 0; n < 8; ++n) check(m.submit({n, 0, (n + 1) << 21}), "submit");
    m.run(); const auto& s = m.stats();
    check(s.completed == 8 && s.walks == 8, "PTW test did not complete one walk per page");
    check(s.peak_ptw_queue == 2 && s.ptw_queue_full_cycles > 0, "PTW pending queue did not backpressure");
    check(s.ptw_queue_enqueues == s.walks && s.ptw_queue_wait_count == s.walks,
          "PTW queue accounting lost a walk");
    check(s.ptw_admission_wait_count == s.walks && s.ptw_admission_wait_sum > 0,
          "PTW queue admission backpressure was not measured");
    check(s.ptw_queue_wait_max > 0 && s.ptw_queue_wait_sum > 0, "PTW queue wait was not measured");
    check(s.walk_service_count == s.walks && s.walk_service_max > 0 && s.walk_service_sum > 0,
          "walker service latency was not measured separately");
    check(s.walker_busy_cycles >= s.walk_service_sum && s.walker_saturated_cycles > 0,
          "walker occupancy accounting is inconsistent");
    check(m.occupancy() == std::array<u64, 5>{}, "PTW queue test leaked resources");
  });
  test("l1_lookup_bandwidth", [] {
    Model m; map_pages(m, 1); one(m);
    u64 start = m.cycle();
    for (u64 n = 0; n < 8; ++n) check(m.submit({n, 0, 4096}), "submit");
    m.run(); auto rs = m.take_completed();
    for (u64 n = 0; n < 8; ++n) check(rs[n].completed == start + n + 1, "lookup port bypass");
  });
  test("bounded_demand_priority_on_warm_hits", [] {
    Config c; c.demand_quota = 3; Model m(c); map_pages(m, 1); one(m);
    check(m.submit({99, 0, 4096, Kind::Prefetch}), "submit");
    for (u64 n = 0; n < 12; ++n) check(m.submit({n, 0, 4096}), "submit");
    m.run(); auto rs = m.take_completed();
    check(rs.size() == 13 && rs[3].tag == 99, "prefetch starved or demand quota ignored");
  });
  test("long_mixed_stress_conservation", [] {
    Config c; c.memory_latency = 3; c.ingress = 11; c.l1_mshrs = 3; c.stlb_mshrs = 2;
    c.walkers = 2; c.memory_slots = 1; c.max_waiters = 3; c.demand_quota = 2;
    Model m(c); map_pages(m, 64); m.map({1, 0x200000, 0x800000, 21}); m.map({2, 0x40000000, 0x80000000, 30});
    u64 sent = 0, received = 0; std::set<u64> tags;
    for (u64 t = 0; t < 200000 && (sent < 3000 || !m.idle()); ++t) {
      if (sent < 3000) {
        u64 asid = sent % 3, va = asid == 0 ? (1 + (sent * 37) % 65) * 4096 : (asid == 1 ? 0x200000 + (sent * 64) % 0x200000 : 0x40000000 + (sent * 4096) % 0x40000000);
        if (m.submit({sent, asid, va, sent % 4 == 0 ? Kind::Prefetch : Kind::Demand})) ++sent;
      }
      m.tick();
      for (auto& r : m.take_completed()) {
        check(tags.insert(r.tag).second, "duplicate completion"); ++received;
        u64 asid = r.tag % 3;
        bool fault = asid == 0 && r.va == 65 * 4096;
        u64 pa = asid == 0 ? 0x100000000ULL + r.va - 4096 : (asid == 1 ? 0x800000 + r.va - 0x200000 : 0x80000000 + r.va - 0x40000000);
        check(r.fault == fault && (fault || r.pa == pa), "stress independent mapping oracle");
      }
    }
    check(sent == 3000 && received == sent && m.idle() && m.stats().accepted == m.stats().completed, "stress conservation/drain");
    check(m.stats().faults > 0 && m.stats().rejected > 0, "stress lacks fault/backpressure coverage");
    check(m.occupancy() == std::array<u64, 5>{}, "stress resource leak");
  });
  test("external_memory_port_backpressure_and_completion", [] {
    Config c; c.memory_slots = 1; c.memory_ports = 1;
    ManualMemory port; port.accepting = false;
    Model m(c, &port); map_pages(m, 1);
    check(m.submit({1, 0, 4096}), "submit");
    for (unsigned i = 0; i < 20; ++i) m.tick();
    check(port.issued.empty() && m.stats().memory_port_rejections > 0, "external backpressure bypassed");
    port.accepting = true;
    std::size_t acknowledged = 0;
    for (unsigned i = 0; i < 1000 && !m.idle(); ++i) {
      m.tick();
      while (acknowledged < port.issued.size()) port.completed.push_back(port.issued[acknowledged++]);
    }
    check(m.idle() && port.issued.size() == 4, "dependent external walk did not drain");
    for (u64 line : port.issued) check(!(line & 63), "PTE request was not a 64B physical line");
    auto replies = m.take_completed();
    check(replies.size() == 1 && !replies[0].fault && replies[0].pa == 0x100000000ULL, "external walk result");
    check(m.stats().memory_transactions == 4 && m.stats().memory_latency_sum >= 4, "external memory accounting");
  });
  test("external_memory_coalesces_same_PTE_line", [] {
    Config c; c.memory_slots = 4; c.memory_ports = 4; c.merge_memory_lines = false;
    ManualMemory port; Model m(c, &port); map_pages(m, 8);
    for (u64 page = 1; page <= 8; ++page) check(m.submit({page, 0, page * 4096}), "submit");
    for (unsigned i = 0; i < 40 && port.issued.empty(); ++i) m.tick();
    for (unsigned i = 0; i < 20; ++i) m.tick();
    check(port.issued.size() == 1, "same physical PTE line escaped MMU coalescing");
    check(m.stats().memory_line_merges > 0, "same-line consumers were not recorded");
    std::size_t acknowledged = 0;
    for (unsigned i = 0; i < 1000 && !m.idle(); ++i) {
      while (acknowledged < port.issued.size()) port.completed.push_back(port.issued[acknowledged++]);
      m.tick();
    }
    check(m.idle() && m.take_completed().size() == 8, "coalesced external walks did not drain");
  });
  test("stage4_adjacent_leaf_line_and_timely_counter_oracle", [] {
    PrefetchConfig p; p.policy = "adjacent_pte";
    Model m({}, nullptr, p); map_pages(m, 8);
    check(m.submit({1, 0, 4096}), "submit"); m.run(); m.take_completed();
    check(m.stats().walks == 1 && m.stats().pte_references == 4, "adjacent extraction added a walk/read");
    check(m.prefetch_stats().adjacent_installs == 6, "64B leaf line must yield exactly six other mapped leaves");
    m.stop_prefetch(); auto r = one(m, {2, 0, 8192});
    check(r.path == "pb" && r.pa == 0x100001000ULL, "adjacent PA/PB oracle");
    unsigned timely = 0;
    for (const auto& a : m.prefetch_audit()) {
      timely += a.outcome == "timely";
      check(a.filled >= a.generated + p.adjacent_latency, "zero-latency adjacent fill");
    }
    check(timely == 1, "unique useful-ticket oracle");
  });
  test("stage4_adjacent_mixed_leaf_nonleaf_and_permissions", [] {
    PrefetchConfig p; p.policy = "adjacent_pte"; Model m({}, nullptr, p);
    m.map({0, 0x200000, 0x800000, 21});
    m.map({0, 0x400000, 0x1000000, 12}); // neighboring PD descriptor is nonleaf
    m.map({0, 0x600000, 0x1200000, 21, true, false});
    check(m.submit({1, 0, 0x200000}), "submit"); m.run(); m.take_completed();
    check(m.prefetch_stats().adjacent_installs == 1 && m.prefetch_audit()[0].va == 0x600000, "nonleaf treated as huge leaf");
    m.stop_prefetch(); auto r = one(m, {2, 0, 0x600000, Kind::Demand, true});
    check(r.fault && m.prefetch_audit()[0].outcome != "timely", "permission fault counted useful");
  });
  test("stage4_next_page_timely_and_fault_are_separate", [] {
    PrefetchConfig p; p.policy = "next_page"; p.distance = 1;
    Model m({}, nullptr, p); map_pages(m, 2);
    check(m.submit({1, 0, 4096}), "submit"); m.run(); auto first = m.take_completed();
    check(first.size() == 2 && m.prefetch_audit()[0].outcome == "resident", "prefetch completion/fill");
    m.stop_prefetch(); auto r = one(m, {2, 0, 8192});
    check(!r.fault && r.path == "pb" && m.prefetch_audit()[0].outcome == "timely", "timely oracle");
    Model missing({}, nullptr, p); map_pages(missing, 1);
    check(missing.submit({1, 0, 4096}), "submit"); missing.run();
    for (const auto& reply : missing.take_completed()) if (reply.kind == Kind::Demand) check(!reply.fault, "speculative fault became architectural");
    check(missing.prefetch_audit()[0].outcome == "fault", "prefetch fault not classified");
  });
  test("stage4_known_sibling_VPN_is_not_a_prefetch", [] {
    PrefetchConfig p; p.policy = "next_page"; p.distance = 1;
    Model m({}, nullptr, p); map_pages(m, 2);
    Request r{1, 0, 4096}; r.pc = 0x4000; r.instruction = 7;
    r.known_instruction_vpns = {1, 2};
    check(m.submit(r), "submit"); m.run();
    auto replies = m.take_completed();
    check(replies.size() == 1 && replies[0].kind == Kind::Demand, "known sibling spawned a prefetch");
    check(m.prefetch_audit().empty(), "known sibling appeared as a prefetch event");
    check(m.prefetch_stats().candidates == 1 && m.prefetch_stats().duplicate == 1 &&
          m.prefetch_stats().known_demand_duplicate == 1, "known-sibling suppression accounting");
  });
  test("stage4_late_prefetch_merge_oracle", [] {
    PrefetchConfig p; p.policy = "next_page"; p.distance = 1;
    Model m({}, nullptr, p); map_pages(m, 2); check(m.submit({1, 0, 4096}), "submit");
    for (unsigned i = 0; i < 40; ++i) m.tick();
    m.stop_prefetch(); check(m.submit({2, 0, 8192}), "demand submit"); m.run();
    check(m.prefetch_audit()[0].outcome == "late", "late prefetch was counted timely/redundant");
    check(m.prefetch_audit()[0].demand_arrived != ~u64{0} &&
          m.prefetch_audit()[0].first_use >= m.prefetch_audit()[0].demand_arrived,
          "late prefetch did not retain demand-arrival/remaining-latency timestamps");
    check(m.stats().late_prefetch_merges == 1, "late merge count");
  });
  test("stage4_PC_stride_prefix_and_bounded_queue", [] {
    PrefetchConfig p; p.policy = "pc_stride"; p.distance = 1; p.queue = 1;
    Model m({}, nullptr, p);
    for (u64 vpn : {1, 3, 5, 7, 9}) {
      Request r{vpn, 0, vpn * 4096}; r.pc = 0x4000; check(m.submit(r), "submit");
    }
    check(m.prefetch_audit().size() == 1 && m.prefetch_audit()[0].va == 7 * 4096, "stride requires two equal observed deltas");
    check(m.prefetch_stats().queue_dropped == 2 && m.prefetch_stats().peak_queue == 1, "finite candidate queue");
    m.stop_prefetch(); check(m.prefetch_audit()[0].outcome == "cancelled", "ROI cancellation");
  });
  test("stage4_prefetch_ASID_and_eviction", [] {
    PrefetchConfig p; p.policy = "next_page"; p.distance = 1;
    Config c; c.pb = {1, 1, 2}; Model m(c, nullptr, p);
    for (u64 asid : {0, 1}) for (u64 vpn : {1, 2}) m.map({asid, vpn * 4096, (asid * 16 + vpn) * 4096, 12});
    check(m.submit({1, 0, 4096}), "submit"); m.run(); m.take_completed();
    check(m.submit({2, 1, 4096}), "submit"); m.run(); m.take_completed();
    check(m.prefetch_audit().size() == 2 && m.prefetch_audit()[0].outcome == "evicted", "ASID dedup or PB eviction");
    m.stop_prefetch(); auto r = one(m, {3, 1, 8192});
    check(r.pa == 18 * 4096 && m.prefetch_audit()[1].outcome == "timely", "ASID mapping contamination");
  });
  test("stage55_SBFP_is_learned_not_eager", [] {
    PrefetchConfig p; p.policy = "sbfp";
    Model m({}, nullptr, p); map_pages(m, 8);
    one(m, {1, 0, 4096});
    check(m.prefetch_audit().empty() && m.prefetch_stats().sbfp_installs == 0,
          "cold SBFP unconditionally installed a leaf-line neighbor");
    check(m.prefetch_stats().sbfp_to_sampler > 0 && m.prefetch_stats().sbfp_to_pq == 0,
          "cold SBFP bypassed its sampler/FDT decision");
  });
  test("stage55_SBFP_sampler_trains_free_distance", [] {
    PrefetchConfig p; p.policy = "sbfp"; p.fdt_threshold = 0;
    Model m({}, nullptr, p); map_pages(m, 8);
    one(m, {1, 0, 4096});
    one(m, {2, 0, 8192});
    check(m.prefetch_stats().sbfp_sampler_hits == 1 && m.prefetch_stats().sbfp_fdt[7] == 1,
          "sampler hit did not train +1 free distance");
    check(m.prefetch_stats().sbfp_to_pq > 0 && m.prefetch_stats().sbfp_installs > 0,
          "trained free distance did not populate PQ");
    m.stop_prefetch();
    auto r = one(m, {3, 0, 12288});
    check(r.path == "pb" && m.prefetch_stats().sbfp_pq_hits == 1,
          "SBFP PQ hit did not serve/train the useful free translation");
  });
  test("stage55_SBFP_PIM_sibling_is_not_training_or_success", [] {
    PrefetchConfig p; p.policy = "sbfp";
    Model m({}, nullptr, p); map_pages(m, 8);
    Request request{1, 0, 4096}; request.pim = true; request.pc = 0x9000; request.instruction = 77;
    request.known_instruction_vpns = {1, 2};
    one(m, request);
    check(m.prefetch_audit().empty() && m.prefetch_stats().known_demand_duplicate == 1,
          "PIM sibling address was admitted as an SBFP candidate");
    one(m, {2, 0, 8192});
    check(m.prefetch_stats().sbfp_sampler_hits == 0,
          "suppressed PIM sibling incorrectly trained the FDT sampler");
  });
  test("stage55_ATP_trains_only_on_real_STLB_misses", [] {
    PrefetchConfig p; p.policy = "atp"; p.atp_enable_init = 255; p.atp_select1_init = 63;
    Model m({}, nullptr, p); map_pages(m, 8);
    for (u64 vpn : {1, 3, 5}) {
      Request request{vpn, 0, vpn * 4096}; request.pc = 0x4000;
      check(m.submit(request), "submit"); m.run();
      auto replies = m.take_completed();
      check(std::count_if(replies.begin(), replies.end(), [](const auto& reply) {
        return reply.kind == Kind::Demand;
      }) == 1, "ATP lost/duplicated demand completion");
    }
    check(m.prefetch_stats().atp_tlb_misses == 3 && !m.prefetch_audit().empty(),
          "ATP did not observe the demand STLB-miss stream");
    check(m.prefetch_audit()[0].source == "atp_h2p" && m.prefetch_audit()[0].va == 7 * 4096,
          "ATP H2P selection/prediction mismatch");
    const auto misses = m.prefetch_stats().atp_tlb_misses;
    one(m, {99, 0, 5 * 4096});
    check(m.prefetch_stats().atp_tlb_misses == misses,
           "ATP trained on an L1/STLB hit rather than a real STLB miss");
  });
  test("stage57_SBFP_filter_switch_controls_learning_and_same_instruction_use", [] {
    for (bool suppress : {true, false}) {
      PrefetchConfig p; p.policy = "sbfp"; p.fdt_threshold = 0;
      p.suppress_known_pim_pages = suppress;
      Model m({}, nullptr, p); map_pages(m, 3);
      const auto request = [](u64 vpn) {
        Request r{vpn, 0, vpn * 4096}; r.pim = true; r.pc = 0x9000; r.instruction = 77;
        r.known_instruction_vpns = {1, 2, 3}; return r;
      };
      one(m, request(1));
      one(m, request(2));
      check(m.prefetch_stats().sbfp_sampler_hits == (suppress ? 0u : 1u),
            "filter switch did not control sibling sampler learning");
      check(m.prefetch_stats().sbfp_installs == (suppress ? 0u : 1u),
            "learned sibling translation installation mismatch");
      m.stop_prefetch();
      auto response = one(m, request(3));
      check(response.path == (suppress ? "walk" : "pb"),
            "known not-yet-requested sibling translation was not usable");
      if (!suppress) {
        const auto& audit = m.prefetch_audit().at(0);
        check(audit.target_known_pim_page && audit.outcome == "timely" &&
              audit.first_use_same_pim_instruction && !audit.first_use_other_pim_instruction &&
              !audit.first_use_cpu, "same instruction PB consumer attribution mismatch");
      }
    }
  });
  test("stage57_ATP_filter_switch_controls_fake_queue_feedback", [] {
    for (bool suppress : {true, false}) {
      PrefetchConfig p; p.policy = "atp"; p.suppress_known_pim_pages = suppress;
      Model m({}, nullptr, p); map_pages(m, 3);
      for (u64 vpn : {1, 2}) {
        Request r{vpn, 0, vpn * 4096}; r.pim = true; r.pc = 0x9000; r.instruction = 77;
        r.known_instruction_vpns = {1, 2, 3}; one(m, r);
      }
      check(m.prefetch_audit().empty(), "cold ATP unexpectedly issued a real prefetch");
      check(m.prefetch_stats().atp_fpq_hits[2] == (suppress ? 0u : 1u) &&
            m.prefetch_stats().atp_enable_counter == (suppress ? 0u : 1u),
            "sibling fake queue prediction did not change ATP learning");
    }
  });
  test("stage57_known_footprint_is_not_consumer_identity", [] {
    PrefetchConfig p; p.policy = "next_page"; p.distance = 1; p.suppress_known_pim_pages = false;
    Model m({}, nullptr, p); map_pages(m, 2);
    Request trigger{1, 0, 4096}; trigger.pim = true; trigger.instruction = 77;
    trigger.known_instruction_vpns = {1, 2};
    demand(m, trigger); m.stop_prefetch();
    one(m, {2, 0, 8192});
    Request later{3, 0, 8192}; later.pim = true; later.instruction = 77;
    check(one(m, later).path == "l1", "later sibling did not use the promoted translation");
    const auto& audit = m.prefetch_audit().at(0);
    check(audit.target_known_pim_page && audit.outcome == "timely" && audit.first_use_cpu &&
          !audit.first_use_same_pim_instruction && !audit.first_use_other_pim_instruction,
          "known footprint was incorrectly treated as same-instruction consumption");
  });
  test("stage57_late_prefetch_records_all_valid_first_group_consumers", [] {
    PrefetchConfig p; p.policy = "next_page"; p.distance = 1; p.suppress_known_pim_pages = false;
    Model m({}, nullptr, p); map_pages(m, 2);
    Request trigger{1, 0, 4096}; trigger.pim = true; trigger.instruction = 77;
    trigger.known_instruction_vpns = {1, 2}; check(m.submit(trigger), "trigger submit");
    for (unsigned i = 0; i < 40; ++i) m.tick();
    m.stop_prefetch();
    Request sibling{2, 0, 8192}; sibling.pim = true; sibling.instruction = 77;
    Request other{3, 0, 8192}; other.pim = true; other.instruction = 78;
    check(m.submit(sibling) && m.submit(other) && m.submit({4, 0, 8192}), "consumer submit");
    m.run();
    const auto& audit = m.prefetch_audit().at(0);
    check(audit.outcome == "late" && audit.first_use_same_pim_instruction &&
          audit.first_use_other_pim_instruction && audit.first_use_cpu,
          "merged first-use group attribution dropped a consumer");
  });
  test("stage57_filter_switch_does_not_change_CPU_admission", [] {
    for (bool suppress : {true, false}) {
      PrefetchConfig p; p.policy = "next_page"; p.distance = 1;
      p.suppress_known_pim_pages = suppress;
      Model m({}, nullptr, p); map_pages(m, 3);
      Request cpu{1, 0, 4096}; cpu.known_instruction_vpns = {1, 2};
      one(m, cpu);
      check(m.prefetch_stats().known_demand_duplicate == 1 && m.prefetch_audit().empty(),
            "PIM-only switch changed CPU known-page handling");
      demand(m, {2, 0, 8192});
      check(m.prefetch_stats().issued == 1 && !m.prefetch_audit().at(0).target_known_pim_page,
            "PIM-only switch changed ordinary CPU prefetch");
    }
  });
  test("stage56_matrix_base_stride_uses_only_PIM_matrix_bases", [] {
    PrefetchConfig p; p.policy = "pim_matrix_base_stride"; p.distance = 1;
    Model m({}, nullptr, p); map_pages(m, 12);
    const auto base = [](u64 tag, u64 vpn, bool matrix_base) {
      Request request{tag, 0, vpn * 4096};
      request.pc = 0x9000; request.instruction = tag; request.pim = true;
      request.pim_matrix_base = matrix_base;
      request.known_instruction_vpns = {vpn};
      return request;
    };
    demand(m, base(1, 1, true));
    demand(m, base(2, 10, false)); // same PC, but a matrix subaddress
    demand(m, base(3, 3, true));
    Request cpu{4, 0, 11 * 4096}; cpu.pc = 0x9000;
    demand(m, cpu);                // same PC, but a CPU demand
    demand(m, base(5, 5, true));
    check(m.prefetch_stats().base_observations == 3,
          "non-base or non-PIM demand contaminated matrix-base training");
    check(m.prefetch_stats().base_raw_predictions == 1 && m.prefetch_audit().size() == 1 &&
          m.prefetch_audit()[0].va == 7 * 4096 && m.prefetch_audit()[0].target_occurrence == 3,
          "matrix-base stride/target occurrence mismatch");
    demand(m, base(6, 7, true));
    const auto& stats = m.prefetch_stats();
    check(stats.base_evaluated == 1 && stats.base_correct == 1 && stats.base_timely == 1 &&
          stats.base_wrong == 0 && stats.base_late == 0,
          "correct prefetched base was not semantically timely");
    check(m.prefetch_audit()[0].semantic_outcome == "correct_timely",
          "semantic audit did not preserve correct/timely classification");
  });
  test("stage56_matrix_base_accuracy_is_bound_to_intended_occurrence", [] {
    PrefetchConfig p; p.policy = "pim_matrix_base_stride"; p.distance = 1;
    Model m({}, nullptr, p); map_pages(m, 12);
    const auto base = [](u64 tag, u64 vpn) {
      Request request{tag, 0, vpn * 4096};
      request.pc = 0xa000; request.instruction = tag; request.pim = true;
      request.pim_matrix_base = true; request.known_instruction_vpns = {vpn};
      return request;
    };
    demand(m, base(1, 1)); demand(m, base(2, 3)); demand(m, base(3, 5));
    // Page 7 was translated by the prefetch, but occurrence 3 actually uses
    // page 8. It must remain a wrong address rather than becoming "useful"
    // because some unrelated demand happens to touch page 7 later.
    demand(m, base(4, 8));
    demand(m, base(5, 7));
    const auto& stats = m.prefetch_stats();
    check(stats.base_evaluated >= 1 && stats.base_wrong >= 1 && stats.base_correct == 0,
          "base address accuracy was not evaluated at the intended occurrence");
    check(m.prefetch_audit()[0].semantic_outcome == "wrong_address",
          "wrong base prediction was reclassified by a later page use");
  });
  test("stage56_matrix_base_semantic_late_is_prediction_time_based", [] {
    PrefetchConfig p; p.policy = "pim_matrix_base_stride"; p.distance = 1;
    Model m({}, nullptr, p); map_pages(m, 8);
    const auto base = [](u64 tag, u64 vpn) {
      Request request{tag, 0, vpn * 4096};
      request.pc = 0xb000; request.instruction = tag; request.pim = true;
      request.pim_matrix_base = true; request.known_instruction_vpns = {vpn};
      return request;
    };
    demand(m, base(1, 1)); demand(m, base(2, 3));
    check(m.submit(base(3, 5)), "third base submit");
    check(m.submit(base(4, 7)), "fourth base submit");
    m.run(); m.take_completed();
    const auto& stats = m.prefetch_stats();
    check(stats.base_evaluated == 1 && stats.base_correct == 1 && stats.base_timely == 0 &&
          stats.base_late == 1 && m.prefetch_audit()[0].semantic_outcome == "correct_late",
          "base prediction was called timely before its translation became ready");
  });
  unsigned failures = 0;
  for (auto& [name, body] : tests) {
    try { body(); std::cout << "PASS\t" << name << '\n'; }
    catch (const std::exception& e) { ++failures; std::cout << "FAIL\t" << name << '\t' << e.what() << '\n'; }
  }
  std::cout << "SUMMARY\t" << tests.size() << '\t' << failures << '\n';
  std::cout << "ANALYTICAL_COLD_CYCLES\t4KB=" << cold(baseline, 4) << "\t2MB=" << cold(baseline, 3) << "\t1GB=" << cold(baseline, 2) << '\n';
  return failures ? 1 : 0;
}
