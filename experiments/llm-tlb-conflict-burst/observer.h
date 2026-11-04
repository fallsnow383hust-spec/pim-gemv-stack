#pragma once
#if __has_include("mmu.h")
#include "mmu.h"
#else
#include "../mmu/mmu.h"
#endif
#include <algorithm>
#include <array>
#include <cstdlib>
#include <fstream>
#include <map>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include <string>
#include <stdexcept>

namespace pim::cb {
using U=uint64_t;
inline void check(bool p){if(!p)throw std::runtime_error("conflict/burst observation invariant");}
inline bool xor_enabled(){static bool b=std::string(std::getenv("CB_MODE"))=="xor8";return b;}
inline U index(U vpn,U sets,bool selected){return (selected ? vpn^(vpn>>8):vpn)%sets;}
// A row is [invocation, reduction round, role]. Round -1 is CPU; role 3 is
// instruction timing. Rounds aggregate output groups, not whole matrices.
using Key=std::array<int,3>;
using Counts=std::array<U,22>;
enum C { Requests, FirstDemand, PendingDemand, AfterL1Evict, AfterSTEvict,
 L1Miss, STProbes, STHits, Walks, FirstWalk, Rewalk, Merged,
 RequestTime, BeforeWalk, WalkTime, PteTransactions, PteDram, PteReferences,
 Instructions, TranslationSpan, TranslationOnly, JointWait };
struct Band { U begin,end,base,ldm,m,k,id; };
struct Info { int band=-1,round=-1,group=-1; U pc=0; };
struct Page { U demands=0,active=0; bool evicted[2]{}; };
struct State {
 U warm=std::stoull(std::getenv("PREF_ROI")),retired=0,physical=1469598103934665603ULL;
 std::vector<Band> bands;
 std::unordered_map<U,Info> instructions;
 std::unordered_map<U,Page> pages;
 std::unordered_set<U> walked;
 std::map<Key,Counts> counts;
 std::map<std::array<int,2>,std::array<U,3>> groups;
 std::ofstream events;
 State(){
   std::ifstream f(std::getenv("CB_BANDS")); Band b;
   while(f>>b.begin>>b.end>>b.base>>b.ldm>>b.m>>b.k>>b.id)bands.push_back(b);
   check(!bands.empty());
   if(std::string(std::getenv("CB_MODE"))=="base")events.open("walk-events.tsv");
 }
 bool measured(U id)const{return id>warm;}
 int band(U id)const {
   for(unsigned i=0;i<bands.size();++i)if(id>=bands[i].begin && id<bands[i].end)return i;
   return -1;
 }
 Key key(const mmu::Request& r){
   if(!r.pim)return {band(r.instruction),-1,0};
   auto i=instructions.find(r.instruction);check(i!=instructions.end());
   return {i->second.band,i->second.round,int(r.operand_role)};
 }
 template<class R> void admit(const R& r){
   int n=band(r.id);check(n>=0);const auto& b=bands[n];
   check(r.matrix>=b.base && (r.matrix-b.base)%2==0 && r.stride==2*b.ldm);
   U d=(r.matrix-b.base)/2,col=d/b.ldm,row=d%b.ldm;
   check(col<b.k && row<b.m && row%32==0 && col%32==0);
   check(instructions.emplace(r.id,Info{n,int(row/32),int(col/128),r.pc}).second);
 }
 void demand(const mmu::Request& r){
   check(r.asid==1 && r.kind==mmu::Kind::Demand);
   auto& p=pages[r.va>>12];
   if(measured(r.instruction)){
     auto& c=counts[key(r)];++c[Requests];c[FirstDemand]+=p.demands==0;
     c[PendingDemand]+=p.active!=0;c[AfterL1Evict]+=p.evicted[0];c[AfterSTEvict]+=p.evicted[1];
   }
   ++p.demands;++p.active;
 }
 void insert(unsigned level,mmu::Cache& cache,const mmu::Entry& e){
   auto old=cache.insert(e);
   if(old && (old->va!=e.va || old->asid!=e.asid || old->shift!=e.shift)){
     check(old->asid==1 && old->shift==12);pages[old->va>>12].evicted[level]=true;
   }
   check(e.asid==1 && e.shift==12);pages[e.va>>12].evicted[level]=false;
 }
 void probe(const mmu::Request& r,bool hit){
   if(!measured(r.instruction))return;
   auto& c=counts[key(r)];++c[STProbes];c[STHits]+=hit;
 }
 template<class O> void finish(const O& op,U now){
   const auto& owner=op.waiters.front().request;
   if(op.walker_reserved){
     bool first=walked.insert(op.va>>12).second;
     if(measured(owner.instruction)){
       auto& c=counts[key(owner)];++c[Walks];++c[first?FirstWalk:Rewalk];
       c[BeforeWalk]+=op.walk_started-op.waiters.front().submitted;c[WalkTime]+=now-op.walk_started;
       if(owner.pim){
         const auto& i=instructions.at(owner.instruction);
         auto& g=groups[{i.band,i.group}];++g[0];g[1]+=first;g[2]+=now-op.walk_started;
         if(events.is_open())events<<owner.instruction<<'\t'<<owner.pc<<'\t'<<owner.operand_role<<'\t'
           <<(op.va>>12)<<'\t'<<op.waiters.front().submitted<<'\t'<<op.walk_started<<'\t'<<now<<'\t'
           <<i.band<<'\t'<<i.group<<'\t'<<i.round<<'\t'<<first<<'\n';
       }
     }
   }
   for(const auto& w:op.waiters){
     const auto& r=w.request;auto& p=pages.at(r.va>>12);check(p.active);--p.active;
     if(measured(r.instruction)){
       auto& c=counts[key(r)];c[L1Miss]+=w.l1_missed!=~U{0};c[Merged]+=w.merged;c[RequestTime]+=now-w.submitted;
     }
   }
 }
 template<class Read,class Ops>void pte(const Read& r,const Ops& ops,unsigned service){
   check(!r.consumers.empty());const auto& req=ops.at(r.consumers.front().first).waiters.front().request;
   if(!measured(req.instruction))return;
   auto& c=counts[key(req)];++c[PteTransactions];c[PteDram]+=service==4;c[PteReferences]+=r.consumers.size();
 }
 template<class R>void retire(const R& r){
   if(measured(r.id)){
     ++retired;auto i=instructions.at(r.id);auto& c=counts[{i.band,i.round,3}];++c[Instructions];
     c[TranslationSpan]+=r.translations_done-r.translation_issue_start;
     c[TranslationOnly]+=r.translation_only_wait;c[JointWait]+=r.joint_wait;
     for(const auto& a:r.addresses){check(a.returned && !a.fault && a.page_shift==12);physical=(physical^a.pa)*1099511628211ULL;}
   }
   check(instructions.erase(r.id)==1);
 }
 void save(){
   check(instructions.empty());for(const auto& p:pages)check(p.second.active==0);
   std::ofstream o("observer.json");
   o<<"{\"retired_pim\":"<<retired<<",\"physical_order\":"<<physical<<",\"rows\":[";
   bool first=true;
   for(const auto& [k,c]:counts){if(!first)o<<',';first=false;o<<'['<<k[0]<<','<<k[1]<<','<<k[2];for(U n:c)o<<','<<n;o<<']';}
   o<<"],\"groups\":[";first=true;
   for(const auto& [k,c]:groups){if(!first)o<<',';first=false;o<<'['<<k[0]<<','<<k[1];for(U n:c)o<<','<<n;o<<']';}
   o<<"]}\n";check(bool(o));if(events.is_open())events.flush();
 }
};
inline State& state(){static State s;return s;}
}
