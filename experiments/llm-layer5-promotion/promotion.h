#pragma once
#include "mmu.h"
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace pim::mmu::promotion {
using U = unsigned long long;
struct Row { std::vector<unsigned char> route; U next=0, signature=0; };
struct State {
  const bool ideal=std::string(std::getenv("PROMOTION_CASE"))=="ideal";
  const U warm=std::stoull(std::getenv("PREF_ROI"));
  std::map<U,Row> rows;
  std::unordered_map<U,unsigned> pending;
  std::unordered_set<U> victims;
  std::ofstream walkers;
  U fast=0, forced_l1=0, forced_st=0, owner_merge_avoided=0;
  bool roi(const Request& r) const {return r.pim && r.kind==Kind::Demand && r.instruction>warm;}
  State():walkers(ideal?"ideal.walk":"baseline.walk",std::ios::binary) {
    if(!walkers) std::abort();
    if (!ideal) return;
    std::ifstream f("routes.bin",std::ios::binary); if(!f) std::abort();
    U id,n;
    while(f.read((char*)&id,8)) {
      if(!f.read((char*)&n,8) || n==0 || n>256) std::abort();
      auto& v=rows[id].route; v.resize(n); if(!f.read((char*)v.data(),n)) std::abort();
    }
    if(!f.eof() || rows.empty()) std::abort();
  }
  void submit(const Request& r) {
    if(!roi(r)) return;
    if(r.asid!=1 || (r.operand_role!=1 && r.operand_role!=2)) std::abort();
    auto& row=ideal?rows.at(r.instruction):rows[r.instruction];
    auto i=row.next++;
    if(ideal) {if(i>=row.route.size()) std::abort();}
    else row.route.push_back(255);
    if(!pending.emplace(r.tag,i).second) std::abort();
    row.signature=row.signature*0x9e3779b185ebca87ULL+((r.va>>12)*4+r.operand_role);
  }
  unsigned code(const Request& r) const {
    if(!ideal || !roi(r)) return 255;
    return rows.at(r.instruction).route.at(pending.at(r.tag));
  }
  void insert(Cache& cache,const Entry& entry) {
    auto old=cache.insert(entry);
    if(old && (old->asid!=entry.asid || old->va!=entry.va || old->shift!=entry.shift) && old->asid==1) {
      if(old->shift!=12) std::abort();
      victims.insert(old->va>>12);
    }
  }
  void finish(const Request& r,bool merged,unsigned path) {
    if(!roi(r)) return;
    if(path!=0 && path!=1 && path!=3) std::abort();
    auto i=pending.at(r.tag); pending.erase(r.tag);
    if(!ideal) rows.at(r.instruction).route.at(i)=path+(merged?4:0);
    if(path==3 && !merged) {
      U w[]={r.instruction,r.va>>12,r.operand_role};
      walkers.write((char*)w,sizeof(w)); if(!walkers) std::abort();
    }
  }
  ~State() {
    if(!pending.empty()) std::abort();
    std::ofstream routes;
    if(!ideal) routes.open("routes.bin",std::ios::binary);
    std::ofstream signatures(ideal?"ideal.order":"baseline.order",std::ios::binary);
    for(const auto& [id,r]:rows) {
      U n=r.next;
      if(n!=r.route.size() || !n || std::find(r.route.begin(),r.route.end(),255)!=r.route.end()) std::abort();
      U a[]={id,n,r.signature}; signatures.write((char*)a,sizeof(a));
      if(!ideal) {routes.write((char*)a,16); routes.write((char*)r.route.data(),n);}
    }
    signatures.flush(); walkers.flush(); if(!ideal) routes.flush();
    if(!signatures || !walkers || (!ideal && !routes)) std::abort();
    std::fprintf(stderr,"PROMOTION %llu %llu %llu %llu\n",fast,forced_l1,forced_st,owner_merge_avoided);
  }
};
inline State& obs() {static State state;return state;}
}
