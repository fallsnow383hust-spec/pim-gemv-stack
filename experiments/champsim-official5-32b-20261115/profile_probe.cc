#include "mmu.h"
#include <iostream>

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  using namespace pim::mmu;
  const auto c = Config::read(argv[1]);
  std::cout << "depth " << page_table_levels << ' ' << c.model_itlb << '\n';
  const auto tlb = [](const char* name, CacheConfig t, unsigned mshrs, unsigned ports) {
    std::cout << name << ' ' << t.entries / t.ways << ' ' << t.ways << ' ' << t.latency
              << ' ' << mshrs << ' ' << ports << '\n';
  };
  tlb("ITLB", c.itlb, c.itlb_mshrs, c.itlb_ports);
  tlb("DTLB", c.l1, c.l1_mshrs, c.l1_ports);
  tlb("STLB", c.stlb, c.stlb_mshrs, c.stlb_ports);
  for (unsigned i = 0; i < c.psc.size(); ++i) {
    const auto t = c.psc[i];
    std::cout << "PSCL" << page_table_levels - i << ' ' << t.entries / t.ways << ' ' << t.ways << '\n';
  }
  std::cout << "PTW " << c.ptw_queue_entries << ' ' << c.walk_ports << ' ' << c.walkers
            << ' ' << c.memory_slots << ' ' << c.memory_ports << ' ' << c.fill_ports << '\n';
}
