#pragma once
#include "mmu.h"
#include "operable.h"

namespace pim::mmu {
// Stage 2 boundary: tested against real ChampSim operable/clock, but NOT wired
// into O3_CPU, its stock PTW, its channel queues, or the stock cache hierarchy.
// Stage 3 owns those connections and the one-ROB-instruction PIM semantics.
class ChampSimAdapter : public champsim::operable {
 public:
  ChampSimAdapter(champsim::chrono::picoseconds period, Config config = {})
      : champsim::operable(period), mmu(config) {}
  Model mmu;
  long operate() override {
    auto previous = mmu.stats().completed;
    mmu.tick();
    return static_cast<long>(mmu.stats().completed - previous);
  }
};
} // namespace pim::mmu
