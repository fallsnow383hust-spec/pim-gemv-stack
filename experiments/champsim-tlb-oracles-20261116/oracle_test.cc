#include "mmu.h"
#include <algorithm>
#include <iostream>
#include <stdexcept>

using namespace pim::mmu;

static void check(bool value, const char* message) {
  if (!value) throw std::runtime_error(message);
}

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  auto cfg = Config::read(argv[1]);
  const auto cap = Config::read(argv[2]);
  check(cap.l1_mshrs == cap.ingress && cap.stlb_mshrs == cap.ingress && cap.itlb_mshrs == 4 &&
        cap.pwc_leaf_wait_release && !cap.all_demand_l1_hit, "capacity and release profile");
  check(cfg.all_demand_l1_hit && cfg.model_itlb && !cfg.pwc_leaf_wait_release && cfg.itlb_mshrs == 4 &&
        cfg.l1_mshrs == 8 && cfg.stlb_mshrs == 16, "all-hit profile");
  cfg.l1_ports = cfg.itlb_ports = 1;
  cfg.itlb.latency = 5;
  cfg.l1.latency = 3;
  Model model(cfg);
  model.map({0, 0x1000, 0x4000, 12, true, false});
  model.map({1, 0x1000, 0x8000, 12, true, true});
  model.map({0, 0x200000, 0x400000, 21, true, true});
  Request fetch{1, 0, 0x1003}; fetch.ifetch = true;
  Request matrix{3, 0, 0x200123}; matrix.pim = true; matrix.operand_role = 1;
  Request vec{4, 0, 0x100a, Kind::Demand, true}; vec.pim = true; vec.operand_role = 2;
  for (auto req : {fetch, Request{2, 1, 0x1007}, matrix, vec, Request{5, 2, 0x1003}, Request{6, 0, ~u64{0} >> 1}})
    check(model.submit(req), "admission");
  model.run();
  auto rows = model.take_completed();
  std::sort(rows.begin(), rows.end(), [](const auto& a, const auto& b) { return a.tag < b.tag; });
  check(rows.size() == 6 && model.idle(), "all subscribers return");
  check(rows[0].ifetch && rows[0].path == "itlb" && rows[0].pa == 0x4003 && rows[0].completed-rows[0].submitted == 5, "ITLB latency and PA");
  check(rows[1].path == "l1" && rows[1].pa == 0x8007 && rows[1].completed-rows[1].submitted == 3, "DTLB latency and ASID");
  check(rows[2].pa == 0x400123 && rows[2].page_shift == 21 && rows[2].completed == rows[1].completed + 1, "PIM huge page and finite data port");
  check(rows[3].fault && rows[4].fault && rows[5].fault, "write permission, unmapped ASID and noncanonical VA");
  const auto& s = model.stats();
  check(s.walks == 0 && s.pte_references == 0 && s.peak_l1 == 0 && s.peak_itlb_mshrs == 0 && s.peak_stlb == 0, "all-hit issued a miss");
  u64 probes = 0, tags = 0, resolved = 0;
  for (const auto& role : s.accounting.lookups) {
    probes += role[0].probes; tags += role[0].tag_lookups; resolved += role[0].oracle_resolved_misses;
    check(role[1].probes == 0, "all-hit queried STLB");
  }
  check(probes == 6 && tags == 6 && resolved == 4, "normal tag probe and resolved mappings");
  cfg.all_demand_l1_hit = false;
  Model control(cfg);
  control.map({0, 0x1000, 0x4000, 12, true, true});
  check(control.submit(fetch), "control admission"); control.run();
  check(control.stats().walks == 1 && control.stats().pte_references == page_table_levels, "off control must walk");
  std::cout << "PASS: both profiles, timed I/D ports, CPU and PIM, ASIDs, huge page, faults, off control\n";
}
