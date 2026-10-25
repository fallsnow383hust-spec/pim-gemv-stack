#pragma once
#include <cstdint>
#include <optional>
#include <string>
namespace pim::ooo {
struct LayoutConfig {
  // Explicit opt-in preserves historical configurations and equivalence tests.
  std::string policy = "trace";
  std::optional<uint64_t> seed;
  std::string manifest_in, manifest_out;
};
}
