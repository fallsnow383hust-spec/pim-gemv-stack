#pragma once
#include "observer.h"
#include <cstdint>

namespace pim::fullobs {
using U = unsigned long long;
inline bool queues(){ static bool b=std::getenv("QD_OBSERVE")!=nullptr; return b; }
inline bool xor_enabled(){static bool b=std::string(std::getenv("FULL_MODE"))=="xor8";return b;}
inline U index(U vpn,U sets,bool selected){return (selected ? vpn^(vpn>>8):vpn)%sets;}
struct Physical {
 U warm=std::stoull(std::getenv("PREF_ROI")),pim=0,pages=0,hash=1469598103934665603ULL;
 template<class R>void retire(const R& r){
  if(r.id<=warm)return;
  ++pim;
  for(const auto& a:r.addresses){
   qd::check(a.returned && !a.fault && a.page_shift==12);
   ++pages;hash=(hash^a.pa)*1099511628211ULL;
  }
 }
 void save(){std::ofstream f("physical.json");f<<"{\"pim\":"<<pim<<",\"pages\":"<<pages<<",\"hash\":"<<hash<<"}\n";qd::check(bool(f));}
};
inline Physical& physical(){static Physical p;return p;}
template<class R>void retire(const R& r){physical().retire(r);if(queues())qd::state().retire(r);}
inline void save(){physical().save();if(queues())qd::state().save();}
}
