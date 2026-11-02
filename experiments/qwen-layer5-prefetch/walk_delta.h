#pragma once
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

// One simulated MMU per simulator process. Only demand-owned PIM matrix walks
// train this table. The pending forecasts and counters are observation only.
namespace walk_delta {
using i64 = std::int64_t;
using u64 = std::uint64_t;

struct Entry { i64 tag=0, next=0; unsigned confidence=0; };
struct Forecast { u64 vpn=0, due=0; bool valid=false, measured=false; };

class Predictor {
    std::array<Entry,64> table{};
    std::array<Forecast,8> forecasts{};
    u64 tick=0, last_vpn=0, last_asid=0;
    i64 previous=0;
    bool have_vpn=false, have_delta=false;
    const u64 warm=std::strtoull(std::getenv("PREF_ROI") ? std::getenv("PREF_ROI") : "0",nullptr,10);
    u64 triggers=0, untrained=0, bad=0, raw=0, skipped=0, admitted=0, evaluated=0, correct=0;
    Entry& entry(i64 delta) { return table[static_cast<u64>(delta)%table.size()]; }

 public:
    template<class Emit>
    void observe(u64 asid,u64 vpn,u64 instruction,unsigned distance,bool tight,Emit emit) {
        if (have_vpn && asid!=last_asid) { table={}; forecasts={}; have_vpn=false; have_delta=false; }
        last_asid=asid;
        bool measured=instruction>warm;
        ++tick; triggers+=measured;
        auto& due=forecasts[tick%forecasts.size()];
        if (due.valid && due.due==tick && due.measured) { ++evaluated; correct+=due.vpn==vpn; }
        due.valid=false;
        if (!have_vpn) { last_vpn=vpn; have_vpn=true; untrained+=measured; return; }
        const i64 delta=static_cast<i64>(vpn)-static_cast<i64>(last_vpn);
        last_vpn=vpn;
        if (have_delta) {
            auto& e=entry(previous);
            if (!e.confidence || e.tag!=previous) e={previous,delta,1};
            else if (e.next==delta) { if (e.confidence<3) ++e.confidence; }
            else if (--e.confidence==0) e={previous,delta,1};
        }
        previous=delta; have_delta=true;
        i64 step=delta, target=static_cast<i64>(vpn);
        for (unsigned n=0;n<distance;++n) {
            auto& e=entry(step);
            if (e.tag!=step || e.confidence<2) { untrained+=measured; return; }
            step=e.next; target+=step;
            if (target<0 || static_cast<u64>(target)>(~u64{0}>>12)) { bad+=measured; return; }
        }
        raw+=measured;
        forecasts[(tick+distance)%forecasts.size()]={static_cast<u64>(target),tick+distance,true,measured};
        if (tight) { skipped+=measured; return; }
        const bool accepted=emit(static_cast<u64>(target)<<12);
        admitted+=measured && accepted;
    }
    ~Predictor() {
        std::fprintf(stderr,"WALK_AUDIT %llu %llu %llu %llu %llu %llu %llu %llu\n",
            (unsigned long long)triggers,(unsigned long long)untrained,(unsigned long long)bad,(unsigned long long)raw,
            (unsigned long long)skipped,(unsigned long long)admitted,(unsigned long long)evaluated,(unsigned long long)correct);
    }
};
}
