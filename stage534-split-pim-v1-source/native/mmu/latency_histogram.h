#pragma once
#include <algorithm>
#include <cstdint>
#include <map>
#include <stdexcept>
#include <vector>

namespace pim::metrics {
// Lossless integer-cycle histogram, not sampling or bucket approximation.
// In particular CPU data latencies must not retain billions of u64 samples.
struct ExactLatency {
  using value_type = std::uint64_t;
  std::map<value_type, value_type> bins;
  value_type count = 0, sum = 0;
  void push_back(value_type value) { ++bins[value]; ++count; sum += value; }
  value_type percentile(unsigned percent) const {
    if (!count) return 0;
    const value_type rank = std::max<value_type>(1, (percent * count + 99) / 100);
    value_type seen = 0;
    for (const auto& [value, n] : bins) if ((seen += n) >= rank) return value;
    throw std::logic_error("invalid histogram percentile");
  }
  ExactLatency after(const ExactLatency& warm) const {
    ExactLatency result = *this;
    if (count < warm.count || sum < warm.sum) throw std::logic_error("histogram regressed");
    result.count -= warm.count; result.sum -= warm.sum;
    for (const auto& [value, n] : warm.bins) {
      auto it = result.bins.find(value);
      if (it == result.bins.end() || it->second < n) throw std::logic_error("histogram bin regressed");
      if (!(it->second -= n)) result.bins.erase(it);
    }
    return result;
  }
};
} // namespace pim::metrics
