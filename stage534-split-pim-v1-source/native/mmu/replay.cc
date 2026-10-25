#include "mmu.h"
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

// Transport is deliberately minimal and strict. Input maps precede requests.
// It is a functional MMU stress feeder, NOT a CPU/PIM execution-time simulator.
int main(int argc, char** argv) {
  using namespace pim::mmu;
  try {
    if (argc != 3) throw std::invalid_argument("usage: mmu_replay CONFIG INPUT");
    Model model(Config::read(argv[1]));
    std::ifstream input(argv[2]);
    if (!input) throw std::invalid_argument("cannot open replay input");
    std::vector<Request> requests;
    std::string opcode;
    while (input >> opcode) {
      if (opcode == "M") {
        Entry e;
        if (!requests.empty() || !(input >> e.asid >> e.va >> e.pa >> e.shift >> e.readable >> e.writable)) throw std::invalid_argument("bad/late map");
        model.map(e);
      } else if (opcode == "R") {
        Request r{}; unsigned kind;
        if (!(input >> r.tag >> r.asid >> r.va >> kind >> r.write) || kind > 1) throw std::invalid_argument("bad request");
        r.kind = kind ? Kind::Prefetch : Kind::Demand; requests.push_back(r);
      } else throw std::invalid_argument("unknown input opcode");
    }
    std::size_t next = 0;
    std::cout << "tag,va,pa,submitted,completed,page_shift,fault,path\n";
    while (next < requests.size() || !model.idle()) {
      if (next < requests.size() && model.submit(requests[next])) ++next;
      model.tick();
      for (const auto& r : model.take_completed())
        std::cout << r.tag << ',' << r.va << ',' << r.pa << ',' << r.submitted << ',' << r.completed << ',' << r.page_shift << ',' << r.fault << ',' << r.path << '\n';
      if (model.cycle() > 1000000000ULL) throw std::runtime_error("replay timeout");
    }
    const auto& s = model.stats();
    std::cerr << "accepted=" << s.accepted << " completed=" << s.completed << " faults=" << s.faults
      << " walks=" << s.walks << " pte_references=" << s.pte_references << " memory_transactions=" << s.memory_transactions
      << " memory_bytes=" << s.memory_transactions * 64
      << " peak_ptw_queue=" << s.peak_ptw_queue << " ptw_queue_full_cycles=" << s.ptw_queue_full_cycles
      << " ptw_admission_wait_sum=" << s.ptw_admission_wait_sum << " ptw_admission_wait_max=" << s.ptw_admission_wait_max
      << " ptw_queue_wait_sum=" << s.ptw_queue_wait_sum << " ptw_queue_wait_max=" << s.ptw_queue_wait_max
      << " peak_walkers=" << s.peak_walkers << " walker_saturated_cycles=" << s.walker_saturated_cycles
      << " walk_service_sum=" << s.walk_service_sum << " walk_service_max=" << s.walk_service_max
      << " cycles=" << model.cycle() << '\n';
  } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
