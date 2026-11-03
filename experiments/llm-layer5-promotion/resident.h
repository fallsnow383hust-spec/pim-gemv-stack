#pragma once
#include "mmu.h"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace pim::mmu::promotion {
using U=unsigned long long;
struct State {
  U warm=std::stoull(std::getenv("PREF_ROI"));
  std::unordered_map<U,std::vector<std::pair<U,U>>> protected_by_inst;
  std::unordered_set<U> victims;
  std::map<U,std::pair<U,U>> order;
  std::unordered_map<U,unsigned> reason;
  U residual[2][2]{},fast=0,forced_l1=0,forced_st=0,owner_merge_avoided=0;
  std::ofstream walkers{"ideal.walk",std::ios::binary};
  State() {
    std::ifstream f("baseline.walk",std::ios::binary); if(!f || !walkers) std::abort();
    U k[3];while(f.read((char*)k,sizeof(k))) protected_by_inst[k[0]].emplace_back(k[1],k[2]);
    if(!f.eof() || protected_by_inst.empty()) std::abort();
  }
  bool roi(const Request& r)const{return r.kind==Kind::Demand && r.pim && r.instruction>warm;}
  unsigned code(const Request& r)const {
    if(!roi(r)) return 255;
    auto it=protected_by_inst.find(r.instruction);
    if(it!=protected_by_inst.end()) for(const auto& k:it->second)
        if(k.first==(r.va>>12) && k.second==r.operand_role)return 3;
    return 1; // Any other PIM demand can use a genuine finite-STLB resident.
  }
  void submit(const Request& r){
    if(!roi(r))return;
    if(r.asid!=1 || (r.operand_role!=1 && r.operand_role!=2))std::abort();
    auto& [n,h]=order[r.instruction]; ++n;h=h*0x9e3779b185ebca87ULL+((r.va>>12)*4+r.operand_role);
  }
  void insert(Cache& c,const Entry& e){
    auto v=c.insert(e);
    if(v && (v->asid!=e.asid || v->va!=e.va || v->shift!=e.shift) && v->asid==1){
      if(v->shift!=12)std::abort();
      victims.insert(v->va>>12);
    }
  }
  void finish(const Request& r,bool merged,unsigned path){
    if(!roi(r))return;
    if(path==1)++residual[merged?1:0][reason.at(r.tag)];
    reason.erase(r.tag);
    if(path==3 && !merged){U k[]={r.instruction,r.va>>12,r.operand_role};walkers.write((char*)k,sizeof(k));}
  }
  ~State(){
    if(!reason.empty())std::abort();
    std::ofstream s("ideal.order",std::ios::binary);
    for(const auto& [id,p]:order){U a[]={id,p.first,p.second};s.write((char*)a,sizeof(a));}
    s.flush();walkers.flush();if(!s||!walkers)std::abort();
    std::fprintf(stderr,"PROMOTION %llu %llu %llu %llu\n",fast,forced_l1,forced_st,owner_merge_avoided);
    std::fprintf(stderr,"RESIDUAL %llu %llu %llu %llu\n",residual[0][0],residual[0][1],residual[1][0],residual[1][1]);
  }
};inline State& obs(){static State s;return s;}
}
