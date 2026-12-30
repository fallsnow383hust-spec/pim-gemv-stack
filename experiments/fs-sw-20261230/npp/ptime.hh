#pragma once
#include <cstdio>
#include <functional>
#include <cstdint>
#include <cstdlib>
#include <unordered_map>
#include <algorithm>
#include "sim/cur_tick.hh"

namespace gem5::ptime {
using U = uint64_t;
inline bool monitor() {
    static const bool yes = std::getenv("PIM_LIFE_LOG") != nullptr;
    return yes;
}
inline void log(char code,U a=0,U b=0,U c=0,U d=0) {
    if (!monitor()) return;
    static FILE *out = std::fopen(std::getenv("PIM_LIFE_LOG"),"wb");
    const U rec[] = {U(code),curTick(),a,b,c,d};
    if (!out || std::fwrite(rec,sizeof(rec),1,out)!=1) std::abort();
}
inline U soft = ~U(0);
inline std::unordered_map<U,std::pair<U,U>> targets;
inline std::unordered_map<U,U> ready;
inline U version = 0;
// Diagnostic race bookkeeping only, never read by DP. At most the
// outstanding Walker targets in the L2 can be waiting for a later grant.
struct Watch { U line; std::function<void(U)> arm; };
inline std::unordered_map<void*, Watch> watch;
inline void arm(U line, U due) {
    for (auto it=watch.begin(); it!=watch.end();) {
        if (it->second.line != line) { ++it; continue; }
        it->second.arm(due);
        it=watch.erase(it);
    }
}
inline U readyAt(U line) {
    const auto it = ready.find(line);
    return it == ready.end() ? ~U(0) : it->second;
}
struct Race { U id, deadline, generation; bool early; };
inline U serial = 0;
inline std::unordered_map<void*,Race> races;
inline U eligible=0, won=0, normal=0, naturalHit=0;
struct Finish {
    ~Finish() {
        const char *s=std::getenv("PIM_RACE_COUNTS");
        if (!s) return;
        auto f=std::fopen(s,"w");
        if (!f) std::abort();
        for (auto v:{eligible,won,normal,naturalHit,U(races.size())})
            std::fprintf(f,"%llu ",static_cast<unsigned long long>(v));
        std::fclose(f);
    }
};
inline Finish finish;
}

namespace gem5::ptime {
inline void *owner=nullptr;
inline std::function<void(void*,U,U)> notify;
}
