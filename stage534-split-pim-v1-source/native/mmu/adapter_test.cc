#include "champsim_adapter.h"
#include <iostream>
#include <stdexcept>

int main() {
  using namespace pim::mmu;
  Config c;
  ChampSimAdapter adapter(champsim::chrono::picoseconds{500}, c);
  Model direct(c);
  for (Model* m : {&adapter.mmu, &direct}) {
    m->map({1, 0x200000, 0x800000, 21});
    if (!m->submit({1, 1, 0x201234})) throw std::runtime_error("submission rejected");
  }
  champsim::chrono::clock clock;
  for (unsigned cycle = 0; cycle < 300; ++cycle) {
    clock.tick(champsim::chrono::picoseconds{500});
    adapter.operate_on(clock);
    direct.tick();
    if (adapter.mmu.cycle() != direct.cycle()) throw std::runtime_error("clock drift");
  }
  auto a = adapter.mmu.take_completed(), b = direct.take_completed();
  if (a.size() != 1 || b.size() != 1 || a[0].pa != 0x801234 || a[0].completed != b[0].completed ||
      adapter.mmu.stats().pte_references != 3 || !adapter.mmu.idle()) throw std::runtime_error("adapter differs from standalone");
  // Multiple simulated clock edges per invocation must also work.
  clock.tick(champsim::chrono::picoseconds{1500});
  adapter.operate_on(clock);
  if (adapter.mmu.cycle() != 303) throw std::runtime_error("batched operate_on failure");
  std::cout << "PASS\tactual ChampSim clock adapter\t2MB latency=" << a[0].completed - a[0].submitted << "\n";
}
