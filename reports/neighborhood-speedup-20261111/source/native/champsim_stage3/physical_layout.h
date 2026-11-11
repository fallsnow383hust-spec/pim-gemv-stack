#pragma once
#include "layout_config.h"
#include "mmu.h"
#include <nlohmann/json.hpp>
#include <array>
#include <vector>
class MEMORY_CONTROLLER;
namespace pim::ooo {
struct LayoutRow {
  mmu::Entry entry;
  // Root (configured level) through leaf (level 1), byte addresses of the actual PTEs.
  std::array<mmu::u64, mmu::page_table_levels> ptes;
};
struct PhysicalLayout {
  std::vector<LayoutRow> rows;
  nlohmann::json metadata;
};
PhysicalLayout make_physical_layout(std::vector<mmu::Entry> pages, MEMORY_CONTROLLER& dram,
                                    const LayoutConfig& config);
int layout_self_test();
}
