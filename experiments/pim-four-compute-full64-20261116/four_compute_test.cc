#include "bounded_json.h"
#include <array>
#include <fstream>
#include <iostream>
#include <stdexcept>

using namespace pim::ooo::bounded;

static void check(bool condition, const char* message) {
  if (!condition) throw std::runtime_error(message);
}

static Config profile(const char* path) {
  std::ifstream input(path);
  nlohmann::json pipeline;
  input >> pipeline;
  const auto c = parse(pipeline.at("pim").at("bounded_backend"),
                       pipeline.at("pim").at("inflight").get<unsigned>(), true);
  check(c.groups == 4 && c.compute_slots_per_group == 1 && c.compute_interval == 96 &&
        c.compute_cycles == 96 && c.return_lanes == 2, "reference compute profile mismatch");
  check(c.groups * c.queue_per_group == 32 && c.groups * c.result_slots_per_group == 4,
        "aggregate queue/result capacity must be conserved");
  return c;
}

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  auto c = profile(argv[1]);
  Backend backend(c);
  std::array<std::shared_ptr<Ticket>, 4> tickets;
  for (unsigned slot = 0; slot < tickets.size(); ++slot) {
    backend.tick(slot + 1);
    const unsigned channel = slot / 2;
    const unsigned bankgroup = slot % 2;
    const unsigned group = route_group(channel, bankgroup, 2, c.groups);
    check(group == slot, "four physical groups must be reachable");
    tickets[slot] = backend.accept(slot + 1, group, channel, 0);
  }
  backend.tick(5);
  for (const auto& ticket : tickets)
    check(ticket->state == State::Computing && ticket->compute_done > 5,
          "four independent instructions must actually overlap computation");
  check(backend.stats().peak_computing == 4, "actual computing peak must reach four");
  check(backend.stats().cycles_by_computing.at(4) > 0, "four-compute cycles missing");
  for (Cycle cycle = 6; cycle < 160; ++cycle) {
    backend.tick(cycle);
    for (const auto& ticket : tickets)
      if (ticket->core_completed == unset && backend.ready(*ticket)) backend.complete(ticket);
  }
  check(backend.idle() && backend.stats().completed == 4, "return/merge must drain");
  check(backend.stats().returned_bytes == 4 * 128, "result bytes must be conserved");
  for (unsigned lane = 0; lane < 2; ++lane)
    check(backend.stats().lane_returned_bytes[lane] == 256, "two return lanes must be retained");

  Backend conflict(c);
  conflict.tick(1);
  auto first = conflict.accept(1, 0, 0, 0);
  conflict.tick(2);
  auto second = conflict.accept(2, 0, 0, 0);
  conflict.tick(3);
  check(first->state == State::Computing && second->state == State::Queued,
        "same-group requests must retain physical contention");
  check(conflict.stats().peak_computing == 1, "different PCs cannot bypass the group limit");
  for (Cycle cycle = 4; cycle < 230; ++cycle) {
    conflict.tick(cycle);
    for (const auto& ticket : {first, second})
      if (ticket->core_completed == unset && conflict.ready(*ticket)) conflict.complete(ticket);
  }
  check(conflict.idle() && conflict.stats().completed == 2, "conflicting work must drain");
  auto delayed_config = c;
  delayed_config.data_cycles = 10;
  Backend delayed(delayed_config);
  delayed.tick(1);
  auto waiting = delayed.accept(1, 0, 0, 0);
  for (Cycle cycle = 2; cycle < 12; ++cycle) delayed.tick(cycle);
  check(waiting->state == State::Computing && delayed.stats().peak_computing == 0,
        "operand preparation must not be counted as active computation");
  delayed.tick(12);
  check(delayed.stats().peak_computing == 1, "computation must count from its actual start");
  const auto snapshot = backend.stats();
  backend.tick(160);
  const auto delta = counters(backend.stats(), snapshot, true);
  check(delta.at("cycles_by_computing").at("0").get<Cycle>() == 1,
        "ROI histogram must subtract the warmup snapshot");
  std::cout << "{\"status\":\"passed\",\"computing_peak\":4,"
               "\"return_lanes\":2,\"same_group_peak\":1}\n";
}
