#pragma once
#include "dram_controller.h"
#include "layout_sha256.h"
#include <fstream>
#include <stdexcept>

namespace pim::ooo {
inline json install_paired(Pipeline& pipe, std::vector<mmu::Entry> pages, uint64_t capacity) {
  const auto check=[](bool b){if(!b) throw std::runtime_error("paired layout validation failed");};
  std::ifstream file(std::getenv("PAIR_LAYOUT"));
  const json plan=json::parse(std::string(std::istreambuf_iterator<char>(file),{}));
  const std::string mode=std::getenv("PAIR_PAGES");
  check((mode=="4k" || mode=="2m") && plan.at("dram_bytes")==capacity);
  const auto& regions=plan.at("regions");
  const auto sha=layout_sha256(regions.dump());
  const auto layout_id=layout_sha256(json::array({sha,mode,"paired-v1"}).dump());
  check(sha==plan.at("data_and_table_sha256") && layout_id==plan.at("layout_ids").at(mode));
  std::sort(pages.begin(),pages.end(),[](const auto& a,const auto& b){return a.va<b.va;});
  std::size_t index=0, huge=0, small=0;
  for(const auto& region:regions) {
    const uint64_t va=region.at(0), pa=region.at(1);
    const auto frames=region.at(2).get<std::array<uint64_t,4>>();
    check((va%2097152)==0 && (pa%2097152)==0 && pa+2097152<=capacity);
    const auto& runs=region.at(3);
    const bool large=mode=="2m" && runs.size()==1 && runs[0][0]==0 && runs[0][1]==512;
    for(const auto& run:runs) {
      const unsigned first=run.at(0), count=run.at(1);
      check(count && first+count<=512);
      for(unsigned n=first;n<first+count;++n) {
        check(index<pages.size());
        auto e=pages[index++];
        check(e.asid==1 && e.va==va+4096ULL*n && e.shift==12 && e.readable && e.writable);
        if(large && n) continue;
        e.pa=pa+4096ULL*n; e.shift=large?21:12;
        std::array<mmu::u64,4> ptes{};
        for(unsigned l=0;l<4;++l) {
          check(frames[l]+4096<=capacity && (frames[l]%4096)==0);
          ptes[l]=frames[l]+((e.va>>(39-9*l))&511)*8;
        }
        pipe.map_at(e,ptes);
        if(large) ++huge; else ++small;
      }
    }
  }
  check(index==pages.size() && index==huge*512+small && index==plan.at("data_pages"));
  check(mode=="4k" || huge==plan.at("large_candidates"));
  return {{"schema","paired-v1"},{"data_and_table_sha256",sha},{"layout_sha256",layout_id},
    {"data_pages",index},{"page_size_mode",mode},{"large_leaves",huge},{"small_leaves",small},
    {"reserved_table_frames",plan.at("table_frames")},{"dram_bytes",capacity}};
}
}
