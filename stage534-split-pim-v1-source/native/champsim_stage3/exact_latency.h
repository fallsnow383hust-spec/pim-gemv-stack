#pragma once
#include "latency_histogram.h"
namespace pim::ooo {
using ExactLatency = pim::metrics::ExactLatency;
inline ExactLatency latency_suffix(const std::vector<std::uint64_t>& all, std::size_t begin = 0) {
  if (begin > all.size()) throw std::logic_error("measurement sample counter regressed");
  ExactLatency result;
  for (auto it = all.begin() + begin; it != all.end(); ++it) result.push_back(*it);
  return result;
}
} // namespace pim::ooo
