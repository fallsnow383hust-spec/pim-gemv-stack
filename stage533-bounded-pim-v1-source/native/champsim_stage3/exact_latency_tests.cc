#include "exact_latency.h"
#include <iostream>
#include <random>

int main() {
  using namespace pim::ooo;
  std::mt19937_64 random(528);
  ExactLatency all, warm;
  std::vector<std::uint64_t> reference;
  for (unsigned i = 0; i < 100000; ++i) {
    const auto x = i % 11 == 0 ? random() % 1000000 : random() % 101;
    all.push_back(x); reference.push_back(x);
    if (i == 29999) warm = all;
  }
  const auto measured = all.after(warm);
  const auto old_measured = latency_suffix(reference, 30000);
  if (measured.bins != old_measured.bins || measured.count != old_measured.count || measured.sum != old_measured.sum) return 1;
  auto sorted = reference; std::sort(sorted.begin(), sorted.end());
  std::vector<std::uint64_t> suffix(reference.begin() + 30000, reference.end());
  std::sort(suffix.begin(), suffix.end());
  for (unsigned percent = 1; percent <= 100; ++percent) {
    if (all.percentile(percent) != sorted[(percent * sorted.size() + 99) / 100 - 1]) return 2;
    if (measured.percentile(percent) != suffix[(percent * suffix.size() + 99) / 100 - 1]) return 3;
  }
  ExactLatency repeated;
  for (std::uint64_t i = 0; i < 64000000; ++i) repeated.push_back(i % 128);
  const auto snapshot = repeated;
  for (std::uint64_t i = 0; i < 64000000; ++i) repeated.push_back(i % 128);
  const auto delta = repeated.after(snapshot);
  if (repeated.bins.size() != 128 || repeated.count != 128000000 || delta.bins != snapshot.bins || delta.sum != snapshot.sum) return 4;
  std::cout << "PASS exact integer distributions, all percentiles, warm subtraction; 128000000 samples use 128 bins\n";
}
