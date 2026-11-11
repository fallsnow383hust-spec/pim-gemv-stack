#include "runner.h"
#include "physical_layout.h"
#include "layout_sha256.h"
#include "vmem.h"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <stdexcept>
#include <unistd.h>
namespace pim::ooo {
namespace {
constexpr unsigned levels = mmu::page_table_levels;
void ensure(bool b,const char* s){if(!b)throw std::runtime_error(s);}
template<class F> void rejects(F f){bool failed=false;try{f();}catch(const std::exception&){failed=true;}ensure(failed,"invalid layout accepted");}
MemoryConfig small(){MemoryConfig c;c.enabled=true;c.rows=1024;c.columns=1024;c.ranks=1;c.bankgroups=4;c.banks=4;c.channels=2;c.refreshes=1024;
  c.l1d={16,4,8,2,1,2,2};c.l2={32,4,16,4,1,2,2};c.llc={64,8,32,8,1,2,2};return c;}
std::vector<mmu::Entry> pages(){return {{7,4096,0x100000000,12},{7,8192,0x100001000,12},{7,511*4096,0x100002000,12},{7,512*4096,0x100003000,12}};}
LayoutConfig native(){LayoutConfig c;c.policy="champsim";return c;}
mmu::Response translate(mmu::Model& m,SharedHierarchy& h,u64 tag,u64 va,bool pim=true){
  mmu::Request req{tag,7,va};req.pim=pim;ensure(m.submit(req),"request rejected");
  for(unsigned i=0;i<100000&&(!m.idle()||!h.idle());++i){h.tick();m.tick();}
  ensure(m.idle()&&h.idle(),"walk did not drain");auto r=m.take_completed();ensure(r.size()==1,"response conservation");return r.front();
}
Workload workload(){
  Workload w;for(u64 i=0;i<34;++i)w.mappings.push_back({0,0x200000+i*4096,0x100000000+i*4096,12});
  for(u64 id=1;id<=3;++id){
    auto op=instruction(id,Kind::Pim,{128,129,130,64,65},{64,65});auto& r=*op.pim_record;
    r.address_sources=3;r.matrix=0x200000;r.vector=0x221000;r.stride=4096;r.valid_k=32;w.instructions.push_back(op);
  }
  return w;
}
}
int layout_self_test(){
  std::vector<std::pair<std::string,std::function<void()>>> tests;
  const auto test=[&](std::string s,std::function<void()> f){tests.emplace_back(std::move(s),std::move(f));};
  test("sha256_known_vectors",[]{
    ensure(layout_sha256("")=="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","empty hash");
    ensure(layout_sha256("abc")=="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad","abc hash");
    ensure(layout_sha256(std::string(1000000,'a'))=="cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0","long hash");
  });
  test("native_data_and_each_PTE_match_unmodified_VirtualMemory",[]{
    SharedHierarchy h(small());auto input=pages();input.push_back({8,4096,0,12});
    const auto layout=make_physical_layout(input,h.layout_memory(),native());
    VirtualMemory reference(champsim::data::bytes{4096},levels,champsim::chrono::clock::duration::zero(),h.layout_memory());
    for(const auto& row:layout.rows){const auto vpn=champsim::page_number{champsim::address{row.entry.va}};
      for(unsigned i=0;i<levels;++i)ensure(row.ptes[i]==reference.get_pte_pa(row.entry.asid,vpn,levels-i).first.to<uint64_t>(),"PTE differs from native");
      ensure(row.entry.pa==champsim::address{reference.va_to_pa(row.entry.asid,vpn).first}.to<uint64_t>(),"data PA differs from native");
    }
    ensure(layout.rows[0].ptes[0]==0,"native zero root changed");
    ensure(layout.rows[1].ptes[levels-1]==layout.rows[0].ptes[levels-1]+8,"adjacent VPN PTE stride");
    ensure((layout.rows[2].ptes[levels-1]&4095)==511*8 && (layout.rows[3].ptes[levels-1]&4095)==0,"512-entry boundary");
    ensure((layout.rows[2].ptes[levels-1]>>12)!=(layout.rows[3].ptes[levels-1]>>12),"PTE page crossing lost");
    ensure(h.stats().pte_issued==0 && h.stats().data_issued==0,"setup warmed caches");
  });
  test("fixed_inventory_and_seed_ignore_old_PA_and_input_order",[]{
    SharedHierarchy h(small());auto c=native();const auto a=make_physical_layout(pages(),h.layout_memory(),c);
    auto input=pages();std::reverse(input.begin(),input.end());for(auto& e:input)e.pa=0xdead000;
    const auto b=make_physical_layout(input,h.layout_memory(),c);ensure(a.metadata["layout_sha256"]==b.metadata["layout_sha256"],"old PAs/order leaked");
    c.seed=42;const auto x=make_physical_layout(input,h.layout_memory(),c),y=make_physical_layout(input,h.layout_memory(),c);
    ensure(x.metadata["layout_sha256"]==y.metadata["layout_sha256"],"seed is not deterministic");
    ensure(x.rows[0].entry.pa!=a.rows[0].entry.pa,"randomization unused");
  });
  test("manifest_roundtrip_tamper_inventory_and_overwrite_rejected",[]{
    SharedHierarchy h(small());auto c=native();c.manifest_out="layout-"+std::to_string(getpid())+".json";
    auto a=make_physical_layout(pages(),h.layout_memory(),c);rejects([&]{make_physical_layout(pages(),h.layout_memory(),c);});
    c.manifest_in=c.manifest_out;c.manifest_out.clear();auto b=make_physical_layout(pages(),h.layout_memory(),c);
    ensure(a.metadata["layout_sha256"]==b.metadata["layout_sha256"],"manifest changed layout");
    auto p=pages();p.pop_back();rejects([&]{make_physical_layout(p,h.layout_memory(),c);});
    std::ifstream f(c.manifest_in);auto j=json::parse(f);j["rows"][0][2]=12345;
    c.manifest_in+=".corrupt";{std::ofstream out(c.manifest_in);out<<j.dump();}
    rejects([&]{make_physical_layout(pages(),h.layout_memory(),c);});
  });
  test("unsupported_pages_duplicates_and_capacity_fail_closed",[]{
    SharedHierarchy h(small());auto p=pages();p[0].shift=21;rejects([&]{make_physical_layout(p,h.layout_memory(),native());});
    p=pages();p.push_back(p.front());rejects([&]{make_physical_layout(p,h.layout_memory(),native());});
    p=pages();p[0].va=0xffff800000001000ULL;rejects([&]{make_physical_layout(p,h.layout_memory(),native());});
    p.clear();for(u64 i=0;i<static_cast<u64>(h.layout_memory().size().count())/4096;++i)p.push_back({7,(i+1)*4096,0,12});
    rejects([&]{make_physical_layout(p,h.layout_memory(),native());});
  });
  test("zero_root_cold_walk_PWC_and_finite_TLB_fills",[]{
    for(bool pwc:{false,true}){
      SharedHierarchy h(small());auto layout=make_physical_layout(pages(),h.layout_memory(),native());
      mmu::Config c;c.pim_perfect_pwc=pwc;c.l1.entries=c.l1.ways=1;mmu::Model m(c,&h);
      for(const auto& row:layout.rows)m.map_at(row.entry,row.ptes);
      auto r=translate(m,h,1,4096+23);ensure(!r.fault&&r.pa==layout.rows[0].entry.pa+23,"zero-root walk result");
      ensure(m.stats().pte_references==(pwc?1u:levels),"PWC leaf/ordinary four-step walk");
      ensure(translate(m,h,2,4096+23).path=="l1","walk omitted L1 fill");
      translate(m,h,3,8192+23);ensure(translate(m,h,4,4096+23).path=="stlb","walk omitted STLB fill");
      ensure(translate(m,h,5,4096+23).path=="l1","STLB omitted L1 fill");
      rejects([&]{m.map_at(layout.rows[0].entry,layout.rows[0].ptes);});
    }
  });
  test("native_zero_root_TLB_oracles",[]{
    for(bool stlb:{false,true}){
      SharedHierarchy h(small());auto layout=make_physical_layout(pages(),h.layout_memory(),native());
      mmu::Config c;c.tlb_oracle_normal_lookup=true;c.pim_perfect_l1=!stlb;c.pim_perfect_stlb=stlb;mmu::Model m(c,&h);
      for(const auto& row:layout.rows)m.map_at(row.entry,row.ptes);
      auto r=translate(m,h,1,4096+23);ensure(!r.fault&&r.pa==layout.rows[0].entry.pa+23,"zero-root oracle PA");
      ensure(m.stats().pte_references==0,"TLB oracle walked");
      if(stlb)ensure(translate(m,h,2,4096+23,false).path=="l1","STLB oracle omitted L1 fill");
    }
  });
  test("native_PTE_oracles_preserve_hierarchy_and_return_conservation",[]{
    unsigned target=0;for(const auto* name:{"l1d","l2","llc"}){
      ++target;SharedHierarchy h(small());const auto layout=make_physical_layout(pages(),h.layout_memory(),native());
      mmu::Config c;c.pim_pte_cache_hit=name;mmu::Model m(c,&h);for(const auto& row:layout.rows)m.map_at(row.entry,row.ptes);
      const auto r=translate(m,h,1,4096+23);ensure(!r.fault&&r.pa==layout.rows[0].entry.pa+23,"PTE oracle PA");
      ensure(m.stats().pte_references==levels && h.stats().oracle_issued==levels && h.stats().oracle_completed==levels,"PTE read conservation");
      ensure(h.stats().oracle_return_levels[target]==levels && h.stats().oracle_return_levels[0]==0,"wrong hierarchy return");
      const std::array<CacheTrafficStats,3> s{h.l1d_stats(),h.l2_stats(),h.llc_stats()};ensure(s[target-1].oracle_forwards==0,"target forwarded reads");
      ensure(translate(m,h,2,4096+23,false).path=="l1","PTE oracle omitted normal TLB fill");
    }
  });
  test("all_eight_cases_two_models_share_identical_layout",[]{
    json expected;
    for(const auto* model:{"matrix_base_vector","expanded"})for(unsigned kind=0;kind<8;++kind){
      auto mem=small();mem.layout=native();Config c;c.pim_address_mode=model;c.tlb_oracle_normal_lookup=true;c.stage524_diagnostics=true;
      c.pim_perfect_l1=kind==1;c.pim_perfect_stlb=kind==2;c.pim_perfect_pwc=kind==3;
      if(kind>=4&&kind<=6)c.pim_pte_cache_hit=std::array<const char*,3>{"l1d","l2","llc"}[kind-4];
      if(kind==7){c.prefetch.policy="pc_role_stride";c.prefetch.scope="pim";}
      const auto run=simulate(workload(),c,{}, {},mem);
      ensure(run.summary["status"]=="passed"&&run.summary["retired"]==3,"pipeline native-layout smoke");
      const auto digest=run.summary["physical_layout"]["layout_sha256"];
      if(expected.is_null())expected=digest;else ensure(expected==digest,"oracle/model changed physical layout");
    }
  });
  test("configured_canonical_width_and_all_five_PTE_addresses",[]{
    ensure(mmu::PageTable::canonical((u64{1}<<(mmu::virtual_address_bits-1))-1),"lower canonical endpoint");
    ensure(!mmu::PageTable::canonical(u64{1}<<(mmu::virtual_address_bits-1)),"noncanonical gap accepted");
    ensure(mmu::PageTable::canonical(~((u64{1}<<(mmu::virtual_address_bits-1))-1)),"upper canonical endpoint");
    ensure(mmu::PageTable::canonical((u64{1}<<48)+4096)==(levels==5),"four/five-level VA distinction");
    if constexpr (levels==5) {
      SharedHierarchy h(small());
      auto p=pages();p.push_back({7,(u64{1}<<48)+4096,0,12});
      const auto layout=make_physical_layout(p,h.layout_memory(),native());
      ensure(layout.metadata["page_table_levels"]==5,"layout did not declare five levels");
      ensure(layout.rows.front().ptes[0]+8==layout.rows.back().ptes[0],"L5 index did not change");
      mmu::Model m({},&h);for(const auto& row:layout.rows)m.map_at(row.entry,row.ptes);
      auto a=translate(m,h,1,4096+37,false);
      ensure(!a.fault&&a.pa==layout.rows.front().entry.pa+37,"five-level CPU walk address");
      ensure(m.stats().pte_references==5,"cold CPU walk did not read five descriptors");
      auto b=translate(m,h,2,(u64{1}<<48)+4096+37);
      ensure(!b.fault&&b.pa==layout.rows.back().entry.pa+37,"different L5 branch was aliased");
      ensure(m.stats().pte_references==10,"PWC falsely reused a different L5 prefix");
      auto c=translate(m,h,3,8192+37);
      ensure(!c.fault&&c.pa==layout.rows[1].entry.pa+37,"PWC eviction changed physical mapping");
      ensure(m.stats().psc_all.level_hits.size()==4,"missing L5 PSC statistics");
    }
  });
  test("five_level_Oracle_preserves_CPU_walk_and_leaf_permissions",[]{
    if constexpr (levels==5) {
      for (unsigned kind=0;kind<7;++kind) {
        SharedHierarchy h(small());auto p=pages();p.back().readable=false;p.back().writable=false;
        const auto layout=make_physical_layout(p,h.layout_memory(),native());
        mmu::Config c;c.tlb_oracle_normal_lookup=true;
        c.pim_perfect_l1=kind==1;c.pim_perfect_stlb=kind==2;c.pim_perfect_pwc=kind==3;
        if(kind>=4)c.pim_pte_cache_hit=std::array<const char*,3>{"l1d","l2","llc"}[kind-4];
        mmu::Model cpu(c,&h);for(const auto& row:layout.rows)cpu.map_at(row.entry,row.ptes);
        ensure(!translate(cpu,h,1,4096,false).fault,"CPU walk failed");
        ensure(cpu.stats().pte_references==5&&h.stats().oracle_issued==0,"PIM-only Oracle modified CPU walk");
        ensure(translate(cpu,h,2,512*4096,true).fault,"Oracle bypassed leaf permissions");
      }
    }
  });

  unsigned failed=0;for(const auto& [name,body]:tests){std::cout<<"RUN\t"<<name<<std::endl;try{body();std::cout<<"PASS\t"<<name<<std::endl;}catch(const std::exception& e){++failed;std::cout<<"FAIL\t"<<name<<'\t'<<e.what()<<std::endl;}}
  std::cout<<"LAYOUT_SUMMARY\t"<<tests.size()<<'\t'<<failed<<'\n';return failed?1:0;
}
}
