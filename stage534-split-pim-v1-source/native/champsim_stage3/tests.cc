#include "runner.h"
#include "stage522_metrics.h"
#include "translation_accounting.h"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <stdexcept>

namespace pim::ooo {
namespace {
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
Workload base_workload() {
  Workload w; w.mappings.push_back({0, 0x200000, 0x800000, 21}); return w;
}
ooo_model_instr pim(u64 id, unsigned pair = 0, unsigned cols = 32) {
  auto instr = instruction(id, Kind::Pim, {128, 129, 130, 64 + static_cast<int>(2 * pair), 65 + static_cast<int>(2 * pair)},
                           {64 + static_cast<int>(2 * pair), 65 + static_cast<int>(2 * pair)});
  auto& r = *instr.pim_record; r.address_sources = 3; r.matrix = 0x200000; r.vector = 0x210000; r.stride = 4096; r.valid_k = cols;
  return instr;
}
Config ideal(unsigned latency = 32) { Config c; c.ideal_translation = true; c.latency = latency; return c; }
Config address_order(unsigned latency = 32) {
  auto c = ideal(latency); c.memory_ordering = "address_disambiguated_ideal_coherence"; return c;
}
ooo_model_instr cpu_memory(u64 id, Kind kind, u64 va, unsigned bytes, int data_reg = 80, int address_reg = 131) {
  auto op = kind == Kind::Store ? instruction(id, kind, {address_reg, data_reg}, {}) :
    instruction(id, kind, {address_reg}, {data_reg});
  auto& r = *op.pim_record; r.address_sources = 1; r.cpu_va = va; r.cpu_bytes = bytes;
  return op;
}
u64 data_completed(const Record& r) {
  check(!r.data_accesses.empty(), "expected real hierarchy data accesses");
  u64 last = 0;
  for (const auto& a : r.data_accesses) {
    check(a.completed != NEVER, "data response missing"); last = std::max(last, a.completed);
  }
  return last;
}
u64 data_submitted(const Record& r) {
  check(!r.data_accesses.empty(), "expected real hierarchy data accesses");
  u64 first = NEVER;
  for (const auto& a : r.data_accesses) first = std::min(first, a.submitted);
  check(first != NEVER, "data submission missing"); return first;
}
MemoryConfig small_hierarchy() {
  MemoryConfig c; c.enabled = true;
  c.l1d = {16, 4, 8, 2, 1, 2, 2}; c.l2 = {32, 4, 16, 4, 1, 2, 2}; c.llc = {64, 8, 32, 8, 1, 2, 2};
  c.rows = 1024; c.columns = 1024; c.ranks = 1; c.bankgroups = 4; c.banks = 4; c.refreshes = 1024;
  c.trp = c.trcd = c.tcas = 4; c.tras = 8; return c;
}
void drive(mmu::Model& mmu, SharedHierarchy& hierarchy) {
  for (unsigned cycle = 0; cycle < 100000 && !mmu.idle(); ++cycle) { hierarchy.tick(); mmu.tick(); }
  check(mmu.idle(), "shared hierarchy MMU did not drain");
}
Config split_config(unsigned capacity = 64) {
  Config c; c.execution_model = "bounded_v2"; c.inflight = capacity;
  c.bounded_backend.max_inflight = capacity; c.bounded_backend.split_accumulator = true;
  c.bounded_backend.compute_interval = 96; c.pim_address_mode = "matrix_base_vector";
  c.ideal_translation = true; c.memory_ordering = "address_disambiguated_ideal_coherence";
  return c;
}
}
int self_test() {
  std::vector<std::pair<std::string, std::function<void()>>> tests;
  auto test = [&](std::string name, std::function<void()> body) { tests.emplace_back(std::move(name), std::move(body)); };
  test("stage534_partial_product_before_accumulator_no_early_consumer", [] {
    auto w=base_workload();
    auto producer=instruction(1,Kind::Alu,{}, {64,65}); producer.pim_record->alu_latency=400;
    w.instructions={producer,pim(2),instruction(3,Kind::Alu,{64,65},{90})};
    auto r=simulate(std::move(w),split_config(),{},{},small_hierarchy());
    const auto& p=*r.records[1]; const auto& t=*p.bounded_ticket;
    check(p.issued < r.records[0]->completed && t.return_done < r.records[0]->completed, "independent multiply waited for accumulator");
    check(t.merge_start >= p.data_ready && p.data_ready >= r.records[0]->completed, "addition used unavailable accumulator");
    check(r.records[2]->issued >= p.completed && p.completed >= t.merge_done, "consumer observed only partial product");
    check(r.summary.at("retired")==3 && r.summary.at("translation_bottleneck").at("pim_instructions")==1, "internal stages changed architectural instruction counts");
    check(r.summary["bounded_backend"]["counters"]["accumulator_wait"].get<u64>()>0, "accumulator wait not attributed");
  });
  test("stage534_multiple_products_preserve_accumulator_versions", [] {
    auto w=base_workload(); auto producer=instruction(1,Kind::Alu,{}, {64,65}); producer.pim_record->alu_latency=700;
    w.instructions={producer,pim(2),pim(3),pim(4),instruction(5,Kind::Alu,{64,65},{90})};
    auto r=simulate(std::move(w),split_config(),{},{},small_hierarchy());
    for(unsigned i=1;i<=3;++i) {
      check(r.records[i]->bounded_ticket->return_done < r.records[0]->completed, "partial product chain unnecessarily serialized");
      check(r.records[i]->bounded_ticket->merge_start >= r.records[i-1]->completed, "wrong accumulator generation");
    }
    check(r.records[4]->issued >= r.records[3]->completed, "chain consumer woke early");
  });
  test("stage534_inorder_reservation_prevents_product_capacity_deadlock", [] {
    auto w=base_workload(); auto producer=instruction(1,Kind::Alu,{}, {128}); producer.pim_record->alu_latency=500;
    auto young=pim(3); young.source_registers={131,132,133,64,65};
    auto younger=pim(4); younger.source_registers={131,132,133,64,65};
    w.instructions={producer,pim(2),young,younger};
    auto r=simulate(std::move(w),split_config(2),{},{},small_hierarchy());
    check(r.records[2]->issued < r.records[1]->issued, "test did not create out-of-order product arrival");
    check(r.records[2]->bounded_ticket->merge_start >= r.records[1]->completed, "younger result used wrong accumulator");
    check(r.summary["retired"]==4 && r.summary["bounded_backend"]["product_slots"]["peak_reserved"]==2, "reservation capacity or drain failed");
    check(r.summary["bounded_backend"]["product_slots"]["capacity_block_cycles"].get<u64>()>0, "missing dispatch backpressure");
  });
  test("stage534_input_store_still_gates_partial_product", [] {
    auto w=base_workload(); auto producer=instruction(1,Kind::Alu,{}, {80}); producer.pim_record->alu_latency=200;
    w.instructions={producer,cpu_memory(2,Kind::Store,0x210000,64),pim(3)};
    auto r=simulate(std::move(w),split_config(),{},{},small_hierarchy());
    check(r.records[2]->issued>=data_completed(*r.records[1]), "multiply read input before producer store became visible");
  });
  test("stage534_actual_lookup_vs_merged_requests_and_roles", [] {
    mmu::Config c; c.l1_ports=8; c.ingress=16; c.max_waiters=16;
    mmu::Model m(c); m.map({1,0x200000,0x800000,12});
    for(unsigned i=0;i<8;++i) { mmu::Request q{i,1,0x200000+64*i}; q.pim=true; q.operand_role=i%2+1; check(m.submit(q),"request admission"); }
    m.run(); const auto& a=m.stats().accounting;
    check(a.completed_walks[1]+a.completed_walks[2]==1 && a.walk_path[1]+a.walk_path[2]==8 &&
      a.merged_walk_path[1]+a.merged_walk_path[2]==7, "walk/request conservation failed");
    check(a.lookups[1][0].tag_lookups+a.lookups[2][0].tag_lookups==8 &&
      a.lookups[1][1].tag_lookups+a.lookups[2][1].tag_lookups==1, "merged waiter fabricated STLB lookup");
    auto j=accounting::report(a,a,10);
    check(j["by_owner"]["pim_matrix"]["requests"]==0 && j["by_owner"]["pim_vector"]["stlb"]["tag_misses"]==0, "warmup subtraction failed");
  });
  test("stage534_pte_physical_returns_and_shared_consumer_cohorts", [] {
    SharedHierarchy h(small_hierarchy()); mmu::Config c; c.l1_ports=2; mmu::Model m(c,&h);
    m.map({1,0x200000,0x800000,12});
    mmu::Request p{1,1,0x200000}; p.pim=true;p.operand_role=1;
    check(m.submit(p) && m.submit({2,1,0x200040}),"shared admission"); drive(m,h);
    const auto& a=m.stats().accounting;
    u64 total=0,pim=0,cpu=0,shared=0;
    for(unsigned l=0;l<6;++l) { for(unsigned o=0;o<5;++o) total+=a.pte_transactions[o][l];
      pim+=a.pte_pim_consumers[l];cpu+=a.pte_cpu_consumers[l];shared+=a.pte_shared_consumers[l]; }
    check(total==h.stats().pte_completed && total==m.stats().memory_transactions, "physical PTE transaction counted multiple times");
    check(total>0 && pim==total && cpu==total && shared==total, "shared PIM/CPU beneficiary accounting lost");
    check(a.pte_transactions[1][4]==0 && a.pte_transactions[1][5]==0, "real hierarchy used timer/unknown service attribution");
  });
  test("stage534_oracle_bypass_not_claimed_as_real_tag_hit", [] {
    for(bool normal : {false,true}) {
      mmu::Config c;c.pim_perfect_l1=true;c.tlb_oracle_normal_lookup=normal;mmu::Model m(c);
      m.map({1,0x200000,0x800000,12});mmu::Request p{1,1,0x200000};p.pim=true;p.operand_role=1;
      check(m.submit(p),"oracle admission");m.run();const auto& a=m.stats().accounting.lookups[1][0];
      check(a.probes==1 && a.effective_hits==1 && a.tag_hits==0 && a.tag_lookups==unsigned(normal) &&
        a.oracle_bypasses==unsigned(!normal) && a.oracle_resolved_misses==unsigned(normal),"oracle mislabeled natural lookup/hit");
    }
  });
  test("stage522_prefetch_role_metrics_nonempty_and_measurement_boundary", [] {
    std::deque<mmu::PrefetchAudit> audits;
    check(stage522::prefetch_roles(audits).is_object() && stage522::prefetch_roles(audits).empty(),
          "empty role statistics changed");
    mmu::PrefetchAudit a; a.instruction = 8; a.operand_role = 1; a.outcome = "timely"; a.issued = 10;
    audits.push_back(a);
    a.instruction = 9; audits.push_back(a);
    a.instruction = 10; a.operand_role = 2; a.outcome = "invalid"; a.issued = ~u64{0}; audits.push_back(a);
    a.instruction = 11; a.operand_role = 0; a.outcome = "unused"; a.issued = 20; audits.push_back(a);
    a.instruction = 12; a.operand_role = 99; audits.push_back(a);
    auto whole = stage522::prefetch_roles(audits);
    check(whole["matrix"]["timely"] == 2 && whole["matrix"]["issued"] == 2,
          "first matrix role or repeated count lost");
    check(whole["vector"]["invalid"] == 1 && !whole["vector"].contains("issued"),
          "unissued vector candidate counted as issued");
    check(whole["cpu"]["unused"] == 2 && whole["cpu"]["issued"] == 2,
          "CPU role or unknown-role fallback lost");
    auto measured = stage522::prefetch_roles(audits, 8);
    check(measured["matrix"]["timely"] == 1 && measured["matrix"]["issued"] == 1,
          "measurement boundary included warmup candidate");
    check(stage522::prefetch_roles(audits, 12).empty(), "past-end boundary was not empty");
  });
  test("stage522_base_address_mode_has_one_matrix_probe_and_optional_vector", [] {
    for (const auto* mode : {"matrix_base_vector", "matrix_base_only"}) {
      auto w = base_workload(); auto op = pim(1); op.pim_record->matrix = 0x200ffe;
      w.instructions = {op}; Config c; c.pim_address_mode = mode; c.stage522_diagnostics = true;
      auto r = simulate(std::move(w), c);
      const auto& p = *r.records[0];
      const auto count = std::string(mode) == "matrix_base_vector" ? 2u : 1u;
      check(p.addresses.size() == count && p.addresses[0].va == 0x200ffe && p.addresses[0].bytes == 2,
            "matrix base expanded or split as first full column");
      check(p.ordering_addresses.size() == 65 && r.summary["retired"] == 1 &&
            r.summary["translation_requests"] == count && p.physical_destinations.size() == 2,
            "ordering footprint, request count or ISA atomicity lost");
      check(p.completed == p.issued + 32 && p.issued > p.translations_done, "PIM compute changed");
    }
  });
  test("stage522_base_address_retains_nonbase_column_and_vector_WAR", [] {
    for (const auto* mode : {"matrix_base_vector", "matrix_base_only"})
      for (const auto va : {u64{0x21f000}, u64{0x210020}}) {
        auto w = base_workload(); w.instructions = {pim(1), cpu_memory(2, Kind::Store, va, 4)};
        auto c = address_order(100); c.pim_address_mode = mode;
        auto r = simulate(std::move(w), c);
        check(r.records[1]->issued >= r.records[0]->completed, "omitted-address store bypassed full operand dependency");
      }
  });
  test("stage522_row_major_base_has_no_gather_translation_fanout", [] {
    auto w = base_workload(); auto op = pim(1); auto& p = *op.pim_record;
    p.matrix_row_major = true; p.matrix_row_stride = 4096; w.instructions = {op};
    Config c; c.pim_address_mode = "matrix_base_vector";
    auto r = simulate(std::move(w), c);
    check(r.records[0]->addresses.size() == 2 && r.records[0]->ordering_addresses.size() == 1025,
          "row-major base mode lost operand-only ordering footprint");
  });
  test("stage514_PIM_L1_control_retains_CPU_walks_and_issue_width", [] {
    auto w = base_workload(); w.instructions = {cpu_memory(1, Kind::Load, 0x200000, 4), pim(2)};
    Config c; c.pim_perfect_l1 = true; mmu::Config mc; mc.l1_ports = 4; mc.l1.latency = 3;
    auto r = simulate(std::move(w), c, mc);
    check(r.summary["pim_perfect_l1_counterfactual"] == true &&
          r.summary["ideal_translation_oracle"] == false, "counterfactual mislabeled");
    check(r.summary["mmu"]["walks"].get<u64>() > 0, "CPU walk was bypassed");
    const auto& p = *r.records[1];
    for (const auto& a : p.addresses) check(a.path == "l1" && a.completed - a.submitted >= 3, "PIM L1 timing lost");
    check(p.translation_issue_done - p.translation_issue_start >= 8 && p.completed == p.issued + 32,
          "submission width/PIM service changed");
  });
  test("stage514_PIM_prefetch_scope_is_exported", [] {
    auto w = base_workload(); w.instructions = {pim(1)};
    Config c; c.prefetch.policy = "pc_stride"; c.prefetch.scope = "pim";
    auto r = simulate(std::move(w), c);
    check(r.summary["prefetch"]["scope"] == "pim", "scope not exported");
    for (const auto& count : r.summary["prefetch"]["outcomes_by_trigger"]["cpu"])
      check(count == 0, "CPU provenance leaked into PIM-only predictions");
  });
  test("stage515_PIM_walk_counterfactuals_are_labeled_and_keep_a_real_walk", [] {
    const auto make = [] { auto w = base_workload(); w.instructions.push_back(pim(1)); return w; };
    Config pwc; pwc.pim_perfect_pwc = true;
    auto a = simulate(make(), pwc);
    check(a.summary["pim_perfect_pwc_counterfactual"] == true &&
          a.summary["mmu"]["pim_perfect_pwc_walks"].get<u64>() > 0 &&
          a.summary["mmu"]["pte_references"] == a.summary["mmu"]["walks"],
          "perfect-PWC label or one-leaf-read contract failed");
    Config leaf; leaf.pim_leaf_pte_l1_hit = true; leaf.pim_leaf_pte_l1_hit_latency = 3;
    auto b = simulate(make(), leaf);
    check(b.summary["pim_leaf_pte_l1_hit_counterfactual"] == true &&
          b.summary["mmu"]["pim_leaf_pte_l1_hits"].get<u64>() > 0 &&
          b.summary["mmu"]["pte_references"].get<u64>() > b.summary["mmu"]["pim_leaf_pte_l1_hits"].get<u64>(),
          "leaf-PTE hit label or non-leaf traffic preservation failed");
  });
  test("stage516_PIM_leaf_PTE_L2_and_LLC_counterfactuals_are_distinct", [] {
    const auto make = [] { auto w = base_workload(); w.instructions.push_back(pim(1)); return w; };
    Config l2; l2.pim_leaf_pte_l2_hit = true; l2.pim_leaf_pte_l2_hit_latency = 7;
    auto a = simulate(make(), l2);
    check(a.summary["pim_leaf_pte_l2_hit_counterfactual"] == true &&
          a.summary["mmu"]["pim_leaf_pte_l2_hits"].get<u64>() > 0 &&
          a.summary["mmu"]["pim_leaf_pte_l1_hits"].get<u64>() == 0,
          "L2 leaf-PTE counterfactual label or attribution failed");
    Config llc; llc.pim_leaf_pte_llc_hit = true; llc.pim_leaf_pte_llc_hit_latency = 13;
    auto b = simulate(make(), llc);
    check(b.summary["pim_leaf_pte_llc_hit_counterfactual"] == true &&
          b.summary["mmu"]["pim_leaf_pte_llc_hits"].get<u64>() > 0 &&
          b.summary["mmu"]["pim_leaf_pte_l2_hits"].get<u64>() == 0,
          "LLC leaf-PTE counterfactual label or attribution failed");
  });
  test("one_macro_33_translations_two_atomic_zmm", [] {
    auto w = base_workload(); w.instructions.push_back(pim(1)); auto r = simulate(std::move(w));
    check(r.summary["retired"] == 1 && r.summary["peak_rob"] == 1 && r.summary["peak_stock_lq"] == 0, "PIM expanded into architectural loads");
    auto& p = *r.records[0]; check(p.addresses.size() == 33 && p.physical_destinations.size() == 2, "macro/fanout");
    check(p.issued > p.translations_done && p.completed == p.issued + 32 && p.retired > p.completed, "translation/execute/retire ordering");
    check(r.summary["translation_bottleneck"]["pim_isa"]["completed"] == 1,
          "PIM ISA lifecycle summary missing completion");
    const auto& critical = r.summary["translation_bottleneck"]["pim_critical_subaddress"];
    u64 matrix_columns = 0;
    for (const auto& count : critical["matrix_column_counts"]) matrix_columns += count.get<u64>();
    check(matrix_columns == critical["matrix"].get<u64>() &&
          critical["matrix_base"].get<u64>() <= critical["matrix"].get<u64>(),
          "PIM critical matrix-column/base attribution does not conserve");
    for (auto& a : p.addresses) check(a.returned && !a.fault && a.pa == a.va + 0x600000, "retained PA");
  });
  test("stage58_psc_summary_and_unchanged_execution", [] {
    // Records are shared_ptr-backed and mutated by execution: every run needs
    // a fresh workload, not a shallow copy of already executed instructions.
    const auto make = [] { auto w = base_workload(); w.instructions.push_back(pim(1)); return w; };
    auto r = simulate(make());
    const auto& p = r.summary["mmu"]["psc"];
    check(p["all"]["queries"] == r.summary["mmu"]["walks"], "PSC query/walk mismatch");
    check(p["all"]["queries"] == p["by_walk_origin"]["pim"]["queries"] &&
          p["by_walk_origin"]["cpu"]["queries"] == 0 &&
          p["by_walk_origin"]["prefetch"]["queries"] == 0, "PIM origin serialization");
    check(p["all"] == p["by_demand_consumer"]["pim"], "PIM consumer serialization");
    u64 selected = p["all"]["all_misses"].get<u64>();
    for (const auto& value : p["all"]["deepest_hits"]) selected += value.get<u64>();
    check(selected == p["all"]["queries"].get<u64>(), "PSC deepest partition");
    check(p["all"]["any_hits"] == r.summary["mmu"]["psc_hits"], "legacy PSC hits changed");
    auto oracle = simulate(make(), ideal());
    check(oracle.summary["mmu"]["psc"]["all"]["queries"] == 0 &&
          oracle.summary["mmu"]["psc"]["all"]["any_hit_rate"].is_null(), "zero queries must have null rate");
    auto repeat = simulate(make());
    check(repeat.summary == r.summary, "PSC instrumentation non-deterministic");
  });
  test("stage59_row_major_gather_keeps_PU_columns_and_padded_M", [] {
    auto op = pim(1, 0, 3); auto& a = *op.pim_record;
    a.matrix_row_major = true; a.matrix_row_stride = 4096; a.matrix = 0x201ffe; a.valid_m = 7;
    a.expand();
    check(a.addresses.size() == 97, "row gather count or masked-M padding changed");
    for (unsigned j = 0; j < 3; ++j) for (unsigned i = 0; i < 32; ++i) {
      const auto& x = a.addresses[j * 32 + i];
      check(x.va == 0x201ffe + i * 4096 + j * 2 && x.bytes == 2 &&
            x.column == static_cast<int>(j), "row-major gather address/PU order");
    }
    check(a.addresses.back().va == a.vector && a.addresses.back().bytes == 64 &&
          a.addresses.back().column == -1, "vector transfer changed");
  });
  test("stage59_row_major_translation_and_fixed_execution", [] {
    auto w = base_workload(); auto op = pim(1);
    op.pim_record->matrix_row_major = true; op.pim_record->matrix_row_stride = 2048;
    w.instructions.push_back(op);
    auto r = simulate(std::move(w));
    const auto& a = *r.records[0];
    check(a.addresses.size() == 1025 && r.summary["translation_bottleneck"]["pim"]["requests"] == 1025,
          "row-major gather collapsed into row/page requests");
    check(a.completed == a.issued + 32 && a.physical_destinations.size() == 2 &&
          r.summary["retired"] == 1, "row-major changed compute latency or macroinstruction contract");
    for (const auto& x : a.addresses) check(!x.fault && x.pa == x.va + 0x600000, "gather translated PA");
    check(r.summary["translation_bottleneck"]["pim_matrix_base"]["requests"] == 1,
          "matrix base trained more than once");
  });
  test("stage59_row_major_trace_reader", [] {
    const auto path = std::filesystem::current_path() / ".pim_stage59_row_test.jsonl";
    {
      std::ofstream out(path);
      out << R"({"event":"TRACE_HEADER","schema":"pim-mixed-trace-v9"})" << '\n';
      out << R"({"event":"VM_MAP","asid":1,"segments":[{"va_base":2097152,"pa_base":8388608,"length":2097152,"page_size":2097152}]})" << '\n';
      out << R"({"event":"PIM_OP","event_seq":0,"pc":4198400,"asid":1,"operation":"PIM_VMM_ACC","source_registers":[64,65],"destination_registers":[64,65],"matrix_va":2097152,"vector_va":2162688,"matrix_layout":"row-major","matrix_row_stride_bytes":2048,"valid_m":32,"valid_outputs":32})" << '\n';
    }
    Config c; c.perfect_l1 = true;
    auto r = simulate_trace(path.string(), c, {}, {}, {}, false, 100000);
    std::filesystem::remove(path);
    check(r.records[0]->matrix_row_major && r.records[0]->matrix_row_stride == 2048 &&
          r.records[0]->addresses.size() == 1025, "row-major configuration ignored by reader");
  });
  test("stage59_row_major_rejects_invalid_stride_and_overflow", [] {
    for (u64 stride : {0ULL, 2ULL, 65ULL, 0xffffffffffffffc0ULL}) {
      auto op = pim(1); op.pim_record->matrix_row_major = true;
      op.pim_record->matrix_row_stride = stride;
      bool rejected = false;
      try { op.pim_record->expand(); } catch (const std::invalid_argument&) { rejected = true; }
      check(rejected, "invalid row gather configuration accepted");
    }
  });
  test("same_pair_true_RAW_both_halves", [] {
    auto w = base_workload(); w.instructions = {pim(1), pim(2)}; auto r = simulate(std::move(w), ideal());
    check(r.records[1]->producers[3] == 1 && r.records[1]->producers[4] == 1, "source physical versions");
    check(r.records[1]->issued >= r.records[0]->completed && r.records[1]->translations_done < r.records[0]->completed, "RAW or early address gate");
  });
  test("independent_pairs_overlap", [] {
    auto w = base_workload(); w.instructions = {pim(1, 0), pim(2, 1)}; auto r = simulate(std::move(w), ideal(100));
    check(r.records[1]->issued < r.records[0]->completed && r.summary["peak_pim_inflight"].get<u64>() >= 2, "independent blocks serialized");
  });
  test("address_GPR_dependency_not_ignored", [] {
    auto w = base_workload(); auto producer = instruction(1, Kind::Alu, {}, {128}); producer.pim_record->alu_latency = 100;
    w.instructions = {producer, pim(2)}; auto r = simulate(std::move(w), ideal());
    check(r.records[1]->address_ready >= r.records[0]->completed, "GPR readiness bypass");
    for (auto& a : r.records[1]->addresses) check(a.submitted >= r.records[0]->completed, "early address leak");
  });
  test("two_zmm_source_versions_may_have_different_producers", [] {
    auto w = base_workload(); auto lo = instruction(1, Kind::Alu, {}, {64}); lo.pim_record->alu_latency = 80;
    auto hi = instruction(2, Kind::Alu, {}, {65}); hi.pim_record->alu_latency = 120;
    w.instructions = {lo, hi, pim(3)}; auto r = simulate(std::move(w), ideal());
    check(r.records[2]->producers[3] == 1 && r.records[2]->producers[4] == 2, "halves incorrectly bound to one producer");
    check(r.records[2]->issued >= r.records[1]->completed, "second-half dependency ignored");
  });
  test("WAW_WAR_rename_and_in_order_retirement", [] {
    auto w = base_workload(); auto slow = instruction(1, Kind::Alu, {}, {64}); slow.pim_record->alu_latency = 100;
    auto read = instruction(2, Kind::Alu, {64}, {80}); auto overwrite = instruction(3, Kind::Alu, {}, {64});
    w.instructions = {slow, read, overwrite}; auto r = simulate(std::move(w), ideal());
    check(r.records[2]->issued < r.records[1]->issued && r.records[1]->producers[0] == 1, "false WAW/WAR serialization or RAW lost");
    check(r.records[2]->retired >= r.records[1]->retired, "out-of-order architectural commit");
  });
  test("II_and_execution_capacity_are_separate", [] {
    auto make = [] { auto w = base_workload(); for (unsigned i = 0; i < 6; ++i) w.instructions.push_back(pim(i + 1, i)); return w; };
    auto c = ideal(100); c.initiation_interval = 7;
    auto r = simulate(make(), c);
    for (unsigned i = 1; i < 6; ++i) check(r.records[i]->issued >= r.records[i - 1]->issued + 7, "II violation");
    check(r.summary["peak_pim_inflight"].get<u64>() > 1, "II mistaken for latency");
    c.inflight = 1; auto serial = simulate(make(), c);
    for (unsigned i = 1; i < 6; ++i) check(serial.records[i]->issued >= serial.records[i - 1]->completed, "inflight cap violation");
    check(serial.summary["cycles"].get<u64>() > r.summary["cycles"].get<u64>(), "serial capacity has no effect");
  });
  test("multiple_engines_independent_II", [] {
    auto w = base_workload(); for (unsigned i = 0; i < 6; ++i) w.instructions.push_back(pim(i + 1, i, 1));
    auto c = ideal(100); c.initiation_interval = 50; c.engines = 2; auto r = simulate(std::move(w), c);
    std::map<unsigned, u64> last;
    for (auto& p : r.records) { if (last.count(p->engine)) check(p->issued >= last[p->engine] + 50, "per-engine II"); last[p->engine] = p->issued; }
    check(last.size() == 2 && r.records[1]->issued < r.records[0]->issued + 50, "engine parallelism lost");
  });
  test("finite_translation_ready_queues_no_dependency_deadlock", [] {
    auto w = base_workload(); for (unsigned i = 0; i < 100; ++i) w.instructions.push_back(pim(i + 1, i % 4, 1));
    auto c = ideal(10); c.translation_queue = 3; c.ready_queue = 1; c.inflight = 1;
    auto r = simulate(std::move(w), c);
    check(r.summary["retired"] == 100 && r.summary["peak_translation_queue"].get<u64>() <= 3 && r.summary["peak_ready_queue"].get<u64>() <= 1, "queue bound/drain");
    check(r.summary["tq_full_cycles"].get<u64>() > 0, "admission backpressure missing");
  });
  test("PAs_survive_TLB_eviction_before_issue", [] {
    Workload w;
    for (u64 i = 0; i < 33; ++i) w.mappings.push_back({0, 0x200000 + i * 4096, 0x10000000 + i * 8192, 12});
    auto slow = instruction(1, Kind::Alu, {}, {64}); slow.pim_record->alu_latency = 1000;
    auto p = pim(2); p.pim_record->vector = 0x220000; w.instructions = {slow, p};
    mmu::Config m; m.l1 = {1, 1, 1}; m.stlb = {1, 1, 1}; m.memory_latency = 1;
    auto r = simulate(std::move(w), {}, m); auto& record = *r.records[1];
    check(record.translations_done < r.records[0]->completed && record.issued >= r.records[0]->completed, "test lacks eviction-before-RAW interval");
    for (const auto& a : record.addresses) check(a.pa == 0x10000000 + ((a.va - 0x200000) / 4096) * 8192, "PA retention failed");
    check(r.summary["translation_requests"] == 33, "retranslation required at issue");
  });
  test("faulting_PIM_never_issues_or_commits", [] {
    auto w = base_workload(); auto p = pim(2); p.pim_record->vector = 0x900000;
    w.instructions = {instruction(1, Kind::Alu, {}, {64}), p, instruction(3, Kind::Alu, {}, {80})};
    auto r = simulate(std::move(w)); check(r.summary["status"] == "precise_fault_stop" && r.summary["retired"] == 1, "fault retirement boundary");
    check(r.records[1]->issued == NEVER && r.records[1]->completed == NEVER && r.records[2]->retired == NEVER, "fault side effects");
  });
  test("tail_and_cross_page_expansion", [] {
    auto w = base_workload(); auto p = pim(1, 0, 1); p.pim_record->valid_m = 3; p.pim_record->matrix = 0x200fe0;
    w.instructions = {p}; auto r = simulate(std::move(w));
    check(r.records[0]->addresses.size() == 3 && r.records[0]->addresses[0].bytes == 32 && r.records[0]->addresses[1].bytes == 32, "tail/cross-page split");
  });
  test("store_order_and_shared_CPU_PIM_MMU", [] {
    auto w = base_workload(); auto load = instruction(1, Kind::Load, {131}, {64}); load.pim_record->address_sources = 1;
    load.pim_record->cpu_va = 0x200000; load.pim_record->cpu_bytes = 32;
    auto store = instruction(2, Kind::Store, {131, 64}, {}); store.pim_record->address_sources = 1;
    store.pim_record->cpu_va = 0x200040; store.pim_record->cpu_bytes = 64;
    w.instructions = {load, store, pim(3, 1, 1)};
    auto c = ideal(); c.ready_queue = 1;
    auto r = simulate(std::move(w), c);
    check(r.records[2]->issued >= r.records[1]->retired && r.records[1]->issued >= r.records[0]->completed, "store ordering");
    check(r.summary["translation_requests"] == 4 && r.summary["peak_stock_lq"] == 0, "CPU/PIM shared path");
  });
  test("long_trace_physical_ID_above_255_and_recycling", [] {
    auto w = base_workload();
    for (u64 n = 1; n <= 3000; ++n) w.instructions.push_back(instruction(n, Kind::Alu, {64}, {64}));
    auto r = simulate(std::move(w), ideal()); bool large = false;
    for (auto& p : r.records) { for (auto v : p->physical_sources) large = large || v > 255; if (p->id > 1) check(p->producers[0] == p->id - 1, "source version after recycling"); }
    check(large && r.summary["retired"] == 3000, "did not exercise old RAT-index bug");
  });
  test("bounded_ROB_and_register_backpressure", [] {
    auto w = base_workload(); for (u64 n = 1; n <= 300; ++n) w.instructions.push_back(instruction(n, Kind::Alu, {64}, {64}));
    CoreConfig core; core.rob = 8; core.registers = 8; auto r = simulate(std::move(w), ideal(), {}, core);
    check(r.summary["peak_rob"].get<u64>() <= 8 && r.summary["retired"] == 300, "core resource bound/recycle");
  });
  test("counterfactuals_and_mutually_exclusive_cycle_partition", [] {
    auto make = [] { auto w = base_workload(); w.instructions = {pim(1), pim(2), pim(3, 1)}; return w; };
    Config perfect_config; perfect_config.ideal_translation = true;
    auto measured = simulate(make()); auto perfect = simulate(make(), perfect_config);
    Config late; late.early_translation = false; auto gated = simulate(make(), late);
    check(perfect.summary["cycles"].get<u64>() < measured.summary["cycles"].get<u64>(), "ideal translation ineffective");
    check(gated.records[1]->addresses[0].submitted >= gated.records[0]->completed, "late-address ablation bypassed");
    u64 sum = 0; for (const auto& value : measured.summary["cycle_partition"].items()) sum += value.value().get<u64>();
    check(sum == measured.summary["cycles"].get<u64>(), "CPU stall buckets overlap or omit cycles");
  });
  test("stage35_PTE_line_resident_but_adjacent_translation_not_filled", [] {
    auto hc = small_hierarchy(); SharedHierarchy hierarchy(hc); mmu::Config mc; mc.memory_slots = 4;
    mmu::Model mmu(mc, &hierarchy);
    for (u64 page = 1; page <= 2; ++page) mmu.map({0, page * 4096, 0x10000000 + (page - 1) * 4096, 12});
    check(mmu.submit({1, 0, 4096}), "first translation submit"); drive(mmu, hierarchy);
    check(mmu.take_completed().size() == 1 && mmu.stats().walks == 1, "first page walk");
    const auto hits_before = hierarchy.l1d_stats().translation_hits;
    mmu.clear_translation_caches(true, true, true, true);
    check(mmu.submit({2, 0, 8192}), "adjacent translation submit"); drive(mmu, hierarchy);
    auto reply = mmu.take_completed();
    check(reply.size() == 1 && !reply[0].fault && reply[0].pa == 0x10001000, "adjacent translation result");
    check(mmu.stats().walks == 2, "PTE line incorrectly created an adjacent TLB translation");
    check(hierarchy.l1d_stats().translation_hits > hits_before, "resident PTE cache line was not reused");
  });
  test("stage35_external_hierarchy_ignores_fixed_PTE_latency_knob", [] {
    auto make = [] { auto w = base_workload(); w.instructions.push_back(pim(1, 0, 1)); return w; };
    auto hc = small_hierarchy(); mmu::Config fast, slow; fast.memory_latency = 1; slow.memory_latency = 1000;
    auto a = simulate(make(), {}, fast, {}, hc); auto b = simulate(make(), {}, slow, {}, hc);
    check(a.summary["cycles"] == b.summary["cycles"], "fixed PTE latency leaked into external hierarchy mode");
    check(a.summary.contains("memory_hierarchy") && a.summary["memory_hierarchy"]["pte_issued"].get<u64>() > 0, "hierarchy stats missing");
  });
  test("stage35_CPU_data_and_PTE_share_L1D_to_DRAM_path", [] {
    auto w = base_workload();
    auto load = instruction(1, Kind::Load, {131}, {64}); load.pim_record->address_sources = 1;
    load.pim_record->cpu_va = 0x200000; load.pim_record->cpu_bytes = 32;
    w.instructions = {load, pim(2, 1, 1)};
    auto r = simulate(std::move(w), {}, {}, {}, small_hierarchy());
    const auto& h = r.summary["memory_hierarchy"]; const auto& l1 = h["l1d"];
    check(h["data_issued"] == 1 && h["data_completed"] == 1, "CPU data did not traverse hierarchy");
    check(l1["translation_hits"].get<u64>() + l1["translation_misses"].get<u64>() > 0, "PTE traffic absent from shared L1D");
    check(l1["data_hits"].get<u64>() + l1["data_misses"].get<u64>() > 0, "CPU data traffic absent from shared L1D");
    check(r.records[0]->data_accesses.size() == 1 && r.records[0]->data_accesses[0].completed != NEVER, "data timing audit missing");
  });
  test("stage53_opposite_data_types_on_one_line_apply_backpressure", [] {
    SharedHierarchy hierarchy(small_hierarchy());
    check(hierarchy.issue_data({1, 0x800000, 0x1000, 1, 1, false}), "initial load rejected");
    check(!hierarchy.issue_data({2, 0x800020, 0x1004, 2, 1, true}),
          "write incorrectly merged into an in-flight load");
    std::vector<u64> completed;
    for (unsigned cycle = 0; cycle < 100000 && completed.empty(); ++cycle) {
      hierarchy.tick(); completed = hierarchy.take_data_completed();
    }
    check(completed == std::vector<u64>{1}, "load did not complete before retry");
    check(hierarchy.issue_data({2, 0x800020, 0x1004, 2, 1, true}), "write retry rejected after load completion");
    completed.clear();
    for (unsigned cycle = 0; cycle < 100000 && completed.empty(); ++cycle) {
      hierarchy.tick(); completed = hierarchy.take_data_completed();
    }
    check(completed == std::vector<u64>{2}, "serialized write did not complete");
  });
  test("multi_address_group_has_no_cross_instruction_round_robin", [] {
    auto w = base_workload(); w.instructions = {pim(1, 0, 5), pim(2, 1, 3)};
    Config c; c.perfect_l1 = true; mmu::Config m; m.l1_ports = 4;
    auto r = simulate(std::move(w), c, m);
    const auto& a = r.records[0]->addresses; const auto& b = r.records[1]->addresses;
    check(a.size() == 6 && b.size() == 4, "test address fanout");
    for (std::size_t i = 1; i < a.size(); ++i)
      check(a[i].submission_order == a[i - 1].submission_order + 1, "first instruction was interleaved");
    for (std::size_t i = 1; i < b.size(); ++i)
      check(b[i].submission_order == b[i - 1].submission_order + 1, "second instruction was interleaved");
    check(a.back().submission_order + 1 == b.front().submission_order, "cross-instruction round-robin remains");
    check(a.back().submitted == b.front().submitted, "unused same-cycle DTLB slots were discarded between groups");
    check(r.records[0]->translation_issue_done < r.records[1]->translation_issue_done,
          "instruction-group injection timestamps missing");
    std::map<u64, unsigned> per_cycle;
    for (const auto& record : r.records) for (const auto& address : record->addresses) ++per_cycle[address.submitted];
    for (const auto& [cycle, count] : per_cycle) { (void)cycle; check(count <= 4, "shared DTLB width exceeded"); }
  });
  test("group_owner_survives_DTLB_ingress_backpressure", [] {
    auto w = base_workload(); w.instructions = {pim(1, 0, 4), pim(2, 1, 4)};
    mmu::Config m; m.ingress = 1; m.l1_ports = 4; m.memory_latency = 1;
    auto r = simulate(std::move(w), {}, m);
    const auto& a = r.records[0]->addresses; const auto& b = r.records[1]->addresses;
    check(r.summary["dtlb_ingress_block_cycles"].get<u64>() > 0, "test did not create DTLB ingress backpressure");
    check(a.back().submission_order + 1 == b.front().submission_order, "backpressure switched instruction owner");
  });
  test("known_current_instruction_VPNs_are_not_prefetch_targets", [] {
    auto w = base_workload(); auto producer = instruction(1, Kind::Alu, {}, {128}); producer.pim_record->alu_latency = 100;
    w.instructions = {producer, pim(2, 0, 7)};
    Config c; c.prefetch.policy = "next_page"; c.prefetch.distance = 1;
    auto r = simulate(std::move(w), c);
    check(r.summary["prefetch"]["known_demand_duplicate"].get<u64>() > 0, "known sibling demand was not suppressed");
    for (const auto& e : r.prefetch_events) {
      check(e["instruction"] == 2 && e["generated"].get<u64>() >= r.records[1]->address_ready, "future/unready metadata leaked");
      const u64 vpn = e["va"].get<u64>() >> 12;
      check(std::find(r.records[1]->known_vpns.begin(), r.records[1]->known_vpns.end(), vpn) ==
            r.records[1]->known_vpns.end(), "prefetch claimed a known current-instruction demand");
    }
    check(r.summary["translation_requests"] == 8 && r.summary["retired"] == 2, "prefetch changed architecture");
  });
  test("stage57_known_PIM_page_filter_and_audit_cohorts", [] {
    for (bool suppress : {true, false}) {
      auto w = base_workload(); w.instructions = {pim(1, 0, 7)};
      Config c; c.prefetch.policy = "next_page"; c.prefetch.distance = 1;
      c.prefetch.suppress_known_pim_pages = suppress;
      auto r = simulate(std::move(w), c);
      const auto& ps = r.summary["prefetch"];
      check(ps["suppress_known_pim_pages"] == suppress, "filter configuration not reported");
      check(r.summary["translation_requests"] == 8 && r.summary["retired"] == 1,
            "filter switch changed architectural demand count");
      u64 known_events = 0;
      for (const auto& event : r.prefetch_events) known_events += event["target_known_pim_page"].get<bool>();
      check(suppress ? known_events == 0 : known_events > 0, "filter switch did not control known PIM targets");
      u64 issued = 0;
      for (const auto& value : ps["issued_by_target_footprint"].items()) issued += value.value().get<u64>();
      check(issued == ps["issued"].get<u64>(), "issued footprint cohorts do not partition issued tickets");
      for (const auto& outcome : ps["outcomes"].items()) {
        u64 source_sum = 0, footprint_sum = 0;
        for (const auto& source : ps["outcomes_by_source"].items()) source_sum += source.value()[outcome.key()].get<u64>();
        for (const auto& footprint : ps["outcomes_by_target_footprint"].items())
          footprint_sum += footprint.value()[outcome.key()].get<u64>();
        check(source_sum == outcome.value().get<u64>() && footprint_sum == outcome.value().get<u64>(),
              "audit source/footprint cohorts do not partition ticket outcomes");
      }
    }
  });
  test("stage4_perfect_L1_keeps_one_cycle_and_submission_width", [] {
    auto w = base_workload(); w.instructions = {pim(1)};
    Config c; c.perfect_l1 = true; mmu::Config m; m.l1_ports = 4; auto r = simulate(std::move(w), c, m);
    const auto& a = r.records[0]->addresses;
    check(a.back().submitted - a.front().submitted == 8, "perfect L1 bypassed shared four-wide DTLB interface");
    check(r.records[0]->translation_issue_done - r.records[0]->translation_issue_start + 1 == 9,
          "33-address/four-wide issue span is not nine cycles");
    for (const auto& x : a) check(x.completed == x.submitted + 1, "perfect L1 latency");
    check(r.summary["mmu"]["walks"] == 0, "perfect L1 walked");
  });
  test("stage4_TQ_translated_RAW_is_not_translation_wait", [] {
    auto w = base_workload(); w.instructions = {pim(1), pim(2)};
    auto c = ideal(100); auto r = simulate(std::move(w), c);
    check(r.summary["tq_entry_cycles"]["translated_waiting_RAW"].get<u64>() > 0, "TQ RAW attribution missing");
  });
  test("stage4_unadmitted_suffix_cannot_change_predictions", [] {
    const auto make = [](u64 matrix) {
      auto w = base_workload(); w.instructions = {pim(1, 0, 8), pim(2, 1, 8)};
      w.instructions[1].pim_record->matrix = matrix; return w;
    };
    Config c; c.prefetch.policy = "next_page"; c.prefetch.distance = 1;
    CoreConfig core; core.rob = 1; core.buffer = 1;
    auto a = simulate(make(0x220000), c, {}, core); auto b = simulate(make(0x240000), c, {}, core);
    const auto prefix = [](const Run& r) {
      json events = json::array();
      for (const auto& e : r.prefetch_events) if (e["instruction"] == 1)
        events.push_back({e["pc"], e["trigger_va"], e["va"], e["generated"]});
      return events;
    };
    check(!prefix(a).empty() && prefix(a) == prefix(b), "future instruction affected current prediction");
  });
  test("stage53_CPU_instruction_keeps_all_memory_operands", [] {
    auto w = base_workload();
    auto cpu = instruction(1, Kind::Store, {64}, {65});
    cpu.pim_record->cpu_operands = {{0x200000, 1, false}, {0x200040, 1, false}, {0x200080, 1, true}};
    w.instructions = {cpu};
    auto r = simulate(std::move(w), ideal());
    check(r.records[0]->addresses.size() == 3, "CPU multi-operand addresses were collapsed");
    check(r.records[0]->addresses[0].write == false && r.records[0]->addresses[2].write,
          "CPU read/write attribution changed");
    check(r.summary["translation_bottleneck"]["cpu"]["requests"] == 3,
          "CPU translation source accounting missing");
  });
  test("stage53_PIM_slowest_subaddress_is_accounted_once", [] {
    auto w = base_workload(); w.instructions = {pim(1, 0, 4)};
    Config c; c.perfect_l1 = true; mmu::Config m; m.l1_ports = 2;
    auto r = simulate(std::move(w), c, m);
    const auto& critical = r.summary["translation_bottleneck"]["pim_critical_subaddress"];
    check(critical["instructions"] == 1 && critical["vector"] == 1,
          "PIM critical subaddress role/count missing");
    check(critical["all_translation_cycles_max"].get<u64>() >= critical["service_cycles_max"].get<u64>(),
          "critical-path decomposition is inconsistent");
  });
  test("stage53_v9_reader_streams_without_instruction_audit", [] {
    // The validation server intentionally has a quota-constrained /tmp. Keep
    // this tiny disposable trace in the caller's project/build directory.
    const auto path = std::filesystem::current_path() / ".pim_stage53_stream_test.jsonl";
    {
      std::ofstream out(path);
      out << R"({"event":"TRACE_HEADER","schema":"pim-mixed-trace-v9"})" << '\n';
      out << R"({"event":"VM_MAP","asid":1,"segments":[{"va_base":2097152,"pa_base":8388608,"length":2097152,"page_size":2097152}]})" << '\n';
      // A taken branch also exercises the ideal-I-cache harness: branch
      // prediction must not dereference an absent L1I prefetcher.
      out << R"({"event":"CPU_INSTR","event_seq":0,"pc":4096,"asid":1,"is_branch":true,"branch_taken":true,"source_registers":[],"destination_registers":[64],"source_memory":[],"destination_memory":[]})" << '\n';
      out << R"({"event":"CPU_INSTR","event_seq":1,"pc":4100,"asid":1,"is_branch":false,"branch_taken":false,"source_registers":[64],"destination_registers":[],"source_memory":[2097152],"destination_memory":[]})" << '\n';
    }
    auto r = simulate_trace(path.string(), ideal(), {}, {}, {}, true, 100000);
    std::filesystem::remove(path);
    check(r.records.empty() && r.summary["retired"] == 2 && r.summary["instructions"] == 2,
          "v9 streaming summary retained per-instruction audit or lost retirement");
    check(r.summary["translation_bottleneck"]["cpu"]["requests"] == 1,
          "v9 CPU memory operand was not translated");
  });
  test("stage55_SBFP_is_sampled_not_adjacent_eager", [] {
    Workload w;
    for (u64 page = 1; page <= 8; ++page)
      w.mappings.push_back({0, page * 4096, 0x100000000ULL + (page - 1) * 4096, 12});
    auto load = instruction(1, Kind::Load, {}, {64});
    load.pim_record->cpu_operands = {{4096, 1, false}};
    w.instructions = {load};
    Config c; c.prefetch.policy = "sbfp";
    auto r = simulate(std::move(w), c);
    const auto& prefetch = r.summary["prefetch"];
    check(prefetch["adjacent_installs"] == 0 && prefetch["sbfp"]["installs"] == 0,
          "cold SBFP behaved as adjacent_pte_eager");
    check(prefetch["sbfp"]["to_sampler"].get<u64>() > 0 && prefetch["sbfp"]["to_pq"] == 0,
          "cold SBFP bypassed sampler/FDT gating");
  });
  test("stage55_PB_hit_is_also_an_STLB_miss", [] {
    Workload w;
    w.mappings = {{0, 4096, 0x100000000ULL, 12}, {0, 8192, 0x100001000ULL, 12}};
    auto first = instruction(1, Kind::Load, {}, {64});
    first.pim_record->cpu_operands = {{4096, 1, false}};
    auto second = instruction(2, Kind::Load, {}, {65});
    second.pim_record->cpu_operands = {{8192, 1, false}};
    w.instructions = {first, second};
    Config c; c.prefetch.policy = "next_page"; c.prefetch.distance = 1;
    CoreConfig core; core.rob = 1; core.buffer = 1;
    auto r = simulate(std::move(w), c, {}, core);
    const auto& cpu = r.summary["translation_bottleneck"]["cpu"];
    check(cpu["prefetch_buffer_hits"] == 1 && cpu["stlb_misses"] == 2,
          "post-STLB PB hit was not included in STLB-miss attribution");
  });
  test("stage56_matrix_base_role_is_tagged_and_reported", [] {
    Workload w;
    for (u64 vpn : {1, 3, 5, 7, 20})
      w.mappings.push_back({0, vpn * 4096, 0x100000000ULL + vpn * 4096, 12});
    u64 id = 1;
    for (u64 vpn : {1, 3, 5, 7}) {
      auto op = pim(id++, 0, 1);
      op.pim_record->matrix = vpn * 4096;
      op.pim_record->vector = 20 * 4096;
      w.instructions.push_back(std::move(op));
    }
    Config c; c.prefetch.policy = "pim_matrix_base_stride"; c.prefetch.distance = 1;
    mmu::Config m; m.memory_latency = 1;
    auto r = simulate(std::move(w), c, m);
    const auto& base = r.summary["translation_bottleneck"]["pim_matrix_base"];
    const auto& prediction = r.summary["prefetch"]["matrix_base"];
    check(base["requests"] == 4 && base["completed"] == 4,
          "one matrix base per dynamic PIM instruction was not isolated");
    check(prediction["observations"] == 4 && prediction["raw_predictions"].get<u64>() >= 1 &&
          prediction["evaluated"].get<u64>() >= 1,
          "matrix-base predictor/reporting did not observe the PC+role stream");
    check(r.summary["prefetch"]["outcomes_by_trigger"]["cpu"]["timely"] == 0 &&
          r.summary["prefetch"]["outcomes_by_trigger"]["cpu"]["late"] == 0,
          "matrix-base policy was attributed to a CPU trigger");
  });
  test("stage512_memory_ordering_mode_is_explicit_and_legacy_is_default", [] {
    check(Config{}.memory_ordering == "legacy_conservative", "legacy default changed");
    Config invalid; invalid.memory_ordering = "unchecked";
    bool rejected = false;
    try { invalid.validate(); } catch (const std::invalid_argument&) { rejected = true; }
    check(rejected, "unknown memory-ordering mode accepted");
    const auto make = [] {
      auto w = base_workload();
      auto head = instruction(1, Kind::Alu, {}, {90}); head.pim_record->alu_latency = 200;
      w.instructions = {head, cpu_memory(2, Kind::Store, 0x200000, 64), pim(3, 0, 1)};
      return w;
    };
    auto implicit = simulate(make(), ideal());
    auto cfg = ideal(); cfg.memory_ordering = "legacy_conservative";
    auto explicit_legacy = simulate(make(), cfg);
    check(implicit.summary == explicit_legacy.summary, "explicit legacy changed old timing");
    check(implicit.records[2]->issued >= implicit.records[1]->retired, "legacy store-retire gate removed");
  });
  test("stage512_disjoint_bytes_can_bypass_an_older_store", [] {
    auto w = base_workload();
    auto producer = instruction(1, Kind::Alu, {}, {80}); producer.pim_record->alu_latency = 100;
    auto read = pim(3, 0, 1); read.pim_record->matrix = 0x200010;
    // [0x200000,0x200010) and [0x200010,0x200050) share a cache line
    // but not a byte. Compare ranges, not just line/page identities.
    w.instructions = {producer, cpu_memory(2, Kind::Store, 0x200000, 16), read};
    auto r = simulate(std::move(w), address_order());
    check(r.records[2]->issued < r.records[1]->completed, "disjoint PIM read still waits for unrelated store");
    check(r.records[2]->issued >= r.records[1]->translations_done, "bypass used unresolved store PA");
  });
  test("stage512_overlapping_store_waits_for_completion_not_retirement", [] {
    for (u64 va : {0x200000ULL, 0x200038ULL}) {
      auto w = base_workload();
      auto head = instruction(1, Kind::Alu, {}, {90}); head.pim_record->alu_latency = 200;
      w.instructions = {head, cpu_memory(2, Kind::Store, va, 16), pim(3, 0, 1)};
      auto r = simulate(std::move(w), address_order());
      check(r.records[2]->issued >= r.records[1]->completed, "same/partial-overlap RAW ignored");
      check(r.records[2]->issued < r.records[1]->retired, "new mode still waits for ROB retirement");
    }
  });
  test("stage512_physical_aliases_not_just_VA_are_ordered", [] {
    Workload w; w.mappings = {{0, 0x200000, 0x800000, 12}, {0, 0x210000, 0x810000, 12},
                             {0, 0x220000, 0x800000, 12}};
    auto producer = instruction(1, Kind::Alu, {}, {80}); producer.pim_record->alu_latency = 100;
    w.instructions = {producer, cpu_memory(2, Kind::Store, 0x220020, 16), pim(3, 0, 1)};
    auto r = simulate(std::move(w), address_order());
    check(r.records[1]->addresses[0].pa == r.records[2]->addresses[0].pa + 32, "alias fixture not physical alias");
    check(r.records[2]->issued >= r.records[1]->completed, "different VAs bypassed physical RAW");
  });
  test("stage512_cross_page_and_nonbase_PIM_operands_are_ordered", [] {
    for (bool crossing : {true, false}) {
      auto w = base_workload();
      auto producer = instruction(1, Kind::Alu, {}, {80}); producer.pim_record->alu_latency = 100;
      // Crossing case overlaps only the second page fragment; the other
      // overlaps only PIM column 1, not the matrix base or vector.
      auto write = cpu_memory(2, Kind::Store, crossing ? 0x200ff0 : 0x201020, crossing ? 32 : 16);
      w.instructions = {producer, write, pim(3, 0, 2)};
      auto r = simulate(std::move(w), address_order());
      check(r.records[1]->addresses.size() == (crossing ? 2u : 1u), "cross-page expansion fixture");
      check(r.records[2]->issued >= r.records[1]->completed, "nonbase/cross-page overlap ignored");
    }
  });
  test("stage512_unknown_older_store_address_blocks_until_translated", [] {
    auto w = base_workload();
    auto address = instruction(1, Kind::Alu, {}, {131}); address.pim_record->alu_latency = 100;
    w.instructions = {address, cpu_memory(2, Kind::Store, 0x220000, 64), pim(3, 0, 1)};
    auto cfg = address_order(); cfg.cpu_memory_latency = 80;
    auto r = simulate(std::move(w), cfg);
    check(r.records[2]->translations_done < r.records[1]->translations_done, "unknown-address window not exercised");
    check(r.records[2]->issued >= r.records[1]->translations_done, "oracle VA leaked through unknown older store");
    check(r.records[2]->issued < r.records[1]->completed, "known disjoint store still serializes read");
  });
  test("stage512_younger_store_protects_older_PIM_reads", [] {
    for (bool overlap : {true, false}) {
      auto w = base_workload();
      w.instructions = {pim(1, 0, 1), cpu_memory(2, Kind::Store, overlap ? 0x210020 : 0x220000, 16)};
      auto r = simulate(std::move(w), address_order(100));
      check(overlap ? r.records[1]->issued >= r.records[0]->completed : r.records[1]->issued < r.records[0]->completed,
            "PIM-to-store WAR/disjoint ordering incorrect");
    }
  });
  test("stage512_younger_store_waits_for_unknown_older_PIM_address", [] {
    auto w = base_workload();
    auto address = instruction(1, Kind::Alu, {}, {128}); address.pim_record->alu_latency = 100;
    w.instructions = {address, pim(2, 0, 1), cpu_memory(3, Kind::Store, 0x220000, 16)};
    auto r = simulate(std::move(w), address_order(100));
    check(r.records[2]->translations_done < r.records[1]->translations_done, "unknown PIM address window not exercised");
    check(r.records[2]->issued >= r.records[1]->translations_done && r.records[2]->issued < r.records[1]->completed,
          "unknown PIM WAR leaked or known disjoint write stayed blocked");
  });
  test("stage512_CPU_store_order_and_overlapping_load_are_preserved", [] {
    auto w = base_workload();
    auto producer = instruction(1, Kind::Alu, {}, {80}); producer.pim_record->alu_latency = 100;
    w.instructions = {producer, cpu_memory(2, Kind::Store, 0x200000, 64),
                      cpu_memory(3, Kind::Store, 0x220000, 64, 82), cpu_memory(4, Kind::Load, 0x220020, 16, 83)};
    auto r = simulate(std::move(w), address_order());
    check(r.records[2]->issued >= r.records[1]->completed, "disjoint CPU stores reordered");
    check(r.records[3]->issued >= r.records[2]->completed, "CPU load passed an overlapping unfinished store");
  });
  test("stage512_hierarchy_data_response_is_ideal_visibility_point", [] {
    auto w = base_workload();
    w.instructions = {cpu_memory(1, Kind::Store, 0x200000, 64), pim(2, 0, 1)};
    auto cfg = address_order(); cfg.cpu_memory_latency = 100;
    auto r = simulate(std::move(w), cfg, {}, {}, small_hierarchy());
    check(r.records[1]->issued >= data_completed(*r.records[0]), "PIM consumed a store before data response");
    check(r.records[1]->issued < r.records[0]->completed, "ideal visibility incorrectly tied to store execution/retirement");
  });
  test("stage512_partial_store_response_does_not_release_overlap", [] {
    auto w = base_workload();
    auto read = pim(2, 0, 1); read.pim_record->matrix = 0x201000;
    // A single CPU instruction expands to 65 data-cache lines across two
    // pages. A first/any-response visibility check would release PIM early.
    w.instructions = {cpu_memory(1, Kind::Store, 0x200000, 4096 + 64), read};
    auto cfg = address_order(); cfg.cpu_memory_latency = 100;
    auto r = simulate(std::move(w), cfg, {}, {}, small_hierarchy());
    const auto& store = *r.records[0];
    check(store.addresses.size() == 2 && store.data_accesses.size() == 65, "multi-response store fixture changed");
    const u64 last = data_completed(store);
    const auto first = std::min_element(store.data_accesses.begin(), store.data_accesses.end(),
      [](const DataAccess& a, const DataAccess& b) { return a.completed < b.completed; });
    check(first->completed < last, "fixture did not produce partial completion");
    check(r.records[1]->issued >= last && r.records[1]->issued < store.completed,
          "partial store response released PIM, or visibility still waits for store completion");
    check(r.summary["memory_ordering"] == cfg.memory_ordering && r.summary.contains("coherence_assumption"),
          "new ordering mode or ideal-coherence qualification absent from summary");
  });
  test("stage512_CPU_read_operand_does_not_create_false_store_RAW", [] {
    auto w = base_workload();
    auto producer = instruction(1, Kind::Alu, {}, {80}); producer.pim_record->alu_latency = 100;
    auto copy = instruction(2, Kind::Store, {131, 80}, {}); copy.pim_record->address_sources = 1;
    // A multi-memory-operand CPU instruction reads the PIM input but writes
    // elsewhere. Only its write operands create an older-store RAW hazard.
    copy.pim_record->cpu_operands = {{0x200000, 64, false}, {0x220000, 64, true}};
    w.instructions = {producer, copy, pim(3, 0, 1)};
    auto r = simulate(std::move(w), address_order());
    check(r.records[2]->issued >= r.records[1]->translations_done && r.records[2]->issued < r.records[1]->completed,
          "read/read overlap of mixed CPU instruction was treated as a store RAW");
  });
  test("stage512_CPU_store_PIM_read_CPU_store_load_handoff", [] {
    auto w = base_workload();
    w.instructions = {cpu_memory(1, Kind::Store, 0x210000, 64), pim(2, 0, 1),
                      cpu_memory(3, Kind::Store, 0x210020, 16, 82), cpu_memory(4, Kind::Load, 0x210020, 16, 83)};
    auto cfg = address_order(80); cfg.cpu_memory_latency = 5;
    auto r = simulate(std::move(w), cfg, {}, {}, small_hierarchy());
    check(r.records[1]->issued >= data_completed(*r.records[0]), "CPU-to-PIM RAW handoff violated");
    check(data_submitted(*r.records[2]) >= r.records[1]->completed, "younger CPU write issued before PIM finished reading");
    check(data_submitted(*r.records[3]) >= data_completed(*r.records[2]), "CPU load consumed stale younger-store bytes");
    check(r.summary["retired"] == 4 && r.summary["data_requests"] == r.summary["data_responses"], "handoff lost instruction/data completion");
  });
  unsigned failed = 0;
  for (auto& [name, body] : tests) {
    try { body(); std::cout << "PASS\t" << name << '\n'; }
    catch (const std::exception& e) { ++failed; std::cout << "FAIL\t" << name << '\t' << e.what() << '\n'; }
  }
  std::cout << "SUMMARY\t" << tests.size() << '\t' << failed << '\n';
  return failed ? 1 : 0;
}
} // namespace pim::ooo
