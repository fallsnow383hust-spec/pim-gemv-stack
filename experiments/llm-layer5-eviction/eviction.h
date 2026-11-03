#pragma once
#include "mmu.h"
#include <array>
#include <cstdio>
#include <cstdlib>
#include <unordered_map>

namespace pim::mmu::eviction {
using U = unsigned long long;
struct Life {
  U count = 0, pending = 0, last = 0;
  bool ever_returned = false;
};
struct Page {
  unsigned role = 0;
  std::array<Life,2> level{};
};
struct Counts {
  U evicted = 0, returned = 0, pages = 0, returned_pages = 0;
};
struct Observer {
  std::unordered_map<U,Page> pages;
  Counts counts[3][2]{};
  U demands[3]{}, marked[3]{};
  U warmup = std::stoull(std::getenv("PREF_ROI"));

  void demand(const Request& r, U cycle) {
    if (r.kind != Kind::Demand || !r.pim || r.instruction <= warmup) return;
    if (r.asid != 1 || (r.operand_role != 1 && r.operand_role != 2)) std::abort();
    const auto vpn = r.va >> 12;
    auto& page = pages[vpn];
    if (!page.role) { page.role = r.operand_role; ++marked[page.role]; }
    if (page.role != r.operand_role) std::abort();
    ++demands[page.role];
    for (unsigned level=0; level<2; ++level) {
      auto& life = page.level[level];
      if (!life.pending) continue;
      auto& c = counts[page.role][level];
      if (c.returned == 0)
        std::fprintf(stderr,"EV_EXAMPLE %u %u %llu %llu %llu\n",page.role,level,U(vpn),life.last,cycle);
      c.returned += life.pending;
      life.pending = 0;
      if (!life.ever_returned) { ++c.returned_pages; life.ever_returned = true; }
    }
  }
  void displaced(unsigned level, const Entry& old, U cycle) {
    if (old.asid != 1) return;
    if (old.shift != 12) std::abort();
    auto it = pages.find(old.va >> 12);
    if (it == pages.end()) return; // No measured PIM demand has used this page yet.
    auto& life = it->second.level[level];
    auto& c = counts[it->second.role][level];
    if (life.count++ == 0) ++c.pages;
    ++life.pending;
    ++c.evicted;
    life.last = cycle;
  }
  ~Observer() {
    U unreturned[3][2]{};
    for (const auto& kv : pages)
      for (unsigned level=0; level<2; ++level) unreturned[kv.second.role][level]+=kv.second.level[level].pending;
    for (unsigned r=1; r<=2; ++r) for (unsigned l=0; l<2; ++l) {
      const auto& c=counts[r][l];
      if (c.returned+unreturned[r][l]!=c.evicted) std::abort();
      std::fprintf(stderr,"EV_TOTAL %u %u %llu %llu %llu %llu %llu %llu %llu\n",r,l,
                   demands[r],marked[r],c.evicted,c.returned,unreturned[r][l],c.pages,c.returned_pages);
    }
  }
};
inline Observer& observer() { static Observer state; return state; }
inline void insert(unsigned level, Cache& cache, const Entry& entry, U cycle) {
  auto old=cache.insert(entry);
  if (old && (old->asid!=entry.asid || old->va!=entry.va || old->shift!=entry.shift))
    observer().displaced(level,*old,cycle);
}
}
