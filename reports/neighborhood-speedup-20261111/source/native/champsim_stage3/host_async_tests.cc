#include "host_async.h"
#include <atomic>
#include <iostream>
#include <memory>
#include <chrono>

using pim::ooo::HostAsync;
void check(bool ok) { if (!ok) throw std::runtime_error("host async contract"); }
int main() {
  for (auto batch : {1u, 3u, 256u}) for (auto capacity : {1u, 2u}) {
    unsigned index = 0;
    HostAsync<unsigned> source([&]() -> std::optional<unsigned> {
      if (index == 10001) return std::nullopt;
      return index++;
    }, batch, capacity);
    for (unsigned i = 0; i < 10001; ++i) { auto n = source.next(); check(n && *n == i); }
    check(!source.next()); check(!source.next());
  }
  for (auto failure : {0u, 1u, 255u, 256u, 257u, 1025u}) {
    unsigned index = 0;
    HostAsync<unsigned> source([&]() -> std::optional<unsigned> {
      if (index == failure) throw std::runtime_error("sentinel");
      return index++;
    });
    for (unsigned i = 0; i < failure; ++i) check(source.next() == i);
    bool caught = false;
    try { source.next(); } catch (const std::runtime_error& error) { caught = std::string(error.what()) == "sentinel"; }
    check(caught);
  }
  std::atomic<unsigned> produced{0};
  {
    HostAsync<std::unique_ptr<unsigned>> source([&]() -> std::optional<std::unique_ptr<unsigned>> {
      return std::make_unique<unsigned>(produced++);
    }, 8, 2);
    auto first = source.next(); check(first && **first == 0);
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
    check(produced <= 32); // producer cannot run arbitrarily far ahead
  } // Cancellation while producer is blocked must join without deadlock.
  std::cout << "host async FIFO, EOF, partial-batch errors, cancellation and bound passed\n";
}
