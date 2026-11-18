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
  std::vector<u64> pending;
  bool drain = true;
  unsigned accepted = 0, rejected = 0;

  bool issue(u64 line) override {
    check(std::find(pending.begin(), pending.end(), line) == pending.end(),
          "MMU sent a duplicate physical line to the cache");
    if (pending.size() == 5) {
      ++rejected;
      return false;
    }
    pending.push_back(line);
    ++accepted;
    return true;
  }

  std::vector<u64> take_completed() override {
    std::vector<u64> responses;
    if (drain) {
      responses.swap(pending);
      std::reverse(responses.begin(), responses.end());
    }
    return responses;
  }
};

void exercise(unsigned limit) {
  Config cfg;
  cfg.l1_mshrs = 8;
  cfg.stlb_mshrs = 16;
  cfg.walkers = cfg.ptw_queue_entries = 4;
  cfg.memory_slots = limit;
  cfg.pwc_leaf_wait_release = true;
  TestPort port;
  Model model(cfg, &port);
  constexpr std::array<u64, 8> pages{8, 9, 16, 24, 32, 40, 48, 56};
  constexpr u64 physical_base = 0x400000;
  model.map({0, 0, physical_base, 12});
  for (auto page : pages)
    model.map({0, page << 12, physical_base + (page << 12), 12});
  check(model.submit({1, 0, 0}), "warm walk admission");
  model.run(3000);
  check(model.take_completed().size() == 1, "warm PWC walk");
  const auto warm_reads = port.accepted;
  port.drain = false;
  for (auto page : pages)
    check(model.submit({page, 0, (page << 12) + 3}), "test translation admission");
  for (unsigned tick = 0; tick < 300; ++tick) model.tick();
  check(port.pending.size() == (limit == 4 ? 4 : 5), "wrong binding resource");
  check((port.rejected > 0) == (limit == 0), "downstream refusal lost or invented");
  check((model.stats().memory_full_cycles > 0) == (limit == 4), "wrong MMU-full accounting");
  check(model.take_completed().empty(), "translation completed without a PTE response");
  port.drain = true;
  model.run(3000);
  const auto replies = model.take_completed();
  check(replies.size() == pages.size() && model.idle() && model.occupancy() == std::array<u64, 5>{},
        "lost waiter or leaked transaction");
  std::vector<u64> tags;
  for (const auto& reply : replies) {
    check(!reply.fault && reply.va == (reply.tag << 12) + 3 && reply.pa == physical_base + reply.va,
          "misrouted out-of-order PTE reply");
    tags.push_back(reply.tag);
  }
  std::sort(tags.begin(), tags.end());
  check(std::equal(tags.begin(), tags.end(), pages.begin()), "missing translation");
  check(port.accepted - warm_reads == 7 && model.stats().memory_line_merges > 0,
        "eight distinct VPNs on seven PTE lines must issue seven real reads");
  std::cout << "limit=" << limit << " peak_lines=" << model.stats().peak_memory
            << " cache_refusals=" << port.rejected << " measured_reads=" << port.accepted - warm_reads
            << " translations=" << replies.size() << '\n';
}
} // namespace

int main() {
  exercise(4);
  exercise(0);
}
