#include "bounded_pim.h"
#include "bounded_json.h"
#include <algorithm>
#include <functional>
#include <iostream>
#include <stdexcept>
#include <vector>
namespace pim::ooo {
namespace {
using namespace bounded;
void check(bool c, const char* message) { if (!c) throw std::runtime_error(message); }
template<class F> void rejects(F f) { bool threw = false; try { f(); } catch (const std::exception&) { threw = true; } check(threw, "invalid operation accepted"); }
struct Trial { Stats stats; std::vector<std::shared_ptr<Ticket>> tickets; };
Trial trial(Config c, unsigned count, bool same_group = false) {
  Backend b(c); Trial out;
  for (Cycle now = 1; now < 100000; ++now) {
    b.tick(now);
    for (const auto& t : out.tickets) if (b.ready(*t) && t->core_completed == unset) b.complete(t);
    if (out.tickets.size() < count) {
      const auto n = static_cast<unsigned>(out.tickets.size()); const unsigned g = same_group ? 0 : n % c.groups;
      if (b.can_accept(g)) out.tickets.push_back(b.accept(n, g, same_group ? 0 : g % c.return_lanes));
    }
    if (out.tickets.size() == count && b.idle()) break;
  }
  check(b.idle() && out.tickets.size() == count, "backend did not drain"); out.stats = b.stats();
  check(out.stats.completed == count && out.stats.returned_bytes == Cycle(count) * 128, "result conservation");
  check(out.stats.peak_inflight <= c.max_inflight && out.stats.peak_queued <= Cycle(c.groups) * c.queue_per_group &&
        out.stats.peak_results <= Cycle(c.groups) * c.result_slots_per_group, "capacity exceeded");
  Cycle residence = 0;
  for (const auto& t : out.tickets) {
    residence += t->core_completed - t->accepted;
    check(t->service_start > t->accepted && t->compute_done - t->compute_start == c.compute_cycles &&
          t->return_done - t->return_start == c.return_cycles() && t->core_completed >= t->merge_done, "invalid lifecycle");
  }
  const auto& s = out.stats;
  check(residence == s.queue_wait + s.data_service + s.compute_service + s.result_buffer_wait + s.return_wait +
        s.return_service + s.merge_wait + s.merge_service + s.core_wait, "stage sums not conserved");
  for (unsigned g = 0; g < c.groups; ++g) {
    Cycle previous = 0;
    for (const auto& t : out.tickets) if (t->group == g) { check(t->service_start >= previous, "same-group overlap"); previous = t->compute_done; }
  }
  for (unsigned lane = 0; lane < c.return_lanes; ++lane) {
    std::vector<std::shared_ptr<Ticket>> list;
    for (const auto& t : out.tickets) if (t->lane == lane) list.push_back(t);
    std::sort(list.begin(), list.end(), [](const auto& a, const auto& b) { return a->return_start < b->return_start; });
    Cycle previous = 0;
    for (const auto& t : list) { check(t->return_start >= previous, "return bandwidth exceeded"); previous = t->return_done; }
    check(s.lane_busy_cycles[lane] == list.size() * c.return_cycles(), "return occupancy mismatch");
  }
  return out;
}
}
int bounded_self_test() {
  unsigned passed = 0, failed = 0;
  const auto test = [&](const char* name, auto body) {
    try { body(); ++passed; std::cout << "PASS bounded " << name << '\n'; }
    catch (const std::exception& e) { ++failed; std::cerr << "FAIL bounded " << name << ": " << e.what() << '\n'; }
  };
  test("same_group_serial", [] { auto r = trial({}, 12, true); check(r.stats.queue_wait > 12, "missing queue wait"); });
  test("different_groups_parallel", [] { auto r = trial({}, 4); check(r.tickets[1]->compute_start < r.tickets[0]->compute_done, "independent groups serialized"); });
  test("return_backpressure", [] { Config c; c.compute_cycles = 1; c.result_slots_per_group = 1; c.return_beat_cycles = 80;
    auto r = trial(c, 30); check(r.stats.result_buffer_wait && r.stats.queue_wait, "return buffer did not stall compute"); });
  test("bounded_request_queue", [] { Config c; c.queue_per_group = 1; auto r = trial(c, 8, true); check(r.stats.queue_block_cycles > 0, "queue backpressure absent"); });
  test("inflight_until_core_completion", [] { Config c; c.max_inflight = 1; Backend b(c); b.tick(1); auto t = b.accept(1, 0, 0);
    for (Cycle n = 2; n < 120; ++n) b.tick(n);
    check(b.ready(*t) && !b.can_accept(1), "ready result freed inflight before CPU completion"); b.complete(t); check(b.can_accept(1), "completion did not release slot"); rejects([&] { b.complete(t); }); });
  test("merge_and_core_readiness", [] { Config c; c.merge_cycles = 30; c.merge_interval = 20; auto r = trial(c, 24); check(r.stats.merge_wait > 0, "merge throughput missing"); });
  test("fixed_data_service", [] { Config c; c.data_cycles = 37; auto r = trial(c, 8); check(r.stats.data_service == 8 * 37, "data delay lost"); });
  test("ingress_bandwidth", [] { Config c; c.admission_interval = 4; auto r = trial(c, 8); for (unsigned i = 1; i < r.tickets.size(); ++i)
    check(r.tickets[i]->accepted >= r.tickets[i-1]->accepted + 4, "admission bandwidth exceeded"); });
  test("fixed_route", [] { check(route_group(1, 7, 2, 2) == 1 && route_group(1, 7, 2, 4) == 3 && route_group(1, 7, 2, 1) == 0, "route changed");
    rejects([] { (void)route_group(0, 0, 2, 3); }); });
  test("sensitivity_9_profiles", [] { for (unsigned g : {1u,2u,4u}) for (unsigned latency : {48u,96u,192u}) { Config c; c.groups = g; c.compute_cycles = latency; trial(c, 40); } });
  test("return_rounds_up", [] { Config c; c.return_beat_bytes = 100; c.return_beat_cycles = 3; check(c.return_cycles() == 6, "fractional beat granted free bandwidth"); trial(c, 8); });
  test("config_rejections", [] { Config c; c.result_bytes = 64; rejects([&] { Backend b(c); }); c = {}; c.compute_cycles = 0; rejects([&] { Backend b(c); });
    auto j = configuration(Config{}); j.erase("max_inflight"); auto good = parse(j,64); check(good.compute_cycles == 96, "config readback");
    j["groups"] = -1; rejects([&] { parse(j,64); }); j["groups"] = 2; j["typo"] = 1; rejects([&] { parse(j,64); }); });
  test("no_early_completion", [] { Backend b({}); b.tick(1); auto t = b.accept(1,0,0); rejects([&] { b.complete(t); }); rejects([&] { b.tick(3); }); });
  test("measurement_counter_delta", [] { auto r = trial({}, 4); auto j = counters(r.stats, r.stats); check(j["returned_bytes"] == 0 && j["completed"] == 0, "warmup counter leakage"); });
  std::cout << "bounded tests: " << passed << " passed, " << failed << " failed\n";
  return failed ? 1 : 0;
}
} // namespace pim::ooo
#ifdef PIM_BOUNDED_STANDALONE
int main() { return pim::ooo::bounded_self_test(); }
#endif
