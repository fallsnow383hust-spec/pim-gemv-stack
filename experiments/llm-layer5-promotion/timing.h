#pragma once
#include <array>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>
#include <algorithm>

namespace pim::ooo::tailtime {
using U=unsigned long long;
struct Counter {
  U warm=std::stoull(std::getenv("PREF_ROI"));
  U n=0,gap[6]{},half=0,at_least_quarter=0,ties=0,share_sum=0,all_sum=0,walk_unique=0,pages=0;
  std::vector<U> span,first_wait,inject;
  template<class R> void record(const R& r,U all,U tail,bool walk) {
    if(r.id<=warm) return;
    if(r.addresses.size()<2 || r.translations_done<r.translation_issue_done || tail>all) std::abort();
    ++n; pages+=r.addresses.size(); ties+=tail==0; half+=2*tail>=all; at_least_quarter+=4*tail>=all;
    share_sum+=tail; all_sum+=all; walk_unique+=tail>0 && walk;
    ++gap[tail==0?0:tail==1?1:tail<=4?2:tail<=8?3:tail<=32?4:5];
    span.push_back(r.translations_done-r.translation_issue_start);
    first_wait.push_back(r.translation_issue_start-r.address_ready);
    inject.push_back(r.translation_issue_done-r.translation_issue_start);
  }
  ~Counter() {
    std::fprintf(stderr,"TIMING %llu %llu %llu %llu %llu %llu %llu %llu",n,pages,ties,half,at_least_quarter,share_sum,all_sum,walk_unique);
    for(auto x:gap) std::fprintf(stderr," %llu",x);
    std::fputc('\n',stderr);
    const auto print=[](const char* name,auto& v) {
      if(v.empty()) std::abort();
      U sum=0;for(auto x:v) sum+=x;
      std::sort(v.begin(),v.end());
      std::fprintf(stderr,"CLOCK %s %llu %llu %llu %llu\n",name,sum,v[(v.size()-1)/2],v[(95*v.size()+99)/100-1],v.back());
    };
    print("from_first",span);print("before_first",first_wait);print("inject",inject);
  }
};
inline Counter& observer(){static Counter c;return c;}
}
