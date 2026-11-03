#pragma once
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <optional>

namespace classic {
using Page = std::uint64_t;
using Delta = std::int64_t;
using Guess = std::optional<Page>;
constexpr unsigned entries = 64;

class Markov {
    struct Edge { Page next = 0; unsigned score = 0; };
    struct Row { Page tag = 0; std::array<Edge, 2> edges{}; };
    std::array<Row, entries> table{};
    Guess last;
public:
    Guess observe(Page page) {
        if (last) {
            auto& row = table[*last % entries];
            if (row.tag != *last) row = Row{*last, {}};
            auto& edges = row.edges;
            Edge* match = nullptr;
            for (auto& edge : edges)
                if (edge.score && edge.next == page) match = &edge;
            if (match) {
                if (match->score < 7) ++match->score;
            } else {
                auto& weakest = edges[edges[1].score < edges[0].score ? 1 : 0];
                weakest = {page, 1};
            }
        }
        last = page;
        const auto& row = table[page % entries];
        const auto& best = row.edges[row.edges[1].score > row.edges[0].score ? 1 : 0];
        if (row.tag == page && best.score) return best.next;
        return {};
    }
};

class Ghb {
    // Absolute sequence numbers distinguish overwritten ring entries. Zero is null.
    struct Slot { Page seq = 0, page = 0, previous = 0; };
    struct Head { Page pc = 0, seq = 0; };
    std::array<Slot, entries> ring{};
    std::array<Head, entries> index{};
    Page seq = 0;
public:
    Guess observe(Page pc, Page page) {
        auto& head = index[(pc ^ (pc >> 6)) % entries];
        Page link = head.pc == pc ? head.seq : 0;
        ++seq;
        ring[seq % entries] = {seq, page, link};
        head = {pc, seq};
        std::array<Delta, 16> delta{};
        unsigned count = 0;
        Page newer = page;
        while (link && count < delta.size()) {
            const auto& slot = ring[link % entries];
            if (slot.seq != link) break;
            delta[count++] = static_cast<Delta>(newer) - static_cast<Delta>(slot.page);
            newer = slot.page;
            link = slot.previous;
        }
        for (unsigned i = 1; i + 1 < count; ++i) {
            if (delta[i] != delta[0] || delta[i+1] != delta[1]) continue;
            const Delta target = static_cast<Delta>(page) + delta[i-1];
            if (target >= 0 && static_cast<Page>(target) <= (~Page{0} >> 12))
                return static_cast<Page>(target);
            break;
        }
        return {};
    }
};

class Predictor {
    Markov markov;
    Ghb ghb;
    Guess last_asid;
    // Audit only. Pending pages never participate in candidate selection.
    std::map<Page, Page> audit_pending;
    unsigned long long observations = 0, guesses = 0, evaluated = 0, correct = 0;
    const Page warm = std::strtoull(std::getenv("PREF_ROI") ? std::getenv("PREF_ROI") : "0", nullptr, 10);
public:
    Guess observe(bool absolute, Page asid, Page pc, Page page, Page instruction) {
        if (last_asid && *last_asid != asid) {
            markov = Markov{};
            ghb = Ghb{};
            audit_pending.clear();
        }
        last_asid = asid;
        const Page audit_key = absolute ? 0 : pc;
        const auto pending = audit_pending.find(audit_key);
        if (pending != audit_pending.end()) {
            ++evaluated;
            correct += pending->second == page;
            audit_pending.erase(pending);
        }
        Guess target = absolute ? markov.observe(page) : ghb.observe(pc, page);
        if (instruction > warm) {
            ++observations;
            if (target) {
                ++guesses;
                audit_pending[audit_key] = *target;
            }
        }
        return target;
    }
    ~Predictor() {
        std::fprintf(stderr,"CLASSIC_AUDIT %llu %llu %llu %llu\n", observations, guesses, evaluated, correct);
    }
};
}
