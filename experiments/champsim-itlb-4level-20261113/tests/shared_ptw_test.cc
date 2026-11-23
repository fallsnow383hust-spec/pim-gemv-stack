#include "mmu.h"

#include <algorithm>
#include <array>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace pim::mmu;

namespace {
void check(bool condition, const char* message) {
  if (!condition) throw std::runtime_error(message);
}

struct TestPort : MemoryPort {
  bool accepting = true;
  bool returning = true;
  unsigned accepted = 0;
  std::vector<u64> pending;

  bool issue(u64 line) override {
    if (!accepting) return false;
    check(std::find(pending.begin(), pending.end(), line) == pending.end(), "duplicate physical PTE read");
    pending.push_back(line);
    ++accepted;
    return true;
  }

  std::vector<u64> take_completed() override {
    if (!returning) return {};
    std::vector<u64> responses;
    responses.swap(pending);
    std::reverse(responses.begin(), responses.end());
    return responses;
  }
};

constexpr std::array<u64, 6> pages{8, 9, 16, 24, 32, 40};
constexpr u64 physical_base = 0x800000;

void map_pages(Model& model) {
  for (auto page : pages) model.map({0, page << 12, physical_base + (page << 12), 12});
}

void warm_pwc(Model& model) {
  model.map({0, 0, physical_base, 12});
  check(model.submit({1, 0, 0}), "PWC warmup admission");
  model.run(3000);
  const auto warm = model.take_completed();
  check(warm.size() == 1 && !warm.front().fault, "PWC warmup failed");
}

void submit_pages(Model& model) {
  for (auto page : pages) check(model.submit({page, 0, (page << 12) + 3}), "translation admission");
}

void advance(Model& model, unsigned cycles) {
  for (unsigned i = 0; i < cycles; ++i) model.tick();
}

void check_responses(Model& model, TestPort& port) {
  port.returning = true;
  model.run(10000);
  auto replies = model.take_completed();
  std::sort(replies.begin(), replies.end(), [](const auto& a, const auto& b) { return a.tag < b.tag; });
  check(replies.size() == pages.size(), "missing or duplicate reply");
  for (std::size_t i = 0; i < pages.size(); ++i) {
    const auto va = (pages[i] << 12) + 3;
    const auto& reply = replies[i];
    check(reply.tag == pages[i] && !reply.fault && reply.va == va && reply.pa == physical_base + va,
          "incorrect out-of-order translation");
  }
  check(port.pending.empty() && model.idle() && model.occupancy() == std::array<u64, 5>{} &&
        model.ptw_mshr_occupancy() == 0, "resource or response leak");
}

void concurrent_walks(const Config& cfg) {
  TestPort port;
  Model model(cfg, &port);
  map_pages(model);
  warm_pwc(model);
  const auto warm_reads = port.accepted;
  const auto warm_walks = model.stats().walks;
  port.returning = false;
  submit_pages(model);
  advance(model, 160);
  check(model.occupancy()[3] == 4 && model.ptw_mshr_occupancy() == 4 &&
        model.stats().walks - warm_walks == 4 && model.occupancy()[2] == 2,
        "one engine must stop admitting at four active walks");
  check(port.pending.size() == 3, "four walk entries should share three PTE lines");
  check(model.take_completed().empty(), "completion before PTE return");
  check_responses(model, port);
  check(port.accepted - warm_reads == 5 && model.stats().peak_ptw_mshrs == 4 &&
        model.stats().walk_launch_nonincreasing == 0, "wrong physical line/step count or launch width");
  std::cout << "shared engine: 4 active walks, 4 PTW MSHRs, 3 outstanding lines before drain\n";
}

void mshr_backpressure(Config cfg) {
  cfg.ptw_mshr_size = 2;
  TestPort port;
  port.returning = false;
  Model model(cfg, &port);
  map_pages(model);
  submit_pages(model);
  advance(model, 160);
  check(model.occupancy()[3] == 4 && model.ptw_mshr_occupancy() == 2 &&
        port.pending.size() == 1 && model.stats().pte_references == 2 &&
        model.stats().ptw_mshr_blocked_cycles > 0,
        "PTW MSHR must block additional walks even for an already pending line");

  // The first upper-level response advances both holders. A refused next-level
  // access must preserve their MSHRs and leave them eligible to retry.
  port.accepting = false;
  port.returning = true;
  advance(model, 8);
  check(model.ptw_mshr_occupancy() == 2 && model.stats().memory_port_rejections > 0 &&
        model.take_completed().empty(), "next-level retry lost the shared PTW entry");
  port.accepting = true;
  check_responses(model, port);
  check(model.stats().peak_ptw_mshrs == 2, "PTW MSHR hard limit exceeded");
  std::cout << "2-MSHR test: full table blocks new walks, upper-level retry reuses its entry\n";
}

void early_release(Config cfg) {
  cfg.pwc_leaf_wait_release = true;
  TestPort port;
  Model model(cfg, &port);
  map_pages(model);
  warm_pwc(model);
  port.accepting = false;
  port.returning = false;
  submit_pages(model);
  advance(model, 160);
  check(model.occupancy()[3] == 4 && model.ptw_mshr_occupancy() == 0 &&
        model.stats().leaf_wait.releases == 0 && model.stats().memory_port_rejections > 0,
        "refused first PTE read must keep the context and cannot allocate a step");

  port.accepting = true;
  advance(model, 160);
  check(model.occupancy()[1] == pages.size() && model.occupancy()[2] == 0 &&
        model.occupancy()[3] == 0 && model.ptw_mshr_occupancy() == 0 &&
        port.pending.size() == 5 && model.stats().leaf_wait.releases == pages.size() &&
        model.take_completed().empty(), "detached leaf must retain its STLB and line return association");
  check_responses(model, port);
  check(model.stats().leaf_wait.releases_completed == pages.size(), "missing detached PTE completion");
  std::cout << "early release: 6 STLB entries await 5 PTE lines with 0 retained PTW entries\n";
}
} // namespace

int main(int argc, char** argv) {
  check(argc == 2, "usage: shared_ptw_test MMU_CFG");
  const auto cfg = Config::read(argv[1]);
  check(cfg.walkers == 1 && cfg.walk_context_limit() == 4 && cfg.ptw_mshr_size == 4 &&
        cfg.ptw_queue_entries == 4 && cfg.itlb_mshrs == 4 && cfg.l1_mshrs == 8 &&
        cfg.stlb_mshrs == 16 && cfg.memory_slots == 0 && cfg.walk_ports == 1 &&
        !cfg.pwc_leaf_wait_release && !cfg.l1_stride_compression, "wrong new baseline configuration");
  concurrent_walks(cfg);
  mshr_backpressure(cfg);
  early_release(cfg);
}
