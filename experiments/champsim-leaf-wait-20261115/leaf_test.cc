#include "mmu.h"
#include <algorithm>
#include <iostream>
#include <numeric>

using namespace pim::mmu;

void check(bool value, const char* reason) {
  if (!value) throw std::runtime_error(reason);
}

struct Port : MemoryPort {
  bool accept = true, reply = true;
  unsigned rejects = 0;
  std::vector<u64> accepted, pending;
  bool issue(u64 line) override {
    if (!accept) { ++rejects; return false; }
    accepted.push_back(line);
    pending.push_back(line);
    return true;
  }
  std::vector<u64> take_completed() override { throw std::logic_error("expected attributed responses"); }
  std::vector<MemoryCompletion> take_completed_detailed() override {
    std::vector<MemoryCompletion> out;
    if (reply) {
      for (auto line : pending) out.push_back({line, 0, false});
      pending.clear();
    }
    return out;
  }
};

template<class F> void until(Model& model, F condition) {
  for (unsigned i = 0; i < 2000 && !condition(); ++i) model.tick();
  check(condition(), "condition did not become true");
}

void exercise(bool release) {
  Config c;
  c.walkers = 1;
  c.model_itlb = true;
  c.pwc_leaf_wait_release = release;
  Port port;
  Model model(c, &port);
  for (u64 vpn = 1; vpn <= 3; ++vpn)
    model.map({0, vpn << 12, (100 + vpn) << 12, 12, true, vpn != 3});

  check(model.submit({1, 0, 0x1011}), "cold admission");
  model.run(2000);
  auto cold = model.take_completed();
  check(cold.size() == 1 && !cold[0].fault && cold[0].pa == (101 << 12) + 17, "cold mapping");
  check(port.accepted.size() == page_table_levels && model.stats().leaf_wait.releases == 0, "cold PWC must retain walker");
  const auto before = model.stats();
  port.accept = false;
  port.reply = false;
  check(model.submit({2, 0, 0x2023}), "first warm admission");
  until(model, [&] { return port.rejects >= 3; });
  check(model.occupancy()[3] == 1 && model.occupancy()[1] == 1 && model.stats().leaf_wait.releases == 0,
        "rejection must keep the walker and the STLB MSHR");
  port.accept = true;
  until(model, [&] { return !port.pending.empty(); });
  check(model.occupancy()[3] == (release ? 0u : 1u) && model.occupancy()[1] == 1,
        "only accepted leaf read can detach; STLB MSHR must stay");
  Request fetch{3, 0, 0x2056}; fetch.ifetch = true;
  check(model.submit(fetch), "same-page instruction subscriber");
  check(model.submit({4, 0, 0x3078, Kind::Demand, true}), "read-only-page store");
  for (unsigned i = 0; i < 72; ++i) model.tick();
  check(model.take_completed().empty() && model.occupancy()[1] == 2, "outstanding translations lost before response");
  if (release)
    check(model.stats().leaf_wait.releases == 2 && port.pending.size() == 1, "late same-line merge did not detach");
  else
    check(model.stats().leaf_wait.queued_with_held_leaf > 0, "waiting walk and occupied leaf did not overlap");
  port.reply = true;
  model.run(2000);
  auto replies = model.take_completed();
  check(replies.size() == 3 && model.idle() && model.occupancy() == std::array<u64,5>{}, "ownership or drain");
  std::sort(replies.begin(), replies.end(), [](auto& a, auto& b){ return a.tag < b.tag; });
  check(replies[0].tag == 2 && !replies[0].fault && replies[0].pa == (102 << 12) + 0x23 &&
        replies[1].tag == 3 && replies[1].ifetch && !replies[1].fault && replies[1].pa == (102 << 12) + 0x56 &&
        replies[2].tag == 4 && replies[2].fault, "ASID/VA waiter, permissions or return routing");
  const auto& a = model.stats();
  check(a.walk_service_count == 3 && a.leaf_wait.releases == a.leaf_wait.releases_completed, "walk completion accounting");
  const auto held = a.leaf_wait.held[0] - before.leaf_wait.held[0];
  const auto detached = a.leaf_wait.detached[0] - before.leaf_wait.detached[0];
  check((release ? detached : held) >= 72 && (release ? held : detached) == 0, "per-consumer DRAM-path wait cycles");
  check(a.leaf_wait.leaf_returns[0] == 3 && a.leaf_wait.upper[0] > 0, "cold upper and leaf return classification");
  u64 integral = 0;
  for (const auto& origin : a.rootcause.stage_cycles) integral += origin[12];
  check(integral == a.leaf_wait.held[0] + a.leaf_wait.detached[0] + a.leaf_wait.upper[0], "PTE pending partition");
}

int main() {
  exercise(false);
  exercise(true);
  std::cout << "PASS levels=" << page_table_levels << " cold and warm paths, refusal, STLB lifetime, line merge, I/D fanout, permissions, occupancy and return attribution\n";
}
