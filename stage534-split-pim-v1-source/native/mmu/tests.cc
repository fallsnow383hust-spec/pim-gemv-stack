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
  test("stage522_pim_STLB_retains_L1_miss_latency_capacity_and_CPU_walk", [] {
    Config c; c.pim_perfect_stlb = true; c.stage522_diagnostics = true;
    c.l1_mshrs = 1; c.l1_ports = 4; c.ingress = 32;
    Model m(c); map_pages(m, 9);
    for (unsigned n = 1; n <= 8; ++n) {
      Request r{n, 0, n * 4096}; r.pim = true; check(m.submit(r), "submit");
    }
    m.run(); auto replies = m.take_completed();
    check(replies.size() == 8 && m.stats().walks == 0 && m.stats().l1_full_cycles > 0,
          "STLB control bypassed L1 MSHR or walked");
    for (const auto& r : replies) check(r.path == "stlb" && latency(r) >= c.l1.latency + c.stlb.latency,
                                      "STLB control bypassed finite lookup timing");
    check(one(m, {98, 0, 8 * 4096}).path == "l1", "normal STLB-hit L1 fill was suppressed");
    check(one(m, {99, 0, 9 * 4096}).path == "walk", "cold CPU-only STLB probe was forced");
    const auto& q = m.stats().stage522_waits[1];
    check(q.l1_request_wait.sum == q.l1_request_capacity_wait.sum + q.l1_request_noncapacity_wait.sum,
          "L1 request queue partition");
  });
  test("stage522_all_PTE_hit_preserves_all_levels_and_CPU_memory", [] {
    for (const auto* level : {"l1d", "l2", "llc"}) {
      Config c; c.pim_all_pte_hit = level; c.pim_all_pte_hit_latency = 7;
      Model m(c); map_pages(m, 2);
      Request r{1, 0, 4096}; r.pim = true; auto p = one(m, r);
      const unsigned index = std::string(level) == "l1d" ? 0 : std::string(level) == "l2" ? 1 : 2;
      check(p.path == "walk" && m.stats().pte_references == 4 &&
            m.stats().pim_all_pte_hit_transactions[index] == 4 &&
            m.stats().memory_latency_sum == 28, "all-descriptor control skipped real walk levels");
      m.clear_translation_caches();
      const auto before = m.stats().pim_all_pte_hit_transactions;
      auto cpu = one(m, {2, 0, 8192});
      check(cpu.path == "walk" && latency(cpu) >= c.memory_latency * 4 &&
            before == m.stats().pim_all_pte_hit_transactions, "PTE oracle escaped PIM scope");
    }
  });
  test("stage522_STLB_wait_partition_and_independent_holders", [] {
    Config c; c.stage522_diagnostics = true; c.l1_mshrs = 12; c.stlb_mshrs = 1;
    c.l1_ports = 4; c.ingress = 32; c.memory_latency = 50;
    Model m(c); map_pages(m, 10);
    for (unsigned n = 1; n <= 10; ++n) {
      Request r{n, 0, n * 4096}; r.pim = true; check(m.submit(r), "submit");
    }
    m.run(); m.take_completed(); const auto& q = m.stats().stage522_waits[1];
    check(q.stlb_operation_wait.count == 10 && q.stlb_holder_time.count == 10 &&
          q.stlb_operation_capacity_wait.sum > 0 &&
          q.stlb_operation_wait.sum == q.stlb_operation_capacity_wait.sum + q.stlb_operation_noncapacity_wait.sum,
          "STLB wait partition or holder population");
    check(q.stlb_holder_time.sum == m.stats().stlb_occupancy_sum, "STLB slot-cycle conservation");
  });
  test("stage522_pc_role_stride_has_separate_matrix_vector_history", [] {
    PrefetchConfig p; p.policy = "pc_role_stride"; p.scope = "pim"; p.distance = 1;
    Model m({}, nullptr, p); map_pages(m, 80);
    for (unsigned n = 1; n <= 3; ++n) for (unsigned role : {1u, 2u}) {
      Request r{n * 10 + role, 0, (n + (role == 2 ? 40 : 0)) * 4096};
      r.pim = true; r.pc = 0x100; r.instruction = n; r.operand_role = role;
      demand(m, r);
    }
    bool matrix = false, vector = false;
    for (const auto& a : m.prefetch_audit()) {
      check(a.trigger_pim && a.pc == 0x100, "wrong training provenance");
      matrix |= a.operand_role == 1 && a.va == 4 * 4096;
      vector |= a.operand_role == 2 && a.va == 44 * 4096;
    }
    check(matrix && vector, "operand streams contaminated each other");
  });
  Config baseline = argc == 3 && std::string(argv[1]) == "--config" ? Config::read(argv[2]) : Config{};
  const auto check_rootcause = [](const Model& m) {
    const auto& s = m.stats(); const auto& d = s.rootcause;
    u64 held = 0, congested = 0, requests = 0, merges = 0, stages_held = 0, stages_full = 0;
    for (unsigned o = 0; o < 3; ++o) {
      for (unsigned st = 3; st < 14; ++st) {
        stages_held += d.stage_cycles[o][st]; stages_full += d.congested_stage_cycles[o][st];
      }
      for (unsigned p = 0; p < 5; ++p) {
        held += d.holder_time[o][p].sum; congested += d.holder_congested_time[o][p].sum;
        const auto& r = d.requests[o][p]; requests += r.completed; merges += r.merged;
        if (p == 1 || p == 2 || p == 3) {
          check(r.before_l1_miss.count == r.completed && r.l1_miss_wait.count == r.completed &&
                r.after_acquire_or_merge.count == r.completed, "request phase counts mismatch");
          check(r.service_sum == r.before_l1_miss.sum + r.l1_miss_wait.sum + r.after_acquire_or_merge.sum,
                "request service partition mismatch");
        }
        for (const auto* h : {&d.holder_time[o][p], &d.holder_congested_time[o][p],
                             &r.before_l1_miss, &r.l1_miss_wait, &r.after_acquire_or_merge}) {
          u64 n = 0; for (auto b : h->bins) n += b;
          check(n == h->count, "histogram count mismatch");
        }
      }
    }
    u64 full = 0; for (auto n : d.congested_post_stlb_miss_holders) full += n;
    check(full == s.l1_full_cycles, "congestion mixture count mismatch");
    check(held == s.l1_occupancy_sum && stages_held == held, "holder residency mismatch");
    check(congested == stages_full, "congested holder stage mismatch");
    check(requests == s.completed && merges == s.request_merges, "request/merge conservation");
  };
  test("stage518_stlb_hit_only_congestion", [check_rootcause] {
    Config c; c.l1_ports = 4; c.ingress = 64;
    Model m(c); map_pages(m, 12);
    for (u64 n = 1; n <= 12; ++n) one(m, {n, 0, n * 4096});
    m.clear_translation_caches(true, false, false, false);
    const auto before = m.stats().rootcause;
    const u64 full_before = m.stats().l1_full_cycles;
    for (u64 n = 1; n <= 12; ++n) {
      Request r{n + 100, 0, n * 4096}; r.pim = true; check(m.submit(r), "submit");
    }
    m.run(); auto replies = m.take_completed();
    check(replies.size() == 12 && std::all_of(replies.begin(), replies.end(), [](auto& r) { return r.path == "stlb"; }),
          "primed batch did not use STLB");
    const auto& d = m.stats().rootcause;
    const u64 full = m.stats().l1_full_cycles - full_before;
    check(full > 0 && d.congested_post_stlb_miss_holders[0] - before.congested_post_stlb_miss_holders[0] == full,
          "STLB-only congestion classified as slow");
    check(d.holder_time[1][1].count == 12 && d.holder_time[1][1].sum == 12 * c.stlb.latency,
          "STLB hold duration differs from lookup latency");
    check(d.holder_congested_time[1][1].sum == c.l1_mshrs * full, "full slot-cycle identity");
    check(d.requests[1][1].l1_miss_wait.sum > 0, "missing STLB request admission wait");
    check_rootcause(m);
  });
  test("stage518_walk_congestion_and_cpu_pim_merge", [check_rootcause] {
    Config c; c.memory_latency = 100; c.l1_ports = 4; c.ingress = 64;
    Model m(c); map_pages(m, 10);
    for (u64 n = 1; n <= 10; ++n) {
      Request r{n, 0, n * 4096}; r.pim = n != 1; check(m.submit(r), "submit");
    }
    Request merged{100, 0, 4096}; merged.pim = true; check(m.submit(merged), "merge submit");
    m.run(); m.take_completed();
    const auto& s = m.stats(); const auto& d = s.rootcause;
    u64 slow = 0; for (unsigned i = 1; i < 17; ++i) slow += d.congested_post_stlb_miss_holders[i];
    check(slow > 0, "walk-held congestion missing");
    check(d.requests[1][3].merged == 1 && d.holder_time[0][3].count == 1 && d.holder_time[1][3].count == 9,
          "merge changed immutable owner or allocated a holder");
    check(d.holder_congested_time[0][3].sum + d.holder_congested_time[1][3].sum == c.l1_mshrs * s.l1_full_cycles,
          "walk full slot-cycle identity");
    check_rootcause(m);
  });
  test("stage514_pim_L1_hit_keeps_CPU_cold_and_L1_latency", [] {
    Config c; c.pim_perfect_l1 = true; c.l1.latency = 3;
    Model m(c); map_pages(m, 2);
    Request r{1, 0, 4096 + 23}; r.pim = true;
    auto p = one(m, r);
    check(p.path == "l1" && !p.fault && p.pa == 0x100000000ULL + 23 && latency(p) == 3,
          "PIM did not retain real L1 latency/mapping");
    check(m.stats().walks == 0, "PIM generated a walk");
    auto cpu = one(m, {2, 0, 4096 + 23});
    check(cpu.path == "walk" && m.stats().walks == 1, "PIM oracle warmed/bypassed CPU translation");
    check(one(m, {3, 0, 4096 + 23}).path == "l1", "CPU normal TLB fill was lost");
  });
  test("stage514_pim_L1_hit_keeps_finite_lookup_ports", [] {
    Config c; c.pim_perfect_l1 = true; c.l1.latency = 3; c.l1_ports = 1;
    Model m(c); map_pages(m, 3);
    for (u64 n = 1; n <= 3; ++n) { Request r{n, 0, n * 4096}; r.pim = true; check(m.submit(r), "submit"); }
    m.run(); auto replies = m.take_completed();
    check(replies.size() == 3 && latency(replies[0]) == 3 && latency(replies[1]) == 4 &&
          latency(replies[2]) == 5 && m.stats().walks == 0, "PIM bypassed lookup arbitration");
  });
  test("stage514_pim_L1_hit_retains_faults_ASIDs_and_page_sizes", [] {
    for (unsigned shift : {12u, 21u, 30u}) {
      Config c; c.pim_perfect_l1 = true; Model m(c);
      m.map({7, 1ULL << shift, 8ULL << 30, shift, true, false});
      Request r{1, 7, (1ULL << shift) + 63}; r.pim = true;
      auto p = one(m, r); check(!p.fault && p.pa == (8ULL << 30) + 63 && p.page_shift == shift, "mapping");
      r.write = true; check(one(m, r).fault, "write permission bypass");
      r.write = false; r.asid = 8; check(one(m, r).fault, "ASID bypass");
      r.asid = 7; r.va = 0x0000800000000000ULL; check(one(m, r).fault, "canonical check bypass");
      check(m.stats().walks == 0, "fault control unexpectedly walked");
    }
  });
  test("stage515_PIM_perfect_PWC_reads_only_leaf_and_does_not_warm_CPU_PWC", [] {
    Config c; c.pim_perfect_pwc = true;
    Model m(c); map_pages(m, 2);
    Request p{1, 0, 4096 + 23}; p.pim = true;
    auto reply = one(m, p);
    check(!reply.fault && reply.path == "walk" && m.stats().pte_references == 1 &&
          m.stats().pim_perfect_pwc_walks == 1, "PIM perfect-PWC did not retain one leaf read");
    const auto& psc = m.stats().psc_by_demand_consumer[1];
    check(psc.queries == 1 && psc.level_hits == std::array<u64, 3>{1, 1, 1} &&
          psc.deepest_hits == std::array<u64, 3>{0, 0, 1}, "forced PWC hit attribution is wrong");
    auto cpu = one(m, {2, 0, 8192 + 23});
    check(!cpu.fault && m.stats().pte_references == 5,
          "PIM perfect-PWC incorrectly warmed or bypassed the CPU walk");
  });
  test("stage531_PWC_oracle_preserves_real_hit_LRU_at_every_level", [] {
    for (unsigned target = 0; target < 3; ++target) for (bool oracle : {false, true}) {
      Config c; c.pim_perfect_pwc = oracle; c.psc[target] = {2, 2, 2};
      // Deeper levels must not hide the target level's replacement decision.
      for (unsigned i = target + 1; i < 3; ++i) c.psc[i] = {1, 1, 2};
      Model m(c); const unsigned shift = 39 - 9 * target;
      const u64 A = 0x1000, B = (1ULL << shift) + A, C = (2ULL << shift) + A;
      const u64 pa = 0x100000000ULL;
      m.map({0, A, pa, 12}); m.map({0, B, pa + 4096, 12}); m.map({0, C, pa + 8192, 12});
      const std::array<u64, 5> addresses{A, B, A, C, A};
      for (unsigned i = 0; i < addresses.size(); ++i) {
        // Test-only reset while idle: force a walk, retaining all finite PWCs.
        m.clear_translation_caches(true, true, true, false);
        const auto refs = m.stats().pte_references;
        Request r{i + 1, 0, addresses[i] + 23}; r.pim = i == 2;
        auto reply = one(m, r);
        const u64 expected_pa = pa + (i == 1 ? 4096 : i == 3 ? 8192 : 0) + 23;
        check(!reply.fault && reply.path == "walk" && reply.pa == expected_pa,
              "PWC LRU regression changed a translation");
        if (i == 2 && oracle)
          check(m.stats().pte_references - refs == 1, "PWC oracle lost its real leaf read");
        if (i == 4)
          check(m.stats().pte_references - refs == 3 - target,
                "PIM hit failed to refresh a real finite-PWC entry before CPU replacement");
      }
    }
  });
  test("stage531_PWC_shallow_hit_completes_deeper_miss_without_finite_insert", [] {
    Config c; c.pim_perfect_pwc = true; c.psc[2] = {1, 1, 2};
    Model m(c); const u64 A = 4096, B = (1ULL << 21) + 4096, pa = 0x100000000ULL;
    m.map({0, A, pa, 12}); m.map({0, B, pa + 4096, 12});
    check(one(m, {1, 0, A}).pa == pa, "CPU warm-up mapping");
    m.clear_translation_caches(true, true, true, false);
    const auto before = m.stats().pte_references;
    Request pim{2, 0, B + 23}; pim.pim = true; auto result = one(m, pim);
    check(!result.fault && result.pa == pa + 4096 + 23 &&
          m.stats().pte_references == before + 1,
          "real shallow PWC hit prevented synthetic deeper hit");
    const auto& psc = m.stats().psc_by_demand_consumer[1];
    check(psc.queries == 1 && psc.level_hits == std::array<u64, 3>{1, 1, 1} &&
          psc.deepest_hits == std::array<u64, 3>{0, 0, 1}, "effective PWC hit masks changed");
    m.clear_translation_caches(true, true, true, false);
    const auto a_refs = m.stats().pte_references;
    check(one(m, {3, 0, A}).pa == pa && m.stats().pte_references == a_refs + 1,
          "synthetic deeper hit evicted the existing finite-PWC entry");
    m.clear_translation_caches(true, true, true, false);
    const auto b_refs = m.stats().pte_references;
    check(one(m, {4, 0, B}).pa == pa + 4096 && m.stats().pte_references == b_refs + 2,
          "synthetic deeper hit inserted a new finite-PWC entry for CPU");
  });
  test("stage531_PWC_real_leaf_memory_backpressure_and_TLB_refill_all_page_sizes", [] {
    for (unsigned shift : {12u, 21u, 30u}) {
      Config c; c.pim_perfect_pwc = true; ManualMemory port; port.accepting = false;
      Model m(c, &port); const u64 va = 1ULL << shift, pa = 8ULL << 30;
      m.map({7, va, pa, shift, true, false});
      Request pim{1, 7, va + 23}; pim.pim = true; check(m.submit(pim), "submit");
      for (unsigned n = 0; n < 100; ++n) m.tick();
      check(!m.idle() && port.issued.empty() && m.take_completed().empty() &&
            m.stats().pte_references == 0, "PWC oracle bypassed memory-port backpressure");
      port.accepting = true;
      for (unsigned n = 0; n < 100 && port.issued.empty(); ++n) m.tick();
      check(port.issued.size() == 1 && m.stats().pte_references == 1,
            "PWC oracle must issue exactly one real leaf descriptor read");
      for (unsigned n = 0; n < 100; ++n) m.tick();
      check(!m.idle() && m.take_completed().empty(), "PWC oracle completed before real memory response");
      port.completed.push_back(port.issued.front());
      for (unsigned n = 0; n < 100 && !m.idle(); ++n) m.tick();
      auto replies = m.take_completed();
      check(m.idle() && replies.size() == 1 && !replies[0].fault &&
            replies[0].pa == pa + 23 && replies[0].page_shift == shift,
            "real leaf response mapping/page size");
      check(one(m, {2, 7, va + 23}).path == "l1", "PWC walk did not fill L1 TLB");
      m.clear_translation_caches(true, false, true, false);
      check(one(m, {3, 7, va + 23}).path == "stlb", "PWC walk did not fill STLB");
      check(one(m, {4, 7, va + 23}).path == "l1", "STLB return did not refill L1 TLB");
      check(port.issued.size() == 1, "TLB refill checks unexpectedly accessed PTE memory");
    }
  });
  test("stage531_PWC_oracle_retains_leaf_permissions_ASIDs_and_faults", [] {
    for (unsigned shift : {12u, 21u, 30u}) {
      Config c; c.pim_perfect_pwc = true; Model m(c);
      const u64 va = 1ULL << shift, pa = 8ULL << 30;
      m.map({7, va, pa, shift, true, false});
      Request pim{1, 7, va + 23}; pim.pim = true; pim.write = true;
      check(one(m, pim).fault && m.stats().pte_references == 1,
            "PWC oracle bypassed read-only leaf permissions or its memory read");
      pim.tag = 2; pim.write = false; auto read = one(m, pim);
      check(!read.fault && read.pa == pa + 23 && read.page_shift == shift, "valid mapping after write fault");
      pim.tag = 3; pim.asid = 8; check(one(m, pim).fault, "PWC oracle bypassed ASID");
      pim.tag = 4; pim.asid = 7; pim.va = 0x0000800000000000ULL;
      check(one(m, pim).fault, "PWC oracle bypassed canonical-address validation");
      pim.tag = 5; pim.va = va + (1ULL << shift);
      check(one(m, pim).fault, "PWC oracle created an absent leaf mapping");
    }
  });
  test("stage515_PIM_leaf_PTE_L1_hit_only_bypasses_the_final_descriptor", [] {
    Config c; c.pim_leaf_pte_l1_hit = true; c.pim_leaf_pte_l1_hit_latency = 3;
    ManualMemory port; Model m(c, &port); map_pages(m, 2);
    const auto drive = [&](Request request) {
      check(m.submit(request), "submit");
      std::size_t returned = port.issued.size();
      for (unsigned cycle = 0; cycle < 1000 && !m.idle(); ++cycle) {
        while (returned < port.issued.size()) port.completed.push_back(port.issued[returned++]);
        m.tick();
      }
      check(m.idle(), "external-memory counterfactual did not drain");
      auto replies = m.take_completed(); check(replies.size() == 1 && !replies[0].fault, "response");
    };
    Request p{1, 0, 4096 + 7}; p.pim = true; drive(p);
    check(port.issued.size() == 3 && m.stats().pte_references == 4 &&
          m.stats().pim_leaf_pte_l1_hits == 1, "non-leaf traffic or forced leaf hit count changed");
    m.clear_translation_caches();
    drive({2, 0, 8192 + 7});
    check(port.issued.size() == 7 && m.stats().pim_leaf_pte_l1_hits == 1,
          "CPU leaf PTE was incorrectly forced to hit");
  });
  test("stage516_PIM_leaf_PTE_L2_and_LLC_hits_use_selected_latency", [] {
    const auto run = [](bool l2) {
      Config c; c.memory_latency = 2;
      c.pim_leaf_pte_l2_hit = l2; c.pim_leaf_pte_llc_hit = !l2;
      c.pim_leaf_pte_l2_hit_latency = 7; c.pim_leaf_pte_llc_hit_latency = 13;
      Model m(c); map_pages(m, 1);
      Request r{1, 0, 4096 + 7}; r.pim = true;
      auto reply = one(m, r);
      const auto& s = m.stats();
      check(s.pte_references == 4 && s.pim_leaf_pte_l1_hits == 0,
            "L2/LLC leaf-PTE control changed non-leaf traffic or L1 attribution");
      check((l2 && s.pim_leaf_pte_l2_hits == 1 && s.pim_leaf_pte_llc_hits == 0) ||
            (!l2 && s.pim_leaf_pte_l2_hits == 0 && s.pim_leaf_pte_llc_hits == 1),
            "L2/LLC leaf-PTE hit attribution is wrong");
      return latency(reply);
    };
    check(run(false) - run(true) == 6, "selected leaf-PTE cache latency was not applied exactly");
  });
  test("stage514_pim_only_CPU_stream_does_not_train_or_trigger", [] {
    for (const auto* policy : {"pc_stride", "atp_sbfp"}) {
      PrefetchConfig p; p.policy = policy; p.scope = "pim"; p.atp_enable_init = 255;
      Model m({}, nullptr, p); map_pages(m, 8);
      for (u64 n : {1, 3, 5}) { Request r{n, 0, n * 4096}; r.pc = 0x9000; demand(m, r); }
      check(m.prefetch_stats().candidates == 0 && m.prefetch_audit().empty() &&
            m.prefetch_stats().atp_tlb_misses == 0 && m.prefetch_stats().sbfp_lines == 0 &&
            m.prefetch_stats().sbfp_sampler_hits == 0, "CPU trained/triggered PIM-only predictor");
    }
  });
  test("stage514_pim_stride_ignores_CPU_same_PC_history", [] {
    PrefetchConfig p; p.policy = "pc_stride"; p.scope = "pim"; p.distance = 1;
    Model m({}, nullptr, p);
    for (u64 n : {1, 20, 3, 40, 5}) {
      Request r{n, 0, n * 4096}; r.pc = 0x9000; r.pim = n < 10; check(m.submit(r), "submit");
    }
    check(m.prefetch_audit().size() == 1 && m.prefetch_audit()[0].va == 7 * 4096 &&
          m.prefetch_audit()[0].trigger_pim, "CPU history polluted PIM stride");
  });
  test("stage514_CPU_led_merged_walk_preserves_PIM_ATP_trigger", [] {
    PrefetchConfig p; p.policy = "atp_sbfp"; p.scope = "pim";
    p.atp_enable_init = 255; p.atp_select2_init = 3;
    Model m({}, nullptr, p); map_pages(m, 8);
    Request cpu{1, 0, 4096}; cpu.pc = 0x1000;
    Request pim{2, 0, 4096}; pim.pim = true; pim.pc = 0x9000;
    check(m.submit(cpu) && m.submit(pim), "merged submit"); m.run();
    check(m.stats().request_merges > 0 && m.prefetch_stats().atp_tlb_misses == 1 &&
          !m.prefetch_audit().empty(), "merged PIM trigger was lost");
    for (const auto& a : m.prefetch_audit()) check(a.trigger_pim && a.pc == 0x9000, "CPU trigger leaked");
  });
  test("stage514_SBFP_CPU_feedback_does_not_train_PIM_FDT", [] {
    PrefetchConfig p; p.policy = "sbfp"; p.scope = "pim"; p.fdt_threshold = 0;
    Model m({}, nullptr, p); map_pages(m, 8);
    Request r{1, 0, 4096}; r.pim = true; one(m, r);
    one(m, {2, 0, 8192});
    check(m.prefetch_stats().sbfp_sampler_hits == 0 && m.prefetch_stats().sbfp_fdt[7] == 0,
          "CPU trained PIM sampler");
    m.clear_translation_caches(); r.tag = 3; r.va = 8192; one(m, r);
    check(m.prefetch_stats().sbfp_sampler_hits == 1 && m.prefetch_stats().sbfp_installs > 0, "PIM training lost");
    const auto fdt = m.prefetch_stats().sbfp_fdt; const auto hits = m.prefetch_stats().sbfp_pq_hits;
    check(one(m, {4, 0, 12288}).path == "pb", "CPU cannot consume shared PIM prefetch");
    check(m.prefetch_stats().sbfp_fdt == fdt && m.prefetch_stats().sbfp_pq_hits == hits,
          "CPU consumption trained PIM FDT");
    check(std::any_of(m.prefetch_audit().begin(), m.prefetch_audit().end(), [](const auto& a) {
      return a.first_use_cpu && a.outcome == "timely";
    }), "CPU indirect benefit not audited");
  });
  test("stage514_scopes_and_counterfactual_combinations_fail_closed", [] {
    PrefetchConfig p; p.scope = "typo"; rejects([&] { p.validate(); });
    p.scope = "pim"; p.policy = "pc_stride";
    Config c; c.pim_perfect_l1 = true; rejects([&] { Model m(c, nullptr, p); });
    c = {}; c.pim_perfect_pwc = true; rejects([&] { Model m(c, nullptr, p); });
    c = {}; c.pim_leaf_pte_l1_hit = true; rejects([&] { Model m(c, nullptr, p); });
    c = {}; c.pim_perfect_l1 = true; c.pim_perfect_pwc = true; rejects([&] { Model m(c); });
  });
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
      const auto& p = m.stats().psc_all;
      const unsigned deepest = (30 - shift) / 9;
      check(p.queries == 2 && p.all_misses == 1, "PSC query/miss counts");
      for (unsigned i = 0; i < 3; ++i) {
        check(p.level_hits[i] == (i <= deepest ? 1u : 0u), "PSC independent parallel hits");
        check(p.deepest_hits[i] == (i == deepest ? 1u : 0u), "PSC deepest hit attribution");
      }
      check(m.stats().psc_by_origin[0].queries == 2 && m.stats().psc_by_origin[1].queries == 0,
            "CPU-only PSC origin");
    });
  }
  test("psc_no_query_on_l1_or_stlb_hit", [=] {
    Model m(baseline); map_pages(m, 1); one(m); one(m);
    m.clear_translation_caches(true, false, false, false); one(m);
    check(m.stats().psc_all.queries == 1 && m.stats().psc_all.all_misses == 1,
          "TLB hits counted as PSC queries");
  });
  test("mapping_overlap_radix_preflight_is_atomic", [] {
    PageTable table;
    table.map({0, 0x3000, 0x100000000ULL, 12});
    rejects([&] { table.map({0, 0x3000, 0x200000000ULL, 12}); });
    rejects([&] { table.map({0, 0, 0x200000000ULL, 21}); });
    rejects([&] { table.map({0, 0, 0x200000000ULL, 30}); });
    // Rejections must not allocate tables or replace any descriptor.
    table.map({1, 0, 0x200000000ULL, 30});
    check(table.root(1) == table.root(0) + 4 * 4096, "failed map mutated allocation order");
    u64 node = table.root(0);
    for (unsigned shift : {39u, 30u, 21u, 12u}) {
      const auto d = table.read(node + ((0x3000ULL >> shift) & 511) * 8);
      check(d.present && d.leaf == (shift == 12), "failed map replaced a descriptor");
      node = d.address;
    }
    check(node == 0x100000000ULL, "failed map changed physical mapping");
    rejects([&] { table.map({1, 0x3000, 0x100000000ULL, 12}); });
    rejects([&] { table.map({1, 0x200000, 0x100000000ULL, 21}); });
    table.map({0, 0x2000, 0x100001000ULL, 12}); // Out-of-order, adjacent.
    table.map({0, 0x40000000, 0x40000000, 30});
    table.map({0, 0xffff800000000000ULL, 0x100002000ULL, 12});
    table.freeze();
    rejects([&] { table.map({2, 0, 0, 12}); });
  });
  test("mapping_large_reverse_order_radix_lookup", [] {
    PageTable table;
    constexpr u64 count = 100000;
    for (u64 i = count; i > 0; --i) table.map({7, i * 4096, 0x100000000ULL + i * 4096, 12});
    for (u64 i : {u64{1}, count / 2, count}) {
      u64 node = table.root(7);
      for (unsigned shift : {39u, 30u, 21u, 12u}) {
        const auto d = table.read(node + (((i * 4096) >> shift) & 511) * 8);
        check(d.present && d.leaf == (shift == 12), "large map radix path");
        node = d.address;
      }
      check(node == 0x100000000ULL + i * 4096, "large map PA mismatch");
    }
  });
  test("psc_lower_hit_without_upper_hit", [=] {
    Model m(baseline);
    for (u64 i = 0; i < 3; ++i) m.map({0, (i << 39) + 4096, (i + 1) << 20, 12});
    for (u64 i = 0; i < 3; ++i) one(m, {i, 0, (i << 39) + 4096});
    m.clear_translation_caches(true, true, true, false);
    auto before = m.stats().psc_all;
    one(m);
    const auto& after = m.stats().psc_all;
    check(after.queries == before.queries + 1 && after.all_misses == before.all_misses,
          "lower PSC hit mistaken for full miss");
    check(after.level_hits[0] == before.level_hits[0] &&
          after.level_hits[1] == before.level_hits[1] + 1 &&
          after.level_hits[2] == before.level_hits[2] + 1 &&
          after.deepest_hits[2] == before.deepest_hits[2] + 1, "independent PSC caches");
  });
  test("psc_origin_and_late_merged_consumers", [=] {
    for (bool pim_first : {false, true}) {
      Model m(baseline); map_pages(m, 1);
      Request a{1, 0, 4096}; a.pim = pim_first; check(m.submit(a), "submit");
      for (unsigned i = 0; i < 1000 && !m.stats().psc_all.queries; ++i) m.tick();
      check(m.stats().psc_all.queries == 1, "walk did not start");
      Request b{2, 0, 4100}; b.pim = !pim_first; check(m.submit(b), "submit");
      m.run(); check(m.take_completed().size() == 2, "merged responses");
      check(m.stats().request_merges == 1 && m.stats().psc_all.queries == 1, "merged double query");
      check(m.stats().psc_by_origin[pim_first ? 1 : 0].queries == 1 &&
            m.stats().psc_by_origin[pim_first ? 0 : 1].queries == 0, "origin changed after merge");
      check(m.stats().psc_by_demand_consumer[0].queries == 1 &&
            m.stats().psc_by_demand_consumer[1].queries == 1 &&
            m.stats().psc_shared_cpu_pim_walks == 1, "late consumer not attributed");
    }
  });
  test("psc_prefetch_origin_survives_demand_upgrade", [=] {
    Model m(baseline); map_pages(m, 1);
    check(m.submit({1, 0, 4096, Kind::Prefetch}), "submit");
    for (unsigned i = 0; i < 1000 && !m.stats().psc_all.queries; ++i) m.tick();
    check(m.stats().psc_all.queries == 1, "walk did not start");
    Request r{2, 0, 4100}; r.pim = true; check(m.submit(r), "submit");
    m.run(); check(m.take_completed().size() == 2, "responses");
    check(m.stats().psc_by_origin[2].queries == 1 && m.stats().psc_by_origin[1].queries == 0 &&
          m.stats().psc_by_demand_consumer[1].queries == 1, "prefetch mislabeled as CPU/PIM query");
  });
  test("psc_asid_and_fault_counts", [=] {
    Model m(baseline); m.map({1, 4096, 0x100000, 12}); m.map({2, 4096, 0x200000, 12});
    one(m, {1, 1, 4096});
    Request p{2, 2, 4096}; p.pim = true; one(m, p);
    check(m.stats().psc_all.all_misses == 2 && m.stats().psc_by_origin[1].all_misses == 1,
          "PSC cross-ASID alias");
    check(one(m, {3, 3, 4096}).fault, "missing root must fault");
    check(m.stats().psc_all.queries == 3 && m.stats().psc_all.all_misses == 3 &&
          m.stats().psc_by_demand_consumer[0].queries == 2, "faulting probe missing");
  });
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
      check(s.walk_launch_nonincreasing == 0, "more than one walk started per cycle");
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
