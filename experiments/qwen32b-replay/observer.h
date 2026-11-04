#pragma once
#include "mmu.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <cstdlib>
#include <fstream>
#include <map>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include <stdexcept>

// Output-only taps. No lookup, insertion, arbitration or timing decision here.
namespace pim::replay32 {
using U=uint64_t; using J=nlohmann::json;
inline void check(bool p,int line=__builtin_LINE()){if(!p)throw std::runtime_error("32B observer invariant line "+std::to_string(line));}
inline bool enabled(){static bool b=std::getenv("REPLAY_OBSERVE")!=nullptr;return b;}
struct Hist {
 std::map<U,U> bins; U count=0,sum=0;
 void add(U v){++bins[v];++count;sum+=v;}
 J json()const{J a=J::array();for(auto [x,n]:bins)a.push_back({x,n});return J{{"count",count},{"sum",sum},{"exact_bins",a}};}
};
struct Band {U begin,end,base,ldm,m,k,id;};
struct Info {U band,round,group,pc;};
struct Page {U demand=0,active=0;std::array<U,2> evicted{};std::array<bool,2> pending{};};
struct Response {U tag,op,owner,submitted,miss,joined,started,done,role;bool walker,merged;};
using Key=std::array<U,3>; // invocation, reduction round, role
using Counts=std::array<U,22>;
struct State {
 U warm=std::stoull(std::getenv("PREF_ROI")),retired=0,physical=1469598103934665603ULL,order=0;
 bool measuring=false;
 std::vector<Band> bands;
 std::unordered_map<U,Info> instructions;
 std::unordered_map<U,Page> pages;
 std::unordered_set<U> walked;
 std::map<std::pair<U,U>,Response> replies;
 std::map<Key,Counts> counts;
 std::map<std::string,Hist> hist;
 std::map<std::array<U,4>,std::pair<U,U>> previous;
 std::map<std::array<U,5>,std::map<int64_t,U>> strides;
 std::array<std::array<U,3>,2> eviction{}; // emitted, revisited, censored
 std::map<std::string,U> critical;
 std::ofstream walks;
 U walk_rows=0;
 State(){
  std::ifstream f(std::getenv("REPLAY_BANDS"));Band b;
  while(f>>b.begin>>b.end>>b.base>>b.ldm>>b.m>>b.k>>b.id)bands.push_back(b);
  check(!bands.empty());walks.open("walk-events.bin",std::ios::binary);
  check(bool(walks));measuring=warm==0;
 }
 bool measured(U id)const{return id>warm;}
 U band(U id)const{for(const auto& b:bands)if(id>=b.begin&&id<b.end)return b.id;return 0;}
 Key key(const mmu::Request& r){
  if(!r.pim)return {band(r.instruction),~U{0},0};
  auto i=instructions.find(r.instruction);check(i!=instructions.end());return {i->second.band,i->second.round,r.operand_role};
 }
 template<class R> void admit(const R& r){
  const Band* p=nullptr;for(const auto& b:bands)if(r.id>=b.begin&&r.id<b.end){p=&b;break;}
  check(p);auto& b=*p;check(r.matrix>=b.base&&r.stride==b.ldm*2);
  U d=(r.matrix-b.base)/2,col=d/b.ldm,row=d%b.ldm;
  check(col<b.k&&row<b.m&&row%32==0&&col%32==0);
  check(instructions.emplace(r.id,Info{b.id,row/32,col/128,r.pc}).second);
 }
 void sequence(unsigned stream,const mmu::Request& r){
  if(!r.pim)return;
  std::array<U,4> k{stream,r.pc,r.operand_role,12};auto it=previous.find(k);
  if(it!=previous.end()&&measured(r.instruction)){
   bool same=it->second.second==r.instruction;
   ++strides[{stream,r.pc,r.operand_role,12,U(same)}][int64_t(r.va>>12)-int64_t(it->second.first)];
  }
  previous[k]={r.va>>12,r.instruction};
 }
 void demand(const mmu::Request& r,U now){
  check(r.asid==1&&r.kind==mmu::Kind::Demand);sequence(0,r);auto& p=pages[r.va>>12];
  if(measured(r.instruction)){
   auto& c=counts[key(r)];++c[0];c[1]+=p.demand==0;c[2]+=p.active!=0;
   c[3]+=p.pending[0];c[4]+=p.pending[1];
  }
  for(unsigned l=0;l<2;++l)if(p.pending[l]){
   ++eviction[l][1];hist["eviction_revisit_level"+std::to_string(l)].add(now-p.evicted[l]);p.pending[l]=false;
  }
  ++p.demand;++p.active;
 }
 void insert(unsigned level,mmu::Cache& cache,const mmu::Entry& entry,U now){
  auto old=cache.insert(entry);
  if(old&&(old->va!=entry.va||old->asid!=entry.asid||old->shift!=entry.shift)){
   check(old->asid==1&&old->shift==12);auto& p=pages[old->va>>12];
   // Each displacement has one next-demand observation, or is censored.
   if(p.pending[level]){++eviction[level][2];p.pending[level]=false;}
   if(measuring){++eviction[level][0];p.pending[level]=true;p.evicted[level]=now;}
  }
 }
 template<class O>void miss(const O& op){for(const auto& w:op.waiters)sequence(1,w.request);}
 template<class O>void start(const O& op){sequence(2,op.waiters.front().request);}
 void probe(const mmu::Request& r,bool hit){if(measured(r.instruction)){auto& c=counts[key(r)];++c[6];c[7]+=hit;}}
 template<class O>void finish(const O& op,U now){
  const auto& owner=op.waiters.front().request;
  bool first=false;
  if(op.walker_reserved){
   first=walked.insert(op.va>>12).second;
   if(measured(owner.instruction)){
    auto& c=counts[key(owner)];++c[8];++c[first?9:10];
    c[13]+=op.walk_started-op.waiters.front().submitted;c[14]+=now-op.walk_started;
    hist["accepted_to_walker"].add(op.walk_started-op.waiters.front().submitted);
    hist["walker_to_mmu_finish"].add(now-op.walk_started);
    hist["ptw_admission"].add(op.ptw_enqueued-op.ptw_wait_started);
    hist["ptw_queue"].add(op.walk_started-op.ptw_enqueued);
    std::array<U,16> row{op.id,owner.tag,owner.instruction,owner.pc,owner.asid,op.va>>12,12,owner.operand_role,
      op.waiters.front().submitted,op.l1_acquired,op.stlb_acquired,op.ptw_wait_started,op.ptw_enqueued,op.walk_started,now,U(first)};
    walks.write(reinterpret_cast<const char*>(row.data()),sizeof(row));++walk_rows;
    check(bool(walks)&&walk_rows*sizeof(row)<128ULL*1024*1024);
   }
  }
  for(const auto& w:op.waiters){
   const auto& r=w.request;auto& p=pages.at(r.va>>12);check(p.active);--p.active;
   if(measured(r.instruction)){
    auto& c=counts[key(r)];c[5]+=w.l1_missed!=~U{0};c[11]+=w.merged;c[12]+=now-w.submitted;
    hist["request_service_role"+std::to_string(r.operand_role)].add(now-w.submitted);
   }
   if(r.pim)check(replies.emplace(std::make_pair(r.instruction,r.va>>12),Response{r.tag,op.id,owner.tag,w.submitted,w.l1_missed,w.downstream_joined,op.walk_started,now,r.operand_role,op.walker_reserved,w.merged}).second);
  }
 }
 template<class R,class Ops>void pte(const R& r,const Ops& ops,unsigned service){
  check(!r.consumers.empty());const auto& owner=ops.at(r.consumers.front().first).waiters.front().request;
  if(measured(owner.instruction)){auto& c=counts[key(owner)];++c[15];c[16]+=service==4;c[17]+=r.consumers.size();}
 }
 template<class A>void occupancy(const A& a){if(measuring)for(unsigned i=0;i<a.size();++i)hist["occupancy_postdispatch_"+std::to_string(i)].add(a[i]);}
 template<class R>void retire(const R& r){
  auto i=instructions.at(r.id);U last=0,second=0,tied=0;
  for(const auto& a:r.addresses){check(a.returned&&!a.fault&&a.page_shift==12);if(a.completed>=last){second=last;last=a.completed;}else second=std::max(second,a.completed);}
  if(measured(r.id)){
   ++retired;auto& c=counts[{i.band,i.round,3}];++c[18];c[19]+=r.translations_done-r.translation_issue_start;c[20]+=r.translation_only_wait;c[21]+=r.joint_wait;
   U span=r.translations_done-r.address_ready,gap=last-second;
   ++critical["instructions"];critical["zero_tail"]+=gap==0;critical["zero_span"]+=span==0;
   critical["tail_at_least_quarter"]+=span&&gap*4>=span;critical["tail_at_least_half"]+=span&&gap*2>=span;
   hist["translation_span_from_address_ready"].add(span);hist["unique_tail_gap"].add(gap);
   hist["translation_injection"].add(r.translation_issue_done-r.translation_issue_start);
   hist["before_first_submit"].add(r.translation_issue_start-r.address_ready);
   hist["after_translations_to_issue"].add(r.issued-r.translations_done);
   hist["after_issue_to_complete"].add(r.completed-r.issued);
   hist["translation_only_entry_cycles"].add(r.translation_only_wait);hist["translation_and_raw_entry_cycles"].add(r.joint_wait);
   for(const auto& a:r.addresses){
    physical=(physical^a.pa)*1099511628211ULL;
    // Pipeline::begin_cycle consumes the MMU tick(C) completion at core C+1.
    auto& q=replies.at({r.id,a.va>>12});check(q.done+1==a.completed&&q.submitted==a.submitted);
    if(a.completed==last){
     ++tied;std::string prefix="last_tied_"+a.path+"_role"+std::to_string(q.role);
     ++critical[prefix];hist[prefix+"_before_accept"].add(q.submitted-r.address_ready);
     hist[prefix+"_mmu_to_core_handoff"].add(a.completed-q.done);
     hist[prefix+"_accepted_to_finish"].add(q.done-q.submitted);
     critical[prefix+"_merged"]+=q.merged;
     if(q.walker){
      // A merged waiter may join after the owner starts: these are split explicitly.
      hist[prefix+"_accepted_before_walk"].add(q.started>q.submitted?q.started-q.submitted:0);
      hist[prefix+"_remaining_walk"].add(q.done-std::max(q.started,q.submitted));
     }
    }
   }
   hist["number_of_last_tied_pages"].add(tied);
  }
  for(const auto& a:r.addresses)check(replies.erase({r.id,a.va>>12})==1);
  check(instructions.erase(r.id)==1);
 }
 void save(){
  check(instructions.empty()&&replies.empty());for(auto& [vpn,p]:pages){check(!p.active);for(unsigned l=0;l<2;++l)if(p.pending[l])++eviction[l][2];}
  J out{{"schema","qwen32b-passive-observer-v1"},{"retired_pim",retired},{"physical_order_fnv64",physical},{"walk_rows",walk_rows},{"critical",critical}};
  out["rows"]=J::array();for(const auto& [k,c]:counts)out["rows"].push_back(J{{"key",k},{"counts",c}});
  out["histograms"]=J::object();for(const auto& [name,h]:hist)out["histograms"][name]=h.json();
  out["strides"]=J::array();for(const auto& [k,values]:strides){J a=J::array();for(const auto& [v,n]:values)a.push_back({v,n});out["strides"].push_back(J{{"key",k},{"exact_bins",a}});}
  for(unsigned l=0;l<2;++l){check(eviction[l][0]==eviction[l][1]+eviction[l][2]);out["eviction"].push_back(eviction[l]);}
  walks.flush();check(bool(walks));std::ofstream f("observer.json");f<<out.dump()<<'\n';check(bool(f));
 }
};
inline State& state(){static State s;return s;}
}
