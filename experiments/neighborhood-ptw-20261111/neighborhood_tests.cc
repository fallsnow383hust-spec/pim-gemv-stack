#include "mmu.h"
#include <algorithm>
#include <functional>
#include <iostream>
#include <map>
#include <random>
#include <stdexcept>
#include <vector>
using namespace pim::mmu;
namespace {
void check(bool v,const char*s){if(!v)throw std::runtime_error(s);}
Config config(unsigned mshrs=16,unsigned walkers=1) {
 Config c;c.l1_mshrs=c.stlb_mshrs=mshrs;c.walkers=walkers;
 c.ptw_queue_entries=mshrs;c.ingress=128;c.memory_latency=12;return c;
}
NeighborhoodConfig on(unsigned width=1){NeighborhoodConfig n;n.enabled=true;n.scan_width=width;return n;}
struct Result {u64 cycles,walks,refs,transactions;NeighborhoodStats n;std::vector<Response> responses;};
Result done(Model&m) {
 m.run(100000);auto responses=m.take_completed();
 check(m.occupancy()==std::array<u64,5>{0,0,0,0,0},"resource leak");
 return {m.cycle(),m.stats().walks,m.stats().pte_references,m.stats().memory_transactions,m.neighborhood_stats(),responses};
}
Result siblings(bool enabled,unsigned mshrs=16,unsigned walkers=1,unsigned width=1,unsigned latency=12) {
 auto c=config(mshrs,walkers);c.memory_latency=latency;Model m(c,nullptr,{},enabled?on(width):NeighborhoodConfig{});
 for(u64 i=0;i<8;++i)m.map({0,i*4096,(100+i*13)*4096,12});
 for(u64 i=0;i<8;++i)check(m.submit({i,0,i*4096+66}),"submit");
 auto r=done(m);check(r.responses.size()==8,"sibling count");
 for(const auto&v:r.responses)check(!v.fault&&v.pa==(100+v.tag*13)*4096+66,"copied leader PPN instead of own PTE");
 check(r.n.candidates_peak<=mshrs,"scanned beyond MSHR reservoir");return r;
}
void report(const char*label,const Result&r){std::cout<<"METRIC\t"<<label<<"\t{\"levels\":"<<page_table_levels
 <<",\"cycles\":"<<r.cycles<<",\"walks\":"<<r.walks<<",\"pte_references\":"<<r.refs<<",\"transactions\":"<<r.transactions
 <<",\"scanned\":"<<r.n.scanned<<",\"updates\":"<<r.n.updates<<",\"leaf_completions\":"<<r.n.leaf_completions
 <<",\"nonleaf_updates\":"<<r.n.nonleaf_updates<<",\"resumed_walks\":"<<r.n.resumed_walks<<",\"walker_holds\":"<<r.n.walker_holds
 <<",\"candidates_peak\":"<<r.n.candidates_peak<<",\"scan_jobs_peak\":"<<r.n.scan_jobs_peak<<"}\n";}
struct Manual final:MemoryPort {
 bool accepting=true;u64 now=0;std::map<u64,u64> inflight;std::vector<u64> ready;
 bool issue(u64 line)override {if(!accepting)return false;check(!inflight.count(line),"duplicate external line");inflight[line]=now;return true;}
 std::vector<u64> take_completed()override {auto v=std::move(ready);ready.clear();return v;}
 void respond_one(bool reverse=false){if(inflight.empty())return;auto it=reverse?std::prev(inflight.end()):inflight.begin();ready.push_back(it->first);inflight.erase(it);}
};
void tick_until(Model&m,const std::function<bool()>&predicate) {for(unsigned i=0;i<10000&&!predicate();++i)m.tick();check(predicate(),"condition timed out");}
std::vector<std::pair<const char*,std::function<void()>>> tests;
}
int main(){
tests.push_back({"full_leaf_line_without_walkers_for_followers",[]{
 auto b=siblings(false),n=siblings(true);report("one-walker-baseline",b);report("one-walker-neighborhood",n);
 check(b.walks==8&&n.walks==1,"queued neighbors still acquire walkers");
 check(n.n.leaf_completions==7&&n.n.nonleaf_updates>0,"no queued progress/leaf fanout");
 check(n.refs<b.refs&&n.transactions<b.transactions,"no PTE traffic savings");
}});
tests.push_back({"real_four_mshr_four_walker_scope",[]{
 auto b=siblings(false,4,4),n=siblings(true,4,4);report("four-four-baseline",b);report("four-four-neighborhood",n);
 check(n.n.candidates_peak<=3,"four-MSHR prototype fabricated GPU-sized reservoir");
 check(n.n.walker_holds>0,"CL never retained a candidate in 4/4/4");
}});
tests.push_back({"partial_coalescing_resumes_from_own_child_pointer",[]{
 Result b{},n{};
 for(bool enable:{false,true}){Model m(config(),nullptr,{},enable?on():NeighborhoodConfig{});
  m.map({0,0x1000,0x800000,12});m.map({0,0x201000,0xb00000,12});
  check(m.submit({1,0,0x1000})&&m.submit({2,0,0x201000}),"submit");auto r=done(m);
  for(auto v:r.responses)check(!v.fault&&v.pa==(v.tag==1?0x800000:0xb00000),"wrong partial child pointer");
  if(enable)n=r;else b=r;
 }report("partial-baseline",b);report("partial-neighborhood",n);
 check(n.n.resumed_walks==1&&n.walks==2&&n.refs<b.refs,"PL/PA were reset at walker allocation");
}});
tests.push_back({"ASID_isolation",[]{
 Model m(config(),nullptr,{},on());m.map({0,0x1000,0x800000,12});m.map({1,0x2000,0x990000,12});
 check(m.submit({1,0,0x1000})&&m.submit({2,1,0x2000}),"submit");auto r=done(m);
 check(r.n.updates==0,"cross-ASID scan update");for(auto v:r.responses)check(!v.fault&&v.pa==(v.tag==1?0x800000:0x990000),"ASID data leak");
}});
if constexpr(page_table_levels==5) tests.push_back({"five_level_high_VA_partial_coalescing",[]{
  Result b{},n{};
  for(bool enable:{false,true}){Model m(config(),nullptr,{},enable?on():NeighborhoodConfig{});
   const u64 a=(u64{1}<<48)+4096,z=(u64{2}<<48)+4096;
   m.map({0,a,0x800000,12});m.map({0,z,0x900000,12});
   check(m.submit({1,0,a})&&m.submit({2,0,z}),"high-VA submit");auto r=done(m);
   for(auto v:r.responses)check(!v.fault&&v.pa==(v.tag==1?0x800000:0x900000),"57-bit neighborhood index");
   if(enable)n=r;else b=r;
  }check(n.n.by_level[4]>0&&n.n.resumed_walks==1&&n.refs<b.refs,"PML5 partial-progress resume");
}});
tests.push_back({"each_sibling_permission_and_absent_PTE",[]{
 Model m(config(),nullptr,{},on());for(u64 i:{0,1,3,4})m.map({0,i*4096,(100+i)*4096,12,true,i!=1});
 for(u64 i=0;i<5;++i){Request q{i,0,i*4096};q.pim=i%2;check(m.submit(q),"submit");}
 Request w{10,0,4096,Kind::Demand,true};check(m.submit(w),"write submit");auto r=done(m);
 check(r.responses.size()==6&&r.n.faults==1,"absent PTE scan/fanout");
 for(auto v:r.responses){check(v.fault==(v.tag==2||v.tag==10),"follower inherited provider permissions/presence");if(!v.fault)check(v.pa==(100+v.tag)*4096,"sibling PA");}
}});
tests.push_back({"faulting_provider_does_not_poison_present_siblings",[]{
 Model m(config(),nullptr,{},on());for(u64 i=1;i<5;++i)m.map({0,i*4096,(200+i)*4096,12});
 for(u64 i=0;i<5;++i) { check(m.submit({i,0,i*4096}),"submit"); }
 auto r=done(m);
 check(r.responses.size()==5&&r.n.leaf_completions==4,"faulting leader prevented sibling reuse");for(auto v:r.responses)check(v.fault==(v.tag==0),"fault propagated to unrelated sibling PTE");
}});
tests.push_back({"mixed_huge_leaf_and_nonleaf_in_one_line",[]{
 Model m(config(),nullptr,{},on());m.map({0,0x200000,0x800000,21});m.map({0,0x401000,0x1230000,12});m.map({0,0x600000,0x2000000,21});
 check(m.submit({1,0,0x200040})&&m.submit({2,0,0x401040})&&m.submit({3,0,0x600040}),"submit");auto r=done(m);
 check(r.n.resumed_walks==1&&r.n.leaf_completions>0,"mixed-level progress");
 for(auto v:r.responses)check(!v.fault&&v.pa==(v.tag==1?0x800040:v.tag==2?0x1230040:0x2000040)&&v.page_shift==(v.tag==2?12:21),"nonleaf interpreted as huge mapping");
}});
tests.push_back({"finite_scan_bandwidth_is_charged",[]{
 auto narrow=siblings(true,16,1,1,2),wide=siblings(true,16,1,8,2);report("scan-one",narrow);report("scan-eight",wide);
 check(narrow.cycles>wide.cycles&&narrow.n.scanned>0,"infinite/zero-cycle buffer scan");
}});
tests.push_back({"no_progress_before_memory_response_and_scan_latency",[]{
 Manual port;Model m(config(),&port,{},on());for(u64 i=0;i<4;++i)m.map({0,i*4096,(300+i)*4096,12});
 for(u64 i=0;i<4;++i) { check(m.submit({i,0,i*4096}),"submit"); }
 tick_until(m,[&]{return !port.inflight.empty();});
 for(unsigned i=0;i<30;++i) { m.tick(); }
 check(m.take_completed().empty()&&m.neighborhood_stats().updates==0,"PA discovered before response");
 port.respond_one();m.tick();check(m.neighborhood_stats().updates==0,"scan latency not paid");m.tick();check(m.neighborhood_stats().updates==1,"scan_width=1 not enforced");
 for(unsigned t=0;!m.idle()&&t<10000;++t){port.respond_one(t%2);m.tick();}check(m.idle()&&m.take_completed().size()==4,"external response drain");
 check(port.inflight.empty()&&m.occupancy()==std::array<u64,5>{0,0,0,0,0},"external resource leak");
}});
tests.push_back({"rejection_reordered_returns_and_random_address_oracle",[]{
 for(unsigned seed=0;seed<12;++seed){std::mt19937 rng(seed);Manual port;auto c=config(8,2);c.ptw_queue_entries=4;c.memory_slots=2;Model m(c,&port,{},on());
  struct Expected {u64 va,pa,asid;bool fault;};std::vector<Expected> expected;
  for(u64 i=0;i<24;++i){u64 asid=i%2,va=(i/2)*4096,pa=(1000+seed*128+i*7)*4096;bool writable=i%5!=0;
   m.map({asid,va,pa,12,true,writable});expected.push_back({va,pa,asid,!writable&&i%3==0});}
  std::vector<unsigned> order;for(unsigned i=0;i<24;++i)order.push_back(i);std::shuffle(order.begin(),order.end(),rng);
  for(auto i:order){const auto&e=expected[i];Request q{i,e.asid,e.va+44,Kind::Demand,i%3==0};q.pim=i%2;check(m.submit(q),"random submit");}
  for(unsigned t=0;!m.idle()&&t<100000;++t){port.now=t;port.accepting=t%7!=0;if(t%3==0)port.respond_one(rng()%2);m.tick();}
  check(m.idle(),"random deadlock");auto r=m.take_completed();check(r.size()==24,"random fanout conservation");
  for(auto v:r){const auto&e=expected.at(v.tag);check(v.fault==e.fault&&(v.fault||v.pa==e.pa+44),"independent PA/permission oracle");}
  check(port.inflight.empty()&&m.occupancy()==std::array<u64,5>{0,0,0,0,0},"random resource leak");
 }
}});
tests.push_back({"reject_Oracle_and_prefetch_combinations",[]{
 auto c=config();c.pim_perfect_l1=true;bool rejected=false;try{Model m(c,nullptr,{},on());}catch(const std::invalid_argument&){rejected=true;}check(rejected,"mixed Oracle allowed");
 c.pim_perfect_l1=false;PrefetchConfig p;p.policy="next_page";rejected=false;try{Model m(c,nullptr,p,on());}catch(const std::invalid_argument&){rejected=true;}check(rejected,"mixed prefetch allowed");
}});
unsigned failed=0;for(auto&[name,body]:tests){try{body();std::cout<<"PASS\t"<<name<<'\n';}catch(const std::exception&e){++failed;std::cout<<"FAIL\t"<<name<<'\t'<<e.what()<<'\n';}}
std::cout<<"SUMMARY\t"<<tests.size()<<'\t'<<failed<<'\n';return failed?1:0;
}
