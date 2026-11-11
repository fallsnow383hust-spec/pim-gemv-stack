#include "physical_layout.h"
#include "layout_sha256.h"
#include "vmem.h"
#include "dram_controller.h"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <limits>
#include <set>
#include <stdexcept>
#include <tuple>
#include <fcntl.h>
#include <unistd.h>

namespace pim::ooo {
namespace {
constexpr unsigned levels = mmu::page_table_levels;
using mmu::u64;
using json=nlohmann::json;
void check(bool b,const char* message){if(!b)throw std::invalid_argument(message);}
constexpr u64 page_size=4096, max_manifest_bytes=512ULL*1024*1024;
u64 table_base(u64 v){return v&~u64{4095};}
// Exclusive creation: a previous layout/evidence file is never overwritten.
void write_new(const std::string& path,const std::string& text){
  check(text.size()<=max_manifest_bytes,"layout manifest exceeds 512 MiB limit");
  const int fd=::open(path.c_str(),O_WRONLY|O_CREAT|O_EXCL,0600);
  if(fd<0)throw std::runtime_error("cannot create new layout manifest: "+path);
  std::size_t pos=0;
  while(pos<text.size()){
    const auto n=::write(fd,text.data()+pos,text.size()-pos);
    if(n<=0){::close(fd);throw std::runtime_error("layout manifest write failed; partial evidence retained");}
    pos+=static_cast<std::size_t>(n);
  }
  const int synced=::fsync(fd),closed=::close(fd);
  check(synced==0 && closed==0,"layout manifest flush failed");
}
}
PhysicalLayout make_physical_layout(std::vector<mmu::Entry> pages,MEMORY_CONTROLLER& dram,const LayoutConfig& config){
  check(config.policy=="champsim","expected explicit champsim layout policy");
  check(!pages.empty(),"empty virtual-page inventory");
  check(config.manifest_in.empty()||config.manifest_out.empty(),"choose manifest input or output, not both");
  std::sort(pages.begin(),pages.end(),[](const auto& a,const auto& b){return std::tie(a.asid,a.va)<std::tie(b.asid,b.va);});
  const u64 capacity=dram.size().count();
  check(capacity>1024*1024,"DRAM too small for native page allocator");
  json inventory=json::array();
  std::set<std::tuple<u64,unsigned,u64>> table_keys;
  for(std::size_t i=0;i<pages.size();++i){
    const auto& e=pages[i];
    check(e.shift==12,"ChampSim layout adapter currently supports 4 KiB leaves only");
    check(e.asid<=std::numeric_limits<uint32_t>::max(),"ASID exceeds native allocator namespace");
    check(mmu::PageTable::canonical(e.va)&&!(e.va&4095),"invalid virtual-page base");
    check((e.va>>(mmu::virtual_address_bits-1))==0,"native layout currently supports lower-canonical userspace VAs only");
    check(i==0||e.asid!=pages[i-1].asid||e.va!=pages[i-1].va,"duplicate virtual-page inventory entry");
    inventory.push_back({e.asid,e.va,e.readable,e.writable});
    for(unsigned level=1;level<=levels;++level)table_keys.emplace(e.asid,level,e.va>>(12+9*level));
  }
  // Native ppage_pop refills on exhaustion. Fail first instead: never recycle a
  // frame still assigned to another data/table page. Include its eager spare.
  const u64 available=(capacity-1024*1024)/page_size;
  check(pages.size()+table_keys.size()+2<available,"layout exceeds physical frame capacity; native refill prohibited");
  json contract={{"schema","pim-champsim-layout-v1"},{"allocator","ChampSim::VirtualMemory"},
    {"vmem_cc_sha256",PIM_VMEM_CC_SHA256},{"vmem_h_sha256",PIM_VMEM_H_SHA256},
    {"dram_bytes",capacity},{"page_size",page_size},{"page_table_levels",levels},{"virtual_address_scope",(levels==4 ? "lower_canonical_48bit" : "lower_canonical_57bit")},
    {"seed",config.seed?json(*config.seed):json(nullptr)},
    {"allocation_order",(levels==4 ? "sorted_asid_va; each page: PTE levels 4,3,2,1 then data" : "sorted_asid_va; each page: PTE levels 5,4,3,2,1 then data")},
    {"allocation_timing","host_setup_before_simulation; no minor-fault timing or cache/TLB warming"},
    {"inventory_sha256",layout_sha256(inventory.dump())},{"data_pages",pages.size()}};
  json serialized=json::array();
  if(!config.manifest_in.empty()){
    check(std::filesystem::file_size(config.manifest_in)<=max_manifest_bytes,"layout input exceeds size limit");
    std::ifstream file(config.manifest_in);const auto saved=json::parse(file);
    check(saved.at("contract")==contract,"layout manifest contract/inventory mismatch");
    serialized=saved.at("rows");
    check(saved.at("layout_sha256")==layout_sha256(json{{"contract",contract},{"rows",serialized}}.dump()),"layout manifest SHA256 mismatch");
  }else{
    // Reuse the unmodified pinned implementation. No reimplementation of its
    // free list, permutation, PTE-page placement or PTE-index calculation.
    VirtualMemory vm(champsim::data::bytes{page_size},levels,champsim::chrono::clock::duration::zero(),dram,config.seed);
    for(const auto& e:pages){
      const auto vpn=champsim::page_number{champsim::address{e.va}};
      std::array<u64,levels> ptes{};
      for(unsigned i=0;i<levels;++i)ptes[i]=vm.get_pte_pa(static_cast<uint32_t>(e.asid),vpn,levels-i).first.to<uint64_t>();
      const auto pa=champsim::address{vm.va_to_pa(static_cast<uint32_t>(e.asid),vpn).first}.to<uint64_t>();
      serialized.push_back({e.asid,e.va,pa,e.readable,e.writable,ptes});
    }
  }
  check(serialized.is_array()&&serialized.size()==pages.size(),"layout manifest page count mismatch");
  PhysicalLayout result;result.rows.reserve(pages.size());
  std::set<u64> data_frames,table_frames;
  std::map<std::tuple<u64,unsigned,u64>,u64> key_to_frame;
  std::map<u64,std::tuple<u64,unsigned,u64>> frame_to_key;
  for(std::size_t i=0;i<pages.size();++i){
    const auto& row=serialized.at(i);const auto& expected=pages[i];
    check(row.is_array()&&row.size()==6,"invalid layout row");
    check(row.at(0)==expected.asid&&row.at(1)==expected.va&&row.at(3)==expected.readable&&row.at(4)==expected.writable,"layout row inventory mismatch");
    LayoutRow r{expected,row.at(5).get<std::array<u64,levels>>()};r.entry.pa=row.at(2).get<u64>();
    check(!(r.entry.pa&4095)&&r.entry.pa<=capacity-page_size,"invalid native data frame");
    check(data_frames.insert(r.entry.pa).second,"duplicate native data frame (shared mappings unsupported)");
    for(unsigned j=0;j<levels;++j){
      const auto pte=r.ptes[j],frame=table_base(pte);const auto level=levels-j;
      check(pte<=capacity-8&&(pte&4095)==((expected.va>>(12+9*(level-1)))&511)*8,"invalid native PTE offset/range");
      const auto key=std::make_tuple(expected.asid,level,expected.va>>(12+9*level));
      auto [a,new_key]=key_to_frame.emplace(key,frame);check(new_key||a->second==frame,"one page-table prefix uses multiple frames");
      auto [b,new_frame]=frame_to_key.emplace(frame,key);check(new_frame||b->second==key,"page-table frame aliases another table");
      table_frames.insert(frame);
    }
    result.rows.push_back(r);
  }
  for(auto frame:table_frames)check(data_frames.count(frame)==0,"data and page-table frames overlap");
  const auto digest=layout_sha256(json{{"contract",contract},{"rows",serialized}}.dump());
  result.metadata=contract;result.metadata["layout_sha256"]=digest;result.metadata["page_table_pages"]=table_frames.size();
  result.metadata["source"]=config.manifest_in.empty()?"native_allocator":"verified_manifest";
  result.metadata["trace_pa_ignored"]=true;
  if(!config.manifest_out.empty())write_new(config.manifest_out,json{{"contract",contract},{"rows",serialized},{"layout_sha256",digest}}.dump()+"\n");
  return result;
}
}
