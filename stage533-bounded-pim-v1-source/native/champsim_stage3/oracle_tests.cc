#include "runner.h"
#include <functional>
#include <iostream>
#include <numeric>
#include <stdexcept>

namespace pim::ooo {
namespace {
void ensure(bool v, const char* s) { if (!v) throw std::runtime_error(s); }
MemoryConfig memory() {
  MemoryConfig c; c.enabled = true;
  c.l1d = {4, 2, 2, 4, 1, 2, 1}; c.l2 = {8, 2, 4, 14, 1, 2, 1}; c.llc = {16, 2, 8, 40, 1, 2, 1};
  c.rows = 1024; c.columns = 1024; c.ranks = 1; c.bankgroups = 4; c.banks = 4; c.refreshes = 1024;
  c.trp = c.trcd = c.tcas = 4; c.tras = 8; return c;
}
u64 dram_reads(const SharedHierarchy& h) { auto d = h.dram_stats(); return d.read_row_hits + d.read_row_misses; }
u64 read_line(SharedHierarchy& h, u64 line, unsigned target) {
  ensure(h.issue_oracle(line, target), "read admission");
  u64 returned = 0, elapsed = 0;
  for (u64 c = 1; c < 100000; ++c) {
    h.tick(); auto replies = h.take_completed();
    for (auto r : replies) { ensure(r == line, "wrong physical return"); ++returned; elapsed = c; }
    if (returned && h.idle()) break;
  }
  ensure(returned == 1 && h.idle(), "read drain/conservation"); return elapsed;
}
void drain(mmu::Model& m, SharedHierarchy& h) {
  for (unsigned c = 0; c < 100000 && (!m.idle() || !h.idle()); ++c) { h.tick(); m.tick(); }
  ensure(m.idle() && h.idle(), "MMU/hierarchy drain");
}
mmu::Response translate(mmu::Model& m, SharedHierarchy& h, u64 tag, u64 va, bool pim, bool write = false) {
  mmu::Request r{tag, 7, va}; r.pim = pim; r.write = write; ensure(m.submit(r), "MMU admission");
  drain(m,h); auto replies=m.take_completed(); ensure(replies.size()==1, "one translation response"); return replies[0];
}
}
int oracle_self_test() {
  std::vector<std::pair<std::string, std::function<void()>>> cases;
  auto test = [&](std::string name, std::function<void()> f) { cases.emplace_back(std::move(name),std::move(f)); };
  test("stage524_cold_targets_traverse_real_levels_and_install_lines", [] {
    std::array<u64,3> latency{};
    for (unsigned target=1; target<=3; ++target) {
      SharedHierarchy h(memory()); latency[target-1]=read_line(h,0x100000,target);
      auto a=h.l1d_stats(), b=h.l2_stats(), c=h.llc_stats();
      const std::array<CacheTrafficStats,3> s{a,b,c};
      for(unsigned level=1;level<=3;++level) {
        ensure(s[level-1].oracle_forced_hits==(level==target ? 1u:0u), "wrong forced level");
        ensure(s[level-1].oracle_forwards==(level<target ? 1u:0u), "wrong forwarded path");
      }
      ensure(dram_reads(h)==0 && h.stats().oracle_return_levels[target]==1, "target read reached DRAM or wrong return");
      ensure(h.stats().oracle_forced_returns==1, "lost downstream force attribution");
      const auto issued=h.stats().oracle_issued;
      read_line(h,0x100000,0);
      ensure(h.l1d_stats().translation_hits==a.translation_hits+1 && dram_reads(h)==0, "normal upper cache refill absent");
      ensure(h.stats().oracle_issued==issued, "CPU-only request marked oracle");
    }
    ensure(latency[0]>=4 && latency[1]>=4+14 && latency[2]>=4+14+40, "front-level timing skipped");
    ensure(latency[0]<latency[1] && latency[1]<latency[2], "cold hierarchy latency ordering");
  });
  test("stage524_llc_oracle_retains_natural_L1_and_L2_hits", [] {
    SharedHierarchy h(memory()); read_line(h,0x200000,0); const auto dr=dram_reads(h);
    auto b=h.l2_stats(); auto c=h.llc_stats(); read_line(h,0x200000,3);
    ensure(h.stats().oracle_return_levels[1]==1 && h.l2_stats().translation_hits==b.translation_hits &&
      h.llc_stats().translation_hits==c.translation_hits, "L1 hit visited a lower level");
    h.invalidate_for_test(1,0x200000); c=h.llc_stats(); read_line(h,0x200000,3);
    ensure(h.stats().oracle_return_levels[2]==1 && h.llc_stats().translation_hits==c.translation_hits, "L2 hit visited LLC");
    h.invalidate_for_test(1,0x200000); h.invalidate_for_test(2,0x200000); read_line(h,0x200000,3);
    ensure(h.stats().oracle_return_levels[3]==1 && h.llc_stats().oracle_natural_hits==1 &&
      h.stats().oracle_forced_returns==0 && dram_reads(h)==dr, "natural LLC hit changed into synthetic hit");
  });
  test("stage524_finite_input_fill_bandwidth_and_MSHRs", [] {
    auto cfg=memory(); cfg.upper_rq=1; SharedHierarchy h(cfg);
    ensure(h.issue_oracle(0x300000,3), "first admission");
    ensure(!h.issue_oracle(0x301000,3), "finite queue bypassed");
    unsigned count=0; for(unsigned i=0;i<10000 && count<1;++i){h.tick(); count+=h.take_completed().size();}
    ensure(count==1, "first read lost");
    cfg=memory(); cfg.l1d.mshrs=1; cfg.l1d.tag_ports=4; SharedHierarchy h2(cfg);
    ensure(h2.issue_oracle(0x300000,3) && h2.issue_oracle(0x301000,3), "dual admission");
    std::vector<unsigned> completed;
    for(unsigned i=0;i<10000 && completed.size()<2;++i){h2.tick();for(auto line:h2.take_completed()){(void)line;completed.push_back(i);}}
    ensure(completed.size()==2 && completed[1]>completed[0], "finite miss resources bypassed");
    ensure(h2.llc_stats().oracle_forced_hits==2 && dram_reads(h2)==0, "backpressure escaped target");
    cfg=memory(); cfg.l1d.tag_ports=4; cfg.l1d.fill_ports=1; SharedHierarchy h3(cfg);
    ensure(h3.issue_oracle(0x300000,1) && h3.issue_oracle(0x301000,1), "dual L1 admission");
    completed.clear();
    for(unsigned i=0;i<10000 && completed.size()<2;++i){h3.tick();for(auto line:h3.take_completed()){(void)line;completed.push_back(i);}}
    ensure(completed.size()==2 && completed[1]>completed[0] && h3.l2_stats().translation_misses==0,
      "finite installation bandwidth bypassed or stalled oracle forwarded");
  });
  test("stage524_walk_all_page_sizes_fills_both_TLBs_and_preserves_permissions", [] {
    for(const auto target:{"l1d","l2","llc"}) for(unsigned shift:{12u,21u,30u}) {
      SharedHierarchy h(memory()); mmu::Config cfg; cfg.pim_pte_cache_hit=target; cfg.l1.entries=cfg.l1.ways=1;
      mmu::Model m(cfg,&h); const u64 va=1ULL<<shift;
      m.map({7,va,8ULL<<30,shift,true,false}); m.map({7,2*va,12ULL<<30,shift,true,true});
      auto r=translate(m,h,1,va+23,true);
      ensure(!r.fault && r.pa==(8ULL<<30)+23 && r.path=="walk", "mapping/page walk");
      ensure(m.stats().pte_references==4-(shift-12)/9 && h.stats().pte_issued==m.stats().pte_references,
        "intermediate or leaf descriptor skipped");
      const auto reads=h.stats().pte_issued;
      ensure(translate(m,h,2,va+23,false).path=="l1" && h.stats().pte_issued==reads, "walk did not fill L1 TLB");
      ensure(translate(m,h,3,va+23,true,true).fault, "write permission bypass");
      translate(m,h,4,2*va+23,true); // evicts the one-entry L1, retaining STLB
      ensure(translate(m,h,5,va+23,false).path=="stlb", "walk did not fill STLB");
      ensure(translate(m,h,6,va+23,false).path=="l1", "STLB hit did not refill L1");
      ensure(dram_reads(h)==0, "eligible walk read went to DRAM");
    }
  });
  test("stage524_real_PWC_skips_upper_descriptors_but_keeps_leaf", [] {
    SharedHierarchy h(memory()); mmu::Config cfg; cfg.pim_pte_cache_hit="llc";
    cfg.l1.entries=cfg.l1.ways=cfg.stlb.entries=cfg.stlb.ways=1;
    mmu::Model m(cfg,&h); m.map({7,4096,0x100000000,12});m.map({7,8192,0x100001000,12});
    translate(m,h,1,4096,true); auto before=m.stats().pte_references;
    translate(m,h,2,8192,true);
    ensure(m.stats().pte_references==before+1 && m.stats().psc_hits>0, "PWC skipped leaf or failed to skip parents");
  });
  test("stage524_CPU_only_reads_are_not_oracles_and_late_PIM_does_not_rewrite_issued_read", [] {
    SharedHierarchy h(memory()); mmu::Config cfg; cfg.pim_pte_cache_hit="llc";mmu::Model m(cfg,&h);
    m.map({7,4096,0x100000000,12});
    mmu::Request cpu{1,7,4096}; ensure(m.submit(cpu), "CPU submit");
    for(unsigned i=0;i<1000 && h.stats().pte_issued==0;++i){h.tick();m.tick();}
    ensure(h.stats().pte_issued==1 && h.stats().oracle_issued==0, "CPU request forced or first issue missing");
    mmu::Request pim{2,7,4096};pim.pim=true;ensure(m.submit(pim), "late PIM submit");
    drain(m,h);auto out=m.take_completed();
    ensure(out.size()==2 && !out[0].fault && !out[1].fault && m.stats().request_merges>0, "merged consumers lost");
    ensure(dram_reads(h)>0 && h.stats().oracle_issued<h.stats().pte_issued, "older CPU read retroactively forced");
  });
  test("stage524_same_line_descriptor_merge_conserves_reads_and_replies", [] {
    SharedHierarchy h(memory()); mmu::Config cfg;cfg.pim_pte_cache_hit="llc";mmu::Model m(cfg,&h);
    for(unsigned n=1;n<=4;++n){m.map({7,n*4096ULL,0x100000000ULL+n*4096ULL,12});}
    for(unsigned n=1;n<=4;++n){mmu::Request r{n,7,n*4096ULL};r.pim=true;ensure(m.submit(r),"submit");}
    drain(m,h);ensure(m.take_completed().size()==4 && m.stats().memory_line_merges>0,"same-line merge absent/lost response");
    ensure(h.stats().pte_issued==h.stats().pte_completed && h.stats().pte_issued<m.stats().pte_references,"physical transaction conservation");
  });
  test("stage524_TLB_oracles_retain_ports_mapping_and_STLB_refill", [] {
    for(bool stlb:{false,true}) {
      mmu::Config cfg;cfg.pim_perfect_l1=!stlb;cfg.pim_perfect_stlb=stlb;cfg.tlb_oracle_normal_lookup=true;
      cfg.l1_ports=1; mmu::Model m(cfg);m.map({7,4096,0x100000000,12});m.map({7,8192,0x100001000,12});
      for(unsigned i=1;i<=2;++i){mmu::Request r{i,7,i*4096ULL};r.pim=true;ensure(m.submit(r),"TLB submit");}
      m.run(); auto out=m.take_completed();ensure(out.size()==2 && m.stats().walks==0,"TLB oracle walked");
      ensure(out[1].completed>out[0].completed,"lookup port bypass");
      for(auto r:out)ensure(r.path==(stlb?"stlb":"l1") && !r.fault,"TLB return mapping/path");
      mmu::Request cpu{3,7,8192};ensure(m.submit(cpu),"CPU submit");m.run();out=m.take_completed();
      ensure(out[0].path==(stlb?"l1":"walk"),"TLB oracle target backing-store/refill contract");
    }
  });
  unsigned failed=0;
  for(auto& [name,f]:cases){try{f();std::cout<<"PASS\t"<<name<<'\n';}catch(const std::exception& e){++failed;std::cout<<"FAIL\t"<<name<<'\t'<<e.what()<<'\n';}}
  std::cout<<"ORACLE_SUMMARY\t"<<cases.size()<<'\t'<<failed<<'\n';return failed?1:0;
}
}
