#include "mmu.h"

#include <algorithm>
#include <array>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

using namespace pim::mmu;

namespace {

static_assert(page_table_levels == 4, "instruction-translation gate requires four levels");

void expect(bool value, const char* message) {
  if (!value) throw std::runtime_error(message);
}

Config profile() {
  Config c;
  c.model_itlb = true;
  c.l1_mshrs = 8;
  c.stlb_mshrs = 16;
  return c;
}

Request request(u64 tag, u64 va, bool instruction, u64 asid = 0) {
  Request r{tag, asid, va};
  r.ifetch = instruction;
  return r;
}

void check_drained(const Model& model) {
  expect(model.idle() && model.occupancy() == std::array<u64, 5>{} &&
         model.itlb_occupancy() == 0, "a completed translation leaked a resource");
}

Response one(Model& model, Request r) {
  expect(model.submit(r), "single request was rejected");
  model.run(3000);
  const auto replies = model.take_completed();
  check_drained(model);
  expect(replies.size() == 1 && replies.front().ifetch == r.ifetch &&
         replies.front().tag == r.tag && replies.front().va == r.va,
         "lost or misrouted translation response");
  return replies.front();
}

// Leave timing under test control. A refused read never enters the pending
// list; accepted reads complete only when explicitly released by the test.
struct ManualPort final : MemoryPort {
  bool accept = true;
  bool release = false;
  unsigned rejected = 0;
  std::vector<u64> accepted_lines, pending;
  bool issue(u64 line) override {
    if (!accept) { ++rejected; return false; }
    accepted_lines.push_back(line);
    pending.push_back(line);
    return true;
  }
  std::vector<u64> take_completed() override {
    std::vector<u64> replies;
    if (release) replies.swap(pending);
    return replies;
  }
};

template <class Predicate>
void until(Model& m, Predicate ready, const char* message) {
  for (unsigned n = 0; n < 2000 && !ready(); ++n) m.tick();
  expect(ready(), message);
}

void physical_walk_and_retry() {
  ManualPort port;
  port.accept = false;
  Model m(profile(), &port);
  // Four explicit 4 KiB table pages. For VA 0x55678 the leaf PTE is at
  // 0x40000 + 8 * 0x55; the MMU should ask the port for line 0x40280.
  m.map_at({0, 0x55000, 0x90000, 12}, {0x10000, 0x20000, 0x30000, 0x402a8});
  expect(m.submit(request(7, 0x55678, true)), "cold ifetch admission failed");
  until(m, [&] { return port.rejected >= 2; }, "ifetch bypassed PTE backpressure");
  expect(m.take_completed().empty() && port.accepted_lines.empty(),
         "ifetch completed during cache refusal");
  port.accept = true;
  port.release = true;
  m.run(3000);
  const auto replies = m.take_completed();
  expect(replies.size() == 1 && replies[0].tag == 7 && replies[0].ifetch &&
         !replies[0].fault && replies[0].pa == 0x90678,
         "cold ifetch mapping or owner is wrong");
  expect(port.accepted_lines == std::vector<u64>{0x10000, 0x20000, 0x30000, 0x40280},
         "cold ifetch did not send the four expected physical PTE lines");
  const auto warm = one(m, request(8, 0x55abc, true));
  expect(!warm.fault && warm.pa == 0x90abc && port.accepted_lines.size() == 4 &&
         m.stats().itlb_hits == 1 && m.stats().itlb_misses == 1 &&
         m.stats().itlb_requests == 2 && m.stats().itlb_completed == 2 &&
         m.stats().itlb_walks == 1, "hot ifetch should use its private L1");
}

void shared_mapping_both_directions() {
  for (bool first_instruction : {false, true}) {
    Model m(profile());
    m.map({0, 0x12000, 0x45000, 12});
    const auto first = one(m, request(1, 0x12456, first_instruction));
    const auto second = one(m, request(2, 0x12789, !first_instruction));
    expect(!first.fault && first.pa == 0x45456 && !second.fault && second.pa == 0x45789,
           "shared STLB returned an incorrect mapping");
    expect(m.stats().walks == 1 && m.stats().itlb_misses == 1 &&
           m.stats().itlb_hits == 0 && second.path == "stlb",
           "the opposite side should miss its private L1 and hit the shared STLB");
    const auto third = one(m, request(3, 0x12032, true));
    expect(!third.fault && third.pa == 0x45032 && m.stats().itlb_hits == 1,
           "instruction translation failed to fill its own L1");
  }
}

void shared_stlb_replacement() {
  Config c = profile();
  // Alternating instruction and data lookups must evict each other's STLB
  // mapping, while the other side cannot evict the single-entry ITLB.
  c.itlb = {1, 1, 1};
  c.stlb = {1, 1, 8};
  Model m(c);
  for (u64 vpn = 1; vpn <= 3; ++vpn) m.map({0, vpn << 12, (10 + vpn) << 12, 12});
  one(m, request(1, 0x1000, true));
  one(m, request(2, 0x2000, false));
  one(m, request(3, 0x1000, true));
  expect(m.stats().itlb_hits == 1 && m.stats().walks == 2, "data evicted the private ITLB");
  one(m, request(4, 0x3000, true));
  const auto data = one(m, request(5, 0x1000, false));
  expect(data.path == "walk" && !data.fault && data.pa == 0xb000 && m.stats().walks == 4,
         "evicted instruction/STLB mapping was incorrectly accessible on the data side");
}

void in_flight_cross_side_merge() {
  for (bool first_instruction : {false, true}) {
    Config c = profile();
    c.stlb_mshrs = 1;
    ManualPort port;
    Model m(c, &port);
    m.map({0, 0x1000, 0x71000, 12});
    auto leader = request(19, 0x1018, first_instruction);
    auto follower = request(19, 0x1078, !first_instruction);
    expect(m.submit(leader), "leader rejected");
    until(m, [&] { return !port.pending.empty(); }, "leader failed to start walk");
    expect(m.submit(follower), "follower rejected");
    until(m, [&] { return m.stats().stlb_cross_merges == 1; },
          "cross-side join blocked by an occupied STLB MSHR");
    expect(m.itlb_occupancy() == 1 && m.occupancy()[0] == 1 &&
           m.occupancy()[1] == 1 && m.occupancy()[3] == 1 &&
           m.take_completed().empty(), "wrong resources while the shared PTE is pending");
    port.release = true;
    m.run(3000);
    auto replies = m.take_completed();
    expect(replies.size() == 2 && m.stats().walks == 1 && m.stats().pte_references == 4,
           "same-page cross-side requests launched duplicate walks or lost a waiter");
    for (const auto& r : replies) {
      const auto& expected = r.ifetch == first_instruction ? leader : follower;
      expect(r.tag == 19 && !r.fault && r.va == expected.va && r.pa == 0x70000 + r.va,
             "two equal tags on different sides aliased or lost their individual offsets");
    }
    expect(replies.front().ifetch != replies.back().ifetch, "missing instruction/data response");
    check_drained(m);
  }

  ManualPort port;
  Model m(profile(), &port);
  m.map({0, 0x1000, 0x71000, 12, true, false});
  expect(m.submit(request(1, 0x1010, true)), "read-only ifetch admission failed");
  until(m, [&] { return !port.pending.empty(); }, "ifetch did not start");
  auto store = request(2, 0x1018, false);
  store.write = true;
  expect(m.submit(store), "read-only store admission failed");
  until(m, [&] { return m.stats().stlb_cross_merges == 1; }, "store did not join ifetch walk");
  port.release = true;
  m.run(3000);
  const auto replies = m.take_completed();
  expect(replies.size() == 2 && m.stats().walks == 1 && m.stats().faults == 1,
         "merged waiters must retain their own access permissions");
  for (const auto& r : replies)
    expect(r.ifetch ? (r.tag == 1 && !r.fault && r.pa == 0x71010)
                    : (r.tag == 2 && r.fault && r.pa == 0),
           "read-only leaf misrouted a store fault");
  check_drained(m);
}

void asid_and_faults() {
  Model m(profile());
  m.map({1, 0x1000, 0x21000, 12});
  m.map({2, 0x1000, 0x31000, 12});
  expect(m.submit(request(1, 0x1048, true, 1)) &&
         m.submit(request(2, 0x1048, false, 2)), "ASID setup failed");
  m.run(3000);
  auto replies = m.take_completed();
  expect(replies.size() == 2 && m.stats().walks == 2 && m.stats().stlb_cross_merges == 0,
         "two address spaces merged their translations");
  std::map<u64, u64> mappings;
  for (const auto& r : replies) {
    expect(!r.fault, "mapped page faulted");
    mappings.emplace(r.tag, r.pa);
  }
  expect(mappings == std::map<u64, u64>{{1, 0x21048}, {2, 0x31048}}, "ASID mapping leaked");
  const auto fault = one(m, request(3, 0x2000, true, 1));
  expect(fault.fault && fault.ifetch, "a missing instruction PTE did not fault");
  const auto other_context = one(m, request(4, 0x1048, true, 2));
  expect(!other_context.fault && other_context.pa == 0x31048, "instruction ASID alias");
}

void finite_resources() {
  Config c = profile();
  c.itlb_mshrs = 1;
  c.l1_mshrs = 2;
  c.stlb_mshrs = 2;
  c.walkers = 1;
  c.ptw_queue_entries = 1;
  c.memory_latency = 30;
  Model m(c);
  for (u64 vpn = 1; vpn <= 12; ++vpn) m.map({0, vpn << 12, (100 + vpn) << 12, 12});
  for (u64 vpn = 1; vpn <= 12; ++vpn)
    expect(m.submit(request(vpn, vpn << 12, vpn % 2 == 0)), "test input rejected");
  bool simultaneous = false, shared_queue = false;
  for (unsigned n = 0; !m.idle() && n < 4000; ++n) {
    m.tick();
    const auto occ = m.occupancy();
    const auto i = m.itlb_occupancy();
    expect(i <= 1 && occ[0] <= 2 && occ[1] <= 2 && occ[2] <= 1 && occ[3] <= 1,
           "a finite MMU resource overflowed");
    simultaneous |= i && occ[0];
    shared_queue |= occ[2] && occ[3];
  }
  check_drained(m);
  expect(simultaneous && shared_queue, "test did not exercise shared resource pressure");
  const auto replies = m.take_completed();
  std::set<u64> seen;
  for (const auto& r : replies) {
    expect(seen.insert(r.tag).second && r.ifetch == (r.tag % 2 == 0) &&
           !r.fault && r.pa == (100 + r.tag) * 4096, "pressure corrupted a response");
  }
  expect(seen.size() == 12 && m.stats().walks == 12 && m.stats().itlb_walks == 6 &&
         m.stats().itlb_requests == 6 && m.stats().itlb_completed == 6,
         "under pressure requests stalled indefinitely or escaped accounting");
}
}

int main() {
  const std::pair<const char*, void (*)()> tests[] = {
    {"cold four-level PTE addresses, physical-port retry, warm ITLB", physical_walk_and_retry},
    {"STLB hit in each direction, independent L1s", shared_mapping_both_directions},
    {"shared STLB replacement and private ITLB residency", shared_stlb_replacement},
    {"cross-side in-flight same-page join with full STLB and colliding tags", in_flight_cross_side_merge},
    {"address spaces and missing instruction PTE", asid_and_faults},
    {"finite I/D reservations, shared PTW queue/walker, forward progress", finite_resources}
  };
  int failures = 0;
  for (const auto& test : tests) {
    try { test.second(); std::cout << "PASS " << test.first << '\n'; }
    catch (const std::exception& err) {
      ++failures;
      std::cerr << "FAIL " << test.first << ": " << err.what() << '\n';
    }
  }
  return failures ? 1 : 0;
}
