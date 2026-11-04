#pragma once
#include <algorithm>
#include <array>
#include <cstdlib>
#include <fstream>
#include <map>
#include <numeric>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

// Output-only request timing. No speculative lookup, fill, or scheduling change.
namespace pim::qd {
using U=unsigned long long;
inline void check(bool ok){if(!ok)throw std::runtime_error("queue observer invariant");}
struct Track {
 U id=0,vpn=0,submitted=0,last=0,finished=0;
 std::array<U,14> stages{};
 std::array<U,2> full{},capacity{};
 bool merged=false;
};
struct Bucket {
 U count=0,merged=0,ties=0;
 std::array<U,16> sums{};
 std::array<U,2> capacity{};
 std::array<std::map<U,U>,16> hist;
 void add(const Track& t,const std::array<U,16>& d,U n){
  ++count;merged+=t.merged;ties+=n;
  for(unsigned i=0;i<16;++i){sums[i]+=d[i];++hist[i][d[i]];}
  for(unsigned i=0;i<2;++i)capacity[i]+=t.capacity[i];
 }
 U quantile(unsigned i,U num)const{
  U target=(count*num+99)/100,n=0;
  for(auto [value,freq]:hist[i]){n+=freq;if(n>=target)return value;}return 0;
 }
 void write(std::ostream& o)const{
  o<<"{\"count\":"<<count<<",\"merged\":"<<merged<<",\"tie_count_sum\":"<<ties<<",\"capacity\":["<<capacity[0]<<','<<capacity[1]<<"],\"sum\":[";
  for(unsigned i=0;i<16;++i){if(i)o<<',';o<<sums[i];}
  for(auto [name,q]:{std::pair<const char*,U>{"p50",50},{"p95",95},{"p99",99}}){
   o<<"],\""<<name<<"\":[";for(unsigned i=0;i<16;++i){if(i)o<<',';o<<quantile(i,q);}
  }o<<"]}";
 }
};
struct State {
 U warm=std::stoull(std::getenv("PREF_ROI")),retired=0,requests=0,checked=0,tied_instructions=0;
 U physical=1469598103934665603ULL;
 std::unordered_map<U,Track> active;
 std::unordered_map<U,std::unordered_map<U,Track>> completed;
 std::array<Bucket,5> selected,tied;
 std::array<std::array<U,3>,6> pte{};
 std::ofstream samples{"critical-samples.tsv"};
 bool measured(U id)const{return id>warm;}
 template<class R>void accept(const R& r,U now,U l1,U st){
  if(!r.pim)return;
  Track t;t.id=r.instruction;t.vpn=r.va>>12;t.submitted=t.last=now;t.full={l1,st};
  check(active.emplace(r.tag,t).second);
 }
 template<class O>void transition(const O& op,unsigned old,U now,U l1,U st){
  if(old>=14)return;
  for(const auto& w:op.waiters){
   if(!w.request.pim)continue;
   auto& t=active.at(w.request.tag);check(now>=t.last);
   t.stages[old]+=now-t.last;
   if(old==2)t.capacity[0]+=l1-t.full[0];
   if(old==7)t.capacity[1]+=st-t.full[1];
   t.last=now;t.full={l1,st};
  }
 }
 template<class O>void finish(const O& op,U now){
  for(const auto& w:op.waiters){
   if(!w.request.pim)continue;
   auto it=active.find(w.request.tag);check(it!=active.end());auto t=it->second;
   t.finished=now;t.merged=w.merged;
   check(t.submitted==w.submitted && t.last==now);
   check(std::accumulate(t.stages.begin(),t.stages.end(),U{0})==now-t.submitted);
   check(t.capacity[0]<=t.stages[2] && t.capacity[1]<=t.stages[7]);
   check(completed[t.id].emplace(t.vpn,t).second);active.erase(it);
   if(measured(t.id))++requests;
  }
 }
 template<class Read,class Ops>void memory(const Read& read,const Ops& ops,unsigned level,U now){
  const auto& r=ops.at(read.consumers.front().first).waiters.front().request;
  if(!measured(r.instruction)||!r.pim)return;
  check(level<6);++pte[level][0];pte[level][1]+=now-read.issued;pte[level][2]+=read.consumers.size();
 }
 template<class R>void retire(const R& r){
  auto it=completed.find(r.id);check(it!=completed.end() && it->second.size()==r.addresses.size());
  unsigned best=0;U ties=0;
  for(unsigned i=0;i<r.addresses.size();++i){
   const auto& a=r.addresses[i];const auto& b=r.addresses[best];
   if(a.completed>b.completed || (a.completed==b.completed && a.submission_order>b.submission_order))best=i;
  }
  for(const auto& a:r.addresses)ties+=a.completed==r.translations_done;
  check(ties>0 && r.addresses[best].completed==r.translations_done);
  for(unsigned i=0;i<r.addresses.size();++i){
   const auto& a=r.addresses[i];const auto& t=it->second.at(a.va>>12);
   check(a.returned && !a.fault && a.page_shift==12 && a.submitted==t.submitted);
   check(a.completed>=t.finished && a.submitted>=r.address_ready);
   if(!measured(r.id))continue;
   ++checked;physical=(physical^a.pa)*1099511628211ULL;
   std::array<U,16> d{};d[0]=a.submitted-r.address_ready;d[15]=a.completed-t.finished;
   std::copy(t.stages.begin(),t.stages.end(),d.begin()+1);
   check(std::accumulate(d.begin(),d.end(),U{0})==a.completed-r.address_ready);
   unsigned path=a.path=="l1"?1:a.path=="stlb"?2:a.path=="walk"?3:4;
   if(a.completed==r.translations_done){tied[0].add(t,d,ties);tied[path].add(t,d,ties);}
   if(i==best){
    selected[0].add(t,d,ties);selected[path].add(t,d,ties);
    if(retired<256){
     samples<<r.id<<'\t'<<r.pc<<'\t'<<t.vpn<<'\t'<<a.path<<'\t'<<t.merged<<'\t'<<ties;
     for(U v:d){samples<<'\t'<<v;}
     samples<<'\n';
    }
   }
  }
  if(measured(r.id)){++retired;tied_instructions+=ties>1;}
  completed.erase(it);
 }
 void save(){
  check(active.empty() && completed.empty() && requests==checked && retired==selected[0].count);
  std::ofstream o("observer.json");o<<"{\"retired_pim\":"<<retired<<",\"requests\":"<<requests<<",\"checked\":"<<checked<<",\"physical_order\":"<<physical<<",\"tied_instructions\":"<<tied_instructions;
  for(auto name:{"selected","tied_all"}){
   o<<",\""<<name<<"\":[";const auto& a=std::string(name)=="selected"?selected:tied;
   for(unsigned i=0;i<5;++i){if(i)o<<',';a[i].write(o);}o<<']';
  }
  o<<",\"pte_by_service\":[";for(unsigned i=0;i<6;++i){if(i)o<<',';o<<'['<<pte[i][0]<<','<<pte[i][1]<<','<<pte[i][2]<<']';}o<<"]}\n";
  samples.flush();check(bool(o)&&bool(samples));
 }
};
inline State& state(){static State s;return s;}
}
