#pragma once
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <unordered_set>
#include <vector>
#include <unordered_map>
#include "sim/cur_tick.hh"

namespace gem5::pttime {
// One host stream for all three translation units. No simulated messages.
inline uint64_t start() {
    static const uint64_t value = std::strtoull(std::getenv("PIM_TIME_BEGIN"), nullptr, 10);
    return value;
}
inline void logEvent(char code, uint64_t a=0, uint64_t b=0, uint64_t c=0, uint64_t d=0) {
    static FILE *out = std::fopen(std::getenv("PIM_FS_AUDIT_PATH"),"wb");
    const uint64_t row[] = {uint64_t(code),curTick(),a,b,c,d};
    if (!out || std::fwrite(row,sizeof(row),1,out)!=1) std::abort();
}
struct Track {
    uint64_t latest = 0, open = 0;
    std::vector<uint64_t> tail;
};
inline std::unordered_map<uint64_t,Track> live;
inline std::unordered_set<uint64_t> seen;
}
