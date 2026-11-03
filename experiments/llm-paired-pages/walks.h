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
#include <set>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include <sstream>

namespace pim::paired {
using U=uint64_t;
using Key=std::array<U,2>;
inline void check(bool ok){if(!ok) throw std::runtime_error("paired walker invariant");}
inline U packed(U va,unsigned role){return ((va>>12)<<2)|role;}
inline U leaf_key(U va,unsigned shift){return (va>>shift)*2+(shift==21);}
struct Stream {
  U prev_id=0, prev_vpn=0, prev_leaf=0, n=0;
  unsigned prev_shift=0;
  std::map<std::pair<bool,int64_t>,U> distance, huge_distance;
  void add(U id,U va,unsigned shift) {
    const auto vpn=va>>12, leaf=va>>shift;
    if(n++) {
      const bool internal=id==prev_id;
      ++distance[{internal,int64_t(vpn)-int64_t(prev_vpn)}];
      if(prev_shift==21 && shift==21)
        ++huge_distance[{internal,int64_t(leaf)-int64_t(prev_leaf)}];
    }
    prev_id=id;prev_vpn=vpn;prev_shift=shift;prev_leaf=leaf;
  }
  void write(std::ostream& out)const {
    auto dump=[&](const auto& hist) {
      out<<'[';bool first=true;
      for(const auto& [key,count]:hist) {
        if(!first)out<<',';
        first=false;out<<'['<<int(key.first)<<','<<key.second<<','<<count<<']';
      }
      out<<']';
    };
    out<<"{\"events\":"<<n<<",\"delta_4k\":";dump(distance);
    out<<",\"delta_2m_between_large_leaves\":";dump(huge_distance);out<<'}';
  }
};
struct State {
  U warm=std::stoull(std::getenv("PAIR_WARM"));
  bool resident=std::string(std::getenv("PAIR_MODE"))=="resident";
  std::vector<Key> original,actual;
  std::unordered_set<U> victims;
  std::unordered_map<U,std::vector<U>> pending;
  std::map<std::array<U,3>,Stream> streams; // PC, role, 0 effective L1 miss / 1 independent walk
  U fast=0,forced_l1=0,forced_st=0,avoided=0,retired_pim=0,last_id=0,walks_retired=0;
  U physical_order=1469598103934665603ULL,small_responses=0,huge_responses=0,terminal[2]{};
  State() {
    if(resident) {
      std::ifstream in("../baseline/walks.bin",std::ios::binary|std::ios::ate);
      auto bytes=in.tellg();check(bytes>=0 && bytes%sizeof(Key)==0);
      original.resize(size_t(bytes)/sizeof(Key));in.seekg(0);
      in.read(reinterpret_cast<char*>(original.data()),bytes);
      check(bool(in) && std::is_sorted(original.begin(),original.end()));
    }
  }
  bool in_roi(const mmu::Request& r)const{return r.pim && r.kind==mmu::Kind::Demand && r.instruction>warm;}
  bool owner(const mmu::Request& r)const {
    if(!resident || !in_roi(r))return false;
    return std::binary_search(original.begin(),original.end(),Key{r.instruction,packed(r.va,r.operand_role)});
  }
  bool eligible(const mmu::Request& r)const {
    return resident && in_roi(r) && (victims.count(leaf_key(r.va,12)) || victims.count(leaf_key(r.va,21)));
  }
  void insert(mmu::Cache& c,const mmu::Entry& e) {
    auto v=c.insert(e);
    if(resident && v && (v->va!=e.va || v->shift!=e.shift || v->asid!=e.asid)) {
      check(v->asid==1 && (v->shift==12 || v->shift==21));
      victims.insert(leaf_key(v->va,v->shift));
    }
  }
  void walk(const mmu::Request& r) {
    if(!in_roi(r)) return;
    const auto k=packed(r.va,r.operand_role);
    actual.push_back({r.instruction,k});pending[r.instruction].push_back(k);
  }
  template<class R> void retire(const R& r) {
    if(r.id<=warm)return;
    check(r.id>last_id);last_id=r.id;++retired_pim;
    auto w=pending.find(r.id);
    for(const auto& a:r.addresses) {
      check(a.page_shift==12 || a.page_shift==21);
      if(a.page_shift==12)++small_responses;else ++huge_responses;
      physical_order=(physical_order^a.pa)*1099511628211ULL;
      if(a.path=="l1")continue;
      check(a.path=="stlb" || a.path=="walk");
      const U role=a.column>=0?1:2;
      streams[{r.pc,role,0}].add(r.id,a.va,a.page_shift);
      if(w!=pending.end() && std::find(w->second.begin(),w->second.end(),packed(a.va,role))!=w->second.end()) {
        check(a.path=="walk");
        streams[{r.pc,role,1}].add(r.id,a.va,a.page_shift);++walks_retired;
      }
    }
    if(w!=pending.end())pending.erase(w);
  }
  void save() {
    check(pending.empty() && walks_retired==actual.size());
    std::sort(actual.begin(),actual.end());
    check(std::adjacent_find(actual.begin(),actual.end())==actual.end());
    check(std::includes(actual.begin(),actual.end(),original.begin(),original.end()));
    std::ofstream raw("walks.bin",std::ios::binary);
    raw.write(reinterpret_cast<const char*>(actual.data()),actual.size()*sizeof(Key));raw.close();check(bool(raw));
    std::ofstream f("observer.json");
    f<<"{\"retired_pim\":"<<retired_pim<<",\"walks\":"<<actual.size()<<",\"protected_walks\":"<<original.size()
     <<",\"fast\":"<<fast<<",\"forced_l1\":"<<forced_l1<<",\"forced_stlb\":"<<forced_st
     <<",\"avoided_merge\":"<<avoided<<",\"physical_order\":"<<physical_order
     <<",\"returns_4k\":"<<small_responses<<",\"returns_2m\":"<<huge_responses
     <<",\"ptw_terminal_l1\":"<<terminal[0]<<",\"ptw_terminal_l2\":"<<terminal[1]<<",\"strides\":[";
    bool comma=false;
    for(const auto& [k,s]:streams) {
      if(comma)f<<',';
      comma=true;f<<"{\"pc\":"<<k[0]<<",\"role\":"<<k[1]<<",\"independent\":"<<k[2]<<",\"hist\":";
      s.write(f);f<<'}';
    }
    f<<"]}";
    f.close();check(bool(f));
  }
};
inline State& state(){static State s;return s;}
}
