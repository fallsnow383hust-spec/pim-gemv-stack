#include "pim_pipeline.h"
#include "host_async.h"
#include <algorithm>
#include <stdexcept>
#include <tuple>

namespace pim::ooo {
namespace {
void require(bool value, const char* message) { if (!value) throw std::invalid_argument(message); }
mmu::Config scoped_mmu(const Config& config, mmu::Config mmu) {
  mmu.pim_perfect_l1 = config.pim_perfect_l1;
  mmu.pim_perfect_stlb = config.pim_perfect_stlb;
  mmu.tlb_oracle_normal_lookup = config.tlb_oracle_normal_lookup;
  mmu.pim_pte_cache_hit = config.pim_pte_cache_hit;
  mmu.stage522_diagnostics = config.stage522_diagnostics;
  mmu.pim_all_pte_hit = config.pim_all_pte_hit;
  mmu.pim_all_pte_hit_latency = config.pim_all_pte_hit_latency;
  mmu.pim_perfect_pwc = config.pim_perfect_pwc;
  mmu.pim_leaf_pte_l1_hit = config.pim_leaf_pte_l1_hit;
  mmu.pim_leaf_pte_l2_hit = config.pim_leaf_pte_l2_hit;
  mmu.pim_leaf_pte_llc_hit = config.pim_leaf_pte_llc_hit;
  mmu.pim_leaf_pte_l1_hit_latency = config.pim_leaf_pte_l1_hit_latency;
  mmu.pim_leaf_pte_l2_hit_latency = config.pim_leaf_pte_l2_hit_latency;
  mmu.pim_leaf_pte_llc_hit_latency = config.pim_leaf_pte_llc_hit_latency;
  return mmu;
}
bool physical_addresses_ready(const Record& r) {
  // expand() knows trace VAs at dispatch; do not exploit that knowledge before
  // address-register readiness and all translations have actually completed.
  return r.address_ready != NEVER && r.translations_done != NEVER && !r.fault &&
    !r.addresses.empty() && std::all_of(r.addresses.begin(), r.addresses.end(),
      [](const Access& a) { return a.returned && !a.fault; });
}
bool physical_overlap(const Record& a, const Record& b, bool a_writes_only, bool b_writes_only) {
  const auto& aa = a.ordering_addresses.empty() ? a.addresses : a.ordering_addresses;
  const auto& bb = b.ordering_addresses.empty() ? b.addresses : b.ordering_addresses;
  for (const auto& x : aa) {
    if (a_writes_only && !x.write) continue;
    for (const auto& y : bb) {
      if (b_writes_only && !y.write) continue;
      // Half-open PA byte intervals; subtraction avoids end-address overflow.
      // expand() has already split each operand at every 4 KiB boundary.
      if (x.pa <= y.pa ? y.pa - x.pa < x.bytes : x.pa - y.pa < y.bytes) return true;
    }
  }
  return false;
}
}
bool is_amx_opcode(const std::string& opcode) {
  return opcode.compare(0, 4, "TILE") == 0 || opcode.compare(0, 3, "TDP") == 0 ||
    opcode.compare(0, 4, "TTDP") == 0 || opcode == "LDTILECFG" || opcode == "STTILECFG";
}
void Config::validate() const {
  require(execution_model == "legacy_fixed" || bounded(), "unknown PIM execution model");
  if (bounded()) {
    bounded_backend.validate();
    require(bounded_backend.split_accumulator == split_pim(), "execution model and accumulator policy differ");
    require(bounded_backend.max_inflight == inflight, "bounded/global inflight capacity mismatch");
  }
  for (auto value : {translation_queue, ready_queue, data_ports, latency,
                    initiation_interval, engines, inflight, cpu_memory_latency})
    require(value > 0, "PIM resource sizes and latencies must be positive");
  prefetch.validate();
  if (prefetch.policy == "perfect_pim_sequence" || prefetch.policy == "ideal_pim_pb")
    require(pim_address_mode == "full_pages" && !perfect_l1 && !ideal_translation,
            "perfect sequence prefetch needs the full timed PIM demand path");
  require(pim_address_mode == "expanded" || pim_address_mode == "full_pages" || pim_address_mode == "matrix_base_vector" ||
          pim_address_mode == "matrix_base_only", "unknown PIM address mode");
  require(pim_all_pte_hit == "none" || pim_all_pte_hit == "l1d" ||
          pim_all_pte_hit == "l2" || pim_all_pte_hit == "llc", "unknown PIM PTE hit level");
  require(pim_all_pte_hit_latency > 0, "PTE hit latency must be positive");
  require(pim_pte_cache_hit == "none" || pim_pte_cache_hit == "l1d" ||
          pim_pte_cache_hit == "l2" || pim_pte_cache_hit == "llc", "unknown hierarchical PTE target");
  require(memory_ordering == "legacy_conservative" ||
          memory_ordering == "address_disambiguated_ideal_coherence", "unknown memory ordering mode");
  require(pim_leaf_pte_l1_hit_latency > 0 && pim_leaf_pte_l2_hit_latency > 0 &&
          pim_leaf_pte_llc_hit_latency > 0, "PIM leaf-PTE hit latencies must be positive");
  require(unsigned(ideal_translation) + unsigned(perfect_l1) + unsigned(pim_perfect_l1) +
          unsigned(pim_perfect_stlb) + unsigned(pim_all_pte_hit != "none") + unsigned(pim_pte_cache_hit != "none") +
          unsigned(pim_perfect_pwc) + unsigned(pim_leaf_pte_l1_hit) +
          unsigned(pim_leaf_pte_l2_hit) + unsigned(pim_leaf_pte_llc_hit) <= 1,
          "choose one translation counterfactual");
  require((!ideal_translation && !perfect_l1 && !pim_perfect_l1 && !pim_perfect_stlb &&
           pim_all_pte_hit == "none" && pim_pte_cache_hit == "none" && !pim_perfect_pwc &&
           !pim_leaf_pte_l1_hit && !pim_leaf_pte_l2_hit && !pim_leaf_pte_llc_hit) ||
          prefetch.policy == "none", "counterfactual must disable prefetch");
  for (const auto& [opcode, timing] : amx_timing) {
    require(is_amx_opcode(opcode), "AMX timing entry has non-AMX opcode");
    require(timing.latency && timing.initiation_interval && !timing.unit.empty(),
            "AMX timing requires positive latency/II and an explicit resource unit");
  }
}
void Record::expand(const std::string& mode) {
  require(addresses.empty(), "addresses expanded twice");
  std::vector<u64> instruction_vpns;
  auto append = [&](u64 va, unsigned bytes, bool write, int column = -1, unsigned lane = 32) {
    require(bytes && va <= NEVER - bytes, "invalid byte range");
    unsigned part = 0;
    while (bytes) {
      unsigned count = std::min(bytes, 4096u - static_cast<unsigned>(va % 4096));
      addresses.push_back({va, 0, count, write, false, false, NEVER, NEVER, NEVER, 0, {}, column});
      if (lane < 32) addresses.back().stride_member = 2 * lane + part++;
      va += count; bytes -= count;
    }
  };
  if (kind == Kind::Pim) {
    require(valid_m && valid_m <= 32 && valid_k && valid_k <= 32, "invalid fixed PIM tile");
    require(!(matrix & 1) && !(vector & 1), "BF16 operands must be 2B aligned");
    if (matrix_row_major) {
      require(matrix_row_stride >= 64 && matrix_row_stride % 64 == 0, "invalid row stride");
      require(matrix <= NEVER - 2 * valid_k &&
              matrix_row_stride <= (NEVER - matrix - 2 * valid_k) / 31, "row-major tile address overflow");
      // Same PU/column ownership and reduction order. A PU gathers 32 BF16
      // values (including padded M tails), not one contiguous 64B column.
      // No added row coalescer, page deduplication, or reorder policy.
      if (mode == "full_pages") {
        // All padded reduction rows, contiguous live output bytes per row.
        // This is a translation-footprint coalescer, not a numerical reordering.
        for (unsigned i = 0; i < 32; ++i)
          append(matrix + i * matrix_row_stride, 2 * valid_k, false, 0, i);
      } else {
        for (unsigned j = 0; j < valid_k; ++j)
          for (unsigned i = 0; i < 32; ++i)
            append(matrix + i * matrix_row_stride + 2 * j, 2, false, static_cast<int>(j));
      }
    } else {
      require(stride >= 64 && stride % 64 == 0, "invalid column stride");
      require(matrix <= NEVER - 64 &&
              (valid_k == 1 || stride <= (NEVER - matrix - 64) / (valid_k - 1)), "tile address overflow");
      for (unsigned j = 0; j < valid_k; ++j) append(matrix + j * stride, 64, false, static_cast<int>(j), j);
    }
    append(vector, 64, false);
  } else if (memory()) {
    if (!cpu_operands.empty()) {
      for (const auto& operand : cpu_operands) {
        require(operand.bytes && operand.bytes <= (1u << 20), "invalid CPU memory operand length");
        append(operand.va, operand.bytes, operand.write);
      }
    } else {
      require(cpu_bytes && cpu_bytes <= (1u << 20), "invalid CPU memory operand length");
      append(cpu_va, cpu_bytes, kind == Kind::Store);
    }
  }
  if (kind == Kind::Pim && mode == "full_pages") {
    full_page_translation = true;
    ordering_addresses = std::move(addresses);
    addresses.clear();
    // Finite: at most 66 page fragments for a full tile and vector.
    // ASID/permissions are common within this read-only PIM instruction.
    for (const auto& footprint : ordering_addresses) {
      auto found = std::find_if(addresses.begin(), addresses.end(), [&](const Access& prior) {
        return (prior.va >> 12) == (footprint.va >> 12) && prior.write == footprint.write;
      });
      unsigned index = static_cast<unsigned>(std::distance(addresses.begin(), found));
      if (found == addresses.end()) addresses.push_back(footprint);
      footprint_translation.push_back(index);
    }
  } else if (kind == Kind::Pim && mode != "expanded") {
    require(mode == "matrix_base_vector" || mode == "matrix_base_only", "unknown PIM address mode");
    ordering_addresses = std::move(addresses);
    addresses.clear();
    // One aligned BF16 base-address probe, NOT a 64B first-column probe.
    append(matrix, 2, false, 0);
    if (mode == "matrix_base_vector") append(vector, 64, false);
  }
  for (const auto& address : addresses) {
    const u64 vpn = address.va >> 12;
    if (std::find(instruction_vpns.begin(), instruction_vpns.end(), vpn) == instruction_vpns.end())
      instruction_vpns.push_back(vpn);
  }
  known_vpns = std::move(instruction_vpns);
}
Pipeline::Pipeline(Config config, mmu::Config mmu_config, mmu::MemoryPort* pte_memory, DataPort* data_memory)
    : config_(config), dtlb_request_width_(mmu_config.l1_ports), mmu_(scoped_mmu(config, mmu_config), pte_memory, config.prefetch, config.neighborhood),
      data_memory_(data_memory), next_engine_issue_(config.engines, 0) {
  config_.validate();
  if (config_.bounded()) {
    require(data_memory_ != nullptr, "bounded PIM requires the real DRAM address decoder");
    bounded_backend_ = std::make_unique<bounded::Backend>(config_.bounded_backend);
  }
  fast_stats_ = host_flag("PIM_HOST_FAST_STATS");
  require(dtlb_request_width_ > 0, "shared DTLB request width must be positive");
  for (const auto& [opcode, timing] : config_.amx_timing) {
    (void) opcode; next_amx_issue_.emplace(timing.unit, 0);
  }
}
void Pipeline::map(const mmu::Entry& entry) {
  require(now_ == 0, "mapping changes/shootdowns are not supported after simulation starts");
  mmu_.map(entry);
  if (config_.ideal_translation || config_.perfect_l1 || config_.pim_address_mode != "expanded") ideal_table_.map(entry);
}
void Pipeline::map_at(const mmu::Entry& entry, const std::array<u64,mmu::page_table_levels>& ptes) {
  require(now_ == 0, "mapping changes/shootdowns are not supported after simulation starts");
  mmu_.map_at(entry, ptes);
  if (config_.ideal_translation || config_.perfect_l1 || config_.pim_address_mode != "expanded") ideal_table_.map_at(entry, ptes);
}
bool Pipeline::can_admit(const Record& r) const {
  if (config_.split_pim() && r.kind == Kind::Pim && product_reservations_ >= config_.inflight) {
    product_capacity_blocked_ = true; return false;
  }
  return !r.memory() || tq_ < config_.translation_queue;
}
void Pipeline::admit(const std::shared_ptr<Record>& r) {
  require(can_admit(*r) && !records_.count(r->id), "invalid admission");
  (void) amx_timing(*r); // Fail closed before mutating queues or expanding addresses.
  if (r->amx()) {
    require(r->kind != Kind::Pim, "AMX opcode cannot identify a PIM instruction");
    require(r->amx_rows <= 16 && r->amx_col_bytes <= 64 && r->amx_reduction_pairs <= 16,
            "invalid AMX tile dimensions");
    if (r->cpu_opcode == "TDPBF16PS")
      require(r->kind == Kind::Alu && r->amx_rows && r->amx_col_bytes &&
              r->amx_col_bytes % 4 == 0 && r->amx_reduction_pairs,
              "TDPBF16PS requires a valid recorded BF16 tile shape");
    if (r->cpu_opcode == "TILELOADD" || r->cpu_opcode == "TILELOADDT1" || r->cpu_opcode == "TILESTORED") {
      const bool write = r->cpu_opcode == "TILESTORED";
      require(r->kind == (write ? Kind::Store : Kind::Load) && r->amx_rows && r->amx_col_bytes &&
              r->cpu_operands.size() == r->amx_rows, "tile memory requires every configured row");
      for (const auto& operand : r->cpu_operands)
        require(operand.bytes == r->amx_col_bytes && operand.write == write, "tile row width/direction mismatch");
    }
  }
  r->dispatched = now_; r->expand(config_.pim_address_mode);
  if (config_.split_pim() && r->kind == Kind::Pim) {
    ++product_reservations_;
    stats_.peak_product_reservations = std::max(stats_.peak_product_reservations, product_reservations_);
  }
  stats_.stage522_ordering_ranges += r->ordering_addresses.size();
  if (r->memory()) { r->tq = true; ++tq_; }
  if (r->kind == Kind::Pim) ++stats_.pim_instructions;
  else {
    ++stats_.cpu_instructions;
    if (r->memory()) ++stats_.cpu_memory_instructions;
  }
  records_.emplace(r->id, r); ++stats_.admitted;
}

void Pipeline::predict_cross(const Record& trigger, const CrossPimHint& future) {
  require(trigger.next_address == trigger.addresses.size() && trigger.translation_issue_done == now_,
          "cross prefetch must follow the current PIM's last accepted translation request");
  require(future.id > trigger.id && trigger.asid == future.asid,
          "cross prefetch must target a younger PIM instruction in the same ASID");
  ++stats_.cross_demand_groups;
  const auto existing = records_.find(future.id);
  const auto submitted = existing == records_.end() ? 0u : existing->second->next_address;
  const auto prior = cross_targets_.find(future.id);
  const u64 selected = prior == cross_targets_.end() ? 0 : prior->second;
  Record target{};
  target.kind = Kind::Pim;
  target.matrix = future.matrix;
  target.vector = future.vector;
  target.stride = future.stride;
  target.valid_m = future.rows;
  target.valid_k = future.columns;
  target.expand(config_.pim_address_mode);
  std::vector<u64> pages;
  u64 mask = 0;
  for (unsigned i = 0; i < target.addresses.size(); ++i) {
    const auto& page = target.addresses[i];
    if (page.column < 0) break;
    require(i < 64, "cross-target index overflow");
    const u64 vpn = page.va >> 12;
    if (std::find(trigger.known_vpns.begin(), trigger.known_vpns.end(), vpn) != trigger.known_vpns.end()) {
      if (config_.prefetch.cross_disjoint)
        require(std::none_of(trigger.addresses.begin(), trigger.addresses.end(), [&](const Access& access) {
          return access.column >= 0 && (access.va >> 12) == vpn;
        }), "disjoint prefetch target shares a matrix VPN with the trigger");
      if (pages.size() == 8) continue;
      ++stats_.cross_same_page_skips;
      continue;
    }
    if (pages.size() == 8) {
      if (config_.prefetch.cross_disjoint) continue;
      break;
    }
    if (i < submitted) {
      ++stats_.cross_submitted_target_skips;
      continue;
    }
    if (selected & (u64{1} << i)) {
      ++stats_.cross_repeated_target_skips;
      continue;
    }
    if (!mmu_.cross_prefetch_candidate(future.asid, page.va)) continue;
    pages.push_back(page.va);
    mask |= u64{1} << i;
  }
  if (pages.empty()) return;
  cross_targets_[future.id] |= mask;
  mmu::Request source{0, trigger.asid, trigger.matrix};
  source.pc = trigger.pc;
  source.instruction = trigger.id;
  source.pim = true;
  source.operand_role = 1;
  mmu_.exact_expanded_candidates(source, pages, 0);
}
void Pipeline::response(Record& r, unsigned index, const mmu::Response& reply) {
  auto& a = r.addresses.at(index);
  require(!a.returned, "duplicate translation completion");
  a.returned = true; a.pa = reply.pa; a.fault = reply.fault;
  a.completed = now_; a.page_shift = reply.page_shift; a.path = reply.path;
  auto& source = r.kind == Kind::Pim ? stats_.pim_translation : stats_.cpu_translation;
  const u64 service = now_ - a.submitted;
  ++source.completed; source.service_cycles_sum += service;
  source.service_cycles_max = std::max(source.service_cycles_max, service);
  if (reply.path == "l1" || reply.path == "perfect-l1-counterfactual") ++source.l1_hits;
  else if (reply.path == "pb") {
    // Stage 5.5 places the shared prefetch queue after the STLB, matching ATP.
    // A PB hit therefore also records the STLB miss that led to that lookup.
    ++source.pb_hits;
    ++source.stlb_misses;
  }
  else if (reply.path == "stlb") ++source.stlb_hits;
  else if (reply.path == "walk") ++source.stlb_misses;
  const bool matrix_base = r.kind == Kind::Pim && a.column == 0 && a.va == r.matrix;
  if (matrix_base) {
    auto& base = stats_.pim_matrix_base_translation;
    ++base.completed;
    base.service_cycles_sum += service;
    base.service_cycles_max = std::max(base.service_cycles_max, service);
    base.service_samples.push_back(service);
    if (reply.path == "l1" || reply.path == "perfect-l1-counterfactual") ++base.l1_hits;
    else if (reply.path == "pb") { ++base.pb_hits; ++base.stlb_misses; }
    else if (reply.path == "stlb") ++base.stlb_hits;
    else if (reply.path == "walk") ++base.stlb_misses;
  }
  ++r.returned; ++stats_.translation_responses; r.fault = r.fault || reply.fault;
  if (r.returned == r.addresses.size()) {
    r.translations_done = now_;
    // Static functional mapping is used solely to preserve full CPU/PIM
    // overlap checks. It has no TLB/PWC/cache effects and supplies no predictor
    // input. Base-only mode assumes all omitted operand pages are mapped.
    if (r.full_page_translation) {
      require(r.footprint_translation.size() == r.ordering_addresses.size(), "missing footprint translation owner");
      for (unsigned i = 0; i < r.ordering_addresses.size(); ++i) {
        auto& footprint = r.ordering_addresses[i];
        const auto& translated = r.addresses.at(r.footprint_translation[i]);
        require(translated.returned, "footprint used an unfinished translation");
        footprint.returned = true; footprint.fault = translated.fault;
        footprint.page_shift = translated.page_shift;
        footprint.submitted = translated.submitted; footprint.completed = translated.completed;
        footprint.path = translated.path;
        if (!translated.fault)
          footprint.pa = (translated.pa - (translated.va & 4095)) + (footprint.va & 4095);
      }
    } else {
      for (auto& footprint : r.ordering_addresses) {
        const auto mapped = ideal_response(r, footprint);
        require(!mapped.fault, "base-address mode requires mapped readable omitted operand pages");
        footprint.pa = mapped.pa; footprint.page_shift = mapped.page_shift;
      }
    }
    if (r.kind == Kind::Pim && !r.addresses.empty()) {
      auto critical = std::max_element(r.addresses.begin(), r.addresses.end(), [](const Access& left, const Access& right) {
        return std::tie(left.completed, left.submission_order) < std::tie(right.completed, right.submission_order);
      });
      u64 second = r.addresses.size() == 1 ? r.address_ready : 0;
      for (auto it = r.addresses.begin(); it != r.addresses.end(); ++it)
        if (it != critical) second = std::max(second, it->completed);
      auto& c = stats_.pim_critical;
      const u64 submission_wait = critical->submitted - r.address_ready;
      const u64 critical_service = critical->completed - critical->submitted;
      const u64 all_translation = r.translations_done - r.address_ready;
      const u64 slowest_gap = critical->completed - second;
      ++c.instructions; critical->column < 0 ? ++c.vector : ++c.matrix;
      if (critical->column >= 0) ++c.matrix_columns.at(static_cast<unsigned>(critical->column));
      if (critical->column == 0 && critical->va == r.matrix) {
        ++c.matrix_base;
        c.matrix_base_slowest_gap_sum += slowest_gap;
        c.matrix_base_slowest_gap_max = std::max(c.matrix_base_slowest_gap_max, slowest_gap);
        c.matrix_base_unique += slowest_gap > 0;
      }
      c.submission_wait_sum += submission_wait; c.submission_wait_max = std::max(c.submission_wait_max, submission_wait);
      c.service_sum += critical_service; c.service_max = std::max(c.service_max, critical_service);
      c.all_translation_sum += all_translation; c.all_translation_max = std::max(c.all_translation_max, all_translation);
      c.slowest_gap_sum += slowest_gap; c.slowest_gap_max = std::max(c.slowest_gap_max, slowest_gap);
      c.submission_wait_samples.push_back(submission_wait); c.service_samples.push_back(critical_service);
      c.all_translation_samples.push_back(all_translation); c.slowest_gap_samples.push_back(slowest_gap);
      ++c.paths[critical->path];
    }
    prepare_data(r);
  }
}
void Pipeline::prepare_data(Record& r) {
  if (data_memory_ == nullptr || r.kind == Kind::Pim || r.kind == Kind::Alu || r.fault || !r.data_accesses.empty()) return;
  for (const auto& access : r.addresses) {
    u64 pa = access.pa; unsigned bytes = access.bytes;
    while (bytes) {
      const unsigned part = std::min(bytes, 64u - static_cast<unsigned>(pa & 63));
      r.data_accesses.push_back({next_data_tag_++, pa, part, access.write, NEVER, NEVER});
      pa += part; bytes -= part;
    }
  }
}
bool Pipeline::data_done(const Record& r) const {
  return data_memory_ == nullptr || r.kind == Kind::Pim || r.kind == Kind::Alu ||
    (!r.data_accesses.empty() && r.data_returned == r.data_accesses.size());
}
bool Pipeline::store_visible(const Record& r) const {
  require(r.kind == Kind::Store, "store visibility queried for a non-store");
  // All hierarchy data responses define ideal shared visibility, not DRAM
  // writeback, ROB retirement, or real coherence completion. With no hierarchy
  // use the modeled CPU store completion instead.
  return !r.fault && (r.completed != NEVER ||
    (data_memory_ != nullptr && r.translations_done != NEVER && data_done(r)));
}
mmu::Response Pipeline::ideal_response(const Record& r, const Access& a) const {
  mmu::Response result{0, a.va, 0, now_, now_, 0, mmu::Kind::Demand, true, "ideal-translation-oracle"};
  if (!mmu::PageTable::canonical(a.va)) return result;
  u64 table = ideal_table_.root(r.asid);
  if (!ideal_table_.has_root(r.asid)) return result;
  for (unsigned level = mmu::page_table_levels; level; --level) {
    auto d = ideal_table_.read(table + ((a.va >> (12 + 9 * (level - 1))) & 511) * 8);
    if (!d.present) return result;
    if (d.leaf) {
      result.fault = a.write ? !d.writable : !d.readable;
      result.pa = result.fault ? 0 : d.address + (a.va & ((u64{1} << d.shift) - 1));
      result.page_shift = d.shift;
      return result;
    }
    table = d.address;
  }
  return result;
}
bool Pipeline::submit_ifetch(u64 tag, u64 asid, u64 pc) {
  mmu::Request r{tag, asid, pc, mmu::Kind::Demand, false};
  r.ifetch = true;
  r.pc = pc;
  return mmu_.submit(r);
}
std::vector<mmu::Response> Pipeline::take_ifetch_responses() {
  std::vector<mmu::Response> out;
  out.swap(fetch_responses_);
  return out;
}
void Pipeline::begin_cycle(u64 now) {
  require(now == now_ + 1, "PIM backend must advance exactly once per O3_CPU cycle, beginning at 1");
  now_ = now; dispatch_blocked_ = rq_blocked_ = engine_blocked_ = amx_blocked_ = false;
  product_capacity_blocked_ = false;
  if (bounded_backend_) bounded_backend_->tick(now);
  // Responses arise from last cycle's issues. This is the explicit one-cycle
  // core-to-MMU request handoff, not an implicit zero-latency cache lookup.
  mmu_.tick();
  for (auto& reply : mmu_.take_completed()) {
    if (reply.ifetch) { fetch_responses_.push_back(reply); continue; }
    if (reply.kind == mmu::Kind::Prefetch) continue;
    auto it = pending_.find(reply.tag);
    require(it != pending_.end(), "unowned MMU response");
    response(*records_.at(it->second.first), it->second.second, reply);
    pending_.erase(it);
  }
  for (auto [id, index] : perfect_pending_) {
    auto& r = *records_.at(id); auto reply = ideal_response(r, r.addresses.at(index));
    reply.path = "perfect-l1-counterfactual"; response(r, index, reply);
  }
  perfect_pending_.clear();
  if (data_memory_ != nullptr) for (u64 token : data_memory_->take_data_completed()) {
    auto it = pending_data_.find(token);
    require(it != pending_data_.end(), "unowned data-cache response");
    auto& r = *records_.at(it->second.first); auto& access = r.data_accesses.at(it->second.second);
    require(access.completed == NEVER, "duplicate data-cache response");
    access.completed = now_; ++r.data_returned; ++stats_.data_responses; pending_data_.erase(it);
  }
}
bool Pipeline::sources_ready_for_issue(const Record& r, bool addresses, bool all) const {
  return config_.split_pim() && r.kind == Kind::Pim ? addresses : all;
}
void Pipeline::observe(Record& r, bool address_ready, bool all_sources_ready) {
  if (address_ready && r.address_ready == NEVER) r.address_ready = now_;
  if (all_sources_ready && r.data_ready == NEVER) r.data_ready = now_;
  if (all_sources_ready && r.bounded_ticket) bounded_backend_->mark_accumulator_ready(r.bounded_ticket);
  if (!r.memory() || r.issued != NEVER) return;
  const bool trans = r.translations_done == NEVER;
  const bool raw = !sources_ready_for_issue(r, address_ready, all_sources_ready);
  r.translation_only_wait += trans && !raw;
  r.raw_only_wait += !trans && raw;
  r.joint_wait += trans && raw;
  // Never fill the ready queue with RAW-blocked younger operations: that can
  // deadlock an older producer waiting for a ready slot. Keep them in TQ.
  if (!trans && !raw && data_done(r) && r.tq && !r.fault && store_order_ready(r)) {
    if (rq_ < config_.ready_queue) {
      r.rq = true; r.tq = false; --tq_; ++rq_; r.ready_queued = now_;
    } else rq_blocked_ = true;
  }
  if (r.rq && !can_issue(r)) engine_blocked_ = true;
}
void Pipeline::finish_cycle() {
  stats_.product_capacity_block_cycles += product_capacity_blocked_;
  // A multi-address memory instruction owns the shared DTLB request interface
  // until all of its subrequests have been injected. Multiple instructions may
  // have translations outstanding, but demand injection never follows A/B/A
  // round-robin order. Only already observed register-ready addresses may enter.
  const auto eligible = [&](const Record& r) {
    return r.memory() && r.address_ready != NEVER &&
      (config_.early_translation || r.data_ready != NEVER) && r.next_address < r.addresses.size();
  };
  for (unsigned port = 0; port < dtlb_request_width_; ++port) {
    auto owner = translation_owner_ ? records_.find(translation_owner_) : records_.end();
    if (owner == records_.end() || !eligible(*owner->second)) {
      translation_owner_ = 0;
      owner = std::find_if(records_.begin(), records_.end(), [&](const auto& item) { return eligible(*item.second); });
      if (owner == records_.end()) break;
      translation_owner_ = owner->first;
    }
    auto& r = *owner->second;
    auto& a = r.addresses.at(r.next_address);
    if (config_.perfect_l1) {
      a.submitted = now_; perfect_pending_.emplace_back(r.id, r.next_address);
    } else if (config_.ideal_translation) {
      a.submitted = now_;
      response(r, r.next_address, ideal_response(r, a));
    } else {
      mmu::Request request{next_tag_, r.asid, a.va, mmu::Kind::Demand, a.write};
      request.pc = r.pc; request.instruction = r.id;
      request.pim = r.kind == Kind::Pim;
      request.pim_matrix_base = request.pim && a.column == 0 && a.va == r.matrix;
      request.operand_role = request.pim ? (a.column >= 0 ? 1u : 2u) : 0u;
      if (mmu_.compresses_l1() && request.operand_role == 1 && a.stride_member < 64) {
        if (!r.stride_descriptor) {
          mmu::StrideDescriptor shape{r.matrix, r.matrix_row_major ? r.matrix_row_stride : r.stride,
              r.matrix_row_major ? 32u : r.valid_k, r.matrix_row_major ? 2u * r.valid_k : 64u};
          r.stride_descriptor = std::make_shared<const mmu::StrideDescriptor>(shape);
        }
        request.stride_descriptor = r.stride_descriptor;
        request.stride_member = a.stride_member;
      }
      request.known_instruction_vpns = r.known_vpns;
      if (!mmu_.submit(request)) { ++stats_.dtlb_ingress_block_cycles; break; }
      if (config_.prefetch.exact_timing == "cross" && request.operand_role == 1) {
        auto target = cross_targets_.find(r.id);
        if (target != cross_targets_.end()) {
          require(r.next_address < 64, "cross-target confirmation index overflow");
          const u64 bit = u64{1} << r.next_address;
          if (target->second & bit) {
            mmu_.exact_confirm_demand();
            target->second &= ~bit;
            if (!target->second) cross_targets_.erase(target);
          }
        }
      }
      if (config_.prefetch.policy == "perfect_pim_sequence" &&
          config_.prefetch.exact_timing != "cross" && request.operand_role == 1) {
        const unsigned submitted = r.next_address + 1;
        require(r.next_address < 64, "PIM matrix sequence exceeds exact target mask");
        const u64 bit = u64{1} << r.next_address;
        if (r.exact_targets & bit) {
          mmu_.exact_confirm_demand();
          r.exact_targets &= ~bit;
        }
        if (submitted % 8 == 0) {
          // Expansion emits all matrix addresses before the vector. The PIM
          // demand path has already deduplicated split fragments by 4 KiB page.
          unsigned count = r.addresses.size();
          while (count && r.addresses[count - 1].column < 0) --count;
          require(count <= 64, "PIM matrix sequence exceeds exact target mask");
          const auto& policy = config_.prefetch;
          unsigned depth = policy.distance, first = count, stop = count;
          const unsigned block = 8;
          if (policy.exact_timing == "rolling") {
            depth = block;
            first = submitted;
            stop = std::min(count, first + block);
          } else if (count >= 4 * block) {
            if (policy.exact_timing == "adaptive") {
              if (submitted == block) {
                const auto used = mmu_.occupancy();
                r.exact_adaptive_depth = used[0] >= 6 || used[2] >= 3 || used[3] >= 3
                    ? 3 * block : block;
              }
              depth = r.exact_adaptive_depth;
            }
            // Fixed and adaptive cases predict the same final eight pages.
            // Align the trigger to an eight-page submission boundary even
            // when page splitting gives a nonmultiple-of-eight footprint.
            const unsigned trigger = ((count - depth) / block) * block;
            if (submitted == trigger) first = count - block;
          }
          if (first < stop) {
            std::vector<u64> targets;
            targets.reserve(stop - first);
            for (unsigned index = first; index < stop; ++index) {
              const auto& target = r.addresses[index];
              require(index >= submitted && target.column >= 0 &&
                      target.submitted == NEVER && !(r.exact_targets & (u64{1} << index)),
                      "perfect prefetch targeted a nonfuture or nonmatrix page");
              r.exact_targets |= u64{1} << index;
              targets.push_back(target.va);
            }
            mmu_.exact_expanded_candidates(request, targets, depth);
          }
        }
      }
      a.submitted = now_;
      pending_.emplace(next_tag_++, std::make_pair(r.id, r.next_address));
    }
    if (r.translation_issue_start == NEVER) {
      r.translation_issue_start = now_;
      ++stats_.translation_groups_started;
    }
    a.submission_order = next_submission_order_++;
    ++r.next_address; ++stats_.translation_requests; ++stats_.dtlb_request_slots;
    auto& source = r.kind == Kind::Pim ? stats_.pim_translation : stats_.cpu_translation;
    ++source.requests;
    if (r.kind == Kind::Pim && a.column == 0 && a.va == r.matrix)
      ++stats_.pim_matrix_base_translation.requests;
    if (r.next_address == r.addresses.size()) {
      require(!r.exact_targets && !cross_targets_.count(r.id),
              "exact prefetch target missing in the demand sequence");
      r.translation_issue_done = now_;
      translation_owner_ = 0;
      if (r.cross_hint) predict_cross(r, *r.cross_hint);
    }
  }
  // Ordinary CPU data enters the same finite cache/DRAM hierarchy as PTE
  // traffic after translation. PIM matrix/vector bytes remain at the PIM side;
  // only their address translations use this hierarchy.
  if (data_memory_ != nullptr) for (unsigned port = 0; port < config_.data_ports; ++port) {
    auto eligible = [&](const auto& p) {
      const auto& r = *p.second;
      return (r.kind == Kind::Load || r.kind == Kind::Store) && r.translations_done != NEVER &&
        !r.fault && r.data_ready != NEVER && store_order_ready(r) && r.next_data < r.data_accesses.size();
    };
    auto it = records_.upper_bound(last_data_record_);
    while (it != records_.end() && !eligible(*it)) ++it;
    if (it == records_.end()) {
      it = records_.begin(); while (it != records_.end() && !eligible(*it)) ++it;
    }
    if (it == records_.end()) break;
    auto& r = *it->second; auto& access = r.data_accesses.at(r.next_data);
    if (!data_memory_->issue_data({access.token, access.pa, r.pc, r.id, access.bytes, access.write})) {
      ++stats_.data_port_rejections; break;
    }
    access.submitted = now_; pending_data_.emplace(access.token, std::make_pair(r.id, r.next_data));
    last_data_record_ = r.id; ++r.next_data; ++stats_.data_requests;
  }
  stats_.peak_tq = std::max(stats_.peak_tq, tq_); stats_.peak_rq = std::max(stats_.peak_rq, rq_);
  stats_.peak_inflight = std::max(stats_.peak_inflight, running_);
  stats_.tq_full_cycles += dispatch_blocked_; stats_.rq_full_cycles += rq_blocked_;
  stats_.engine_blocked_cycles += engine_blocked_;
  stats_.amx_resource_blocked_cycles += amx_blocked_;
  for (const auto& [id, ptr] : records_) {
    (void)id; const auto& r = *ptr; if (!r.tq) continue;
    unsigned reason;
    if (r.fault) reason = 0;
    else if (r.address_ready == NEVER) reason = 1;
    else if (r.translations_done == NEVER) reason = r.data_ready == NEVER ? 2 : 3;
    else if (r.data_ready == NEVER) reason = 4;
    else if (!data_done(r)) reason = 5;
    else if (!store_order_ready(r)) reason = 6;
    else reason = 7;
    count_tq(0, reason);
    count_tq(r.kind == Kind::Pim ? 1 : 2, reason);
    if (dispatch_blocked_) count_tq(3, reason);
  }
  require(tq_ <= config_.translation_queue && rq_ <= config_.ready_queue && running_ <= config_.inflight, "PIM resource overflow");
}
void Pipeline::count_tq(unsigned bank, unsigned reason) {
  static const std::array<std::string, 8> names = {"fault", "address_not_ready", "translation_and_RAW",
    "translation_only", "translated_waiting_RAW", "translated_waiting_data", "translated_waiting_order",
    "translated_waiting_ready_queue"};
  auto& cached = tq_counter_cache_[bank][reason];
  if (fast_stats_ && cached) { ++*cached; return; }
  auto& counters = bank == 0 ? stats_.tq_entry_cycles : bank == 1 ? stats_.pim_tq_entry_cycles :
                   bank == 2 ? stats_.cpu_tq_entry_cycles : stats_.tq_blocked_entry_cycles;
  cached = &counters[names[reason]];
  ++*cached;
}
bool Pipeline::store_order_ready(const Record& r) const {
  if (config_.memory_ordering == "address_disambiguated_ideal_coherence") {
    if (!physical_addresses_ready(r)) return false;
    for (const auto& [id, earlier] : records_) {
      if (id >= r.id) break;
      if (!earlier->memory()) continue;
      if (earlier->kind == Kind::Store) {
        if (store_visible(*earlier)) continue;
        // CPU writes remain ordered even for disjoint bytes. CPU loads/PIM
        // reads may bypass only provably disjoint older stores.
        if (r.kind == Kind::Store || !physical_addresses_ready(*earlier) ||
            physical_overlap(*earlier, r, true, false)) return false;
      } else if (r.kind == Kind::Store && earlier->completed == NEVER) {
        // WAR: do not overwrite operands still being read by an older PIM.
        // Waiting until whole-PIM completion is deliberately conservative.
        if (!physical_addresses_ready(*earlier) ||
            physical_overlap(*earlier, r, false, true)) return false;
      }
    }
    return true;
  }
  for (auto& [id, earlier] : records_) {
    if (id >= r.id) break;
    // Conservative memory ordering, not a speculative store disambiguator.
    if (earlier->kind == Kind::Store && earlier->retired == NEVER) return false;
    if (r.kind == Kind::Store && earlier->memory() && earlier->completed == NEVER) return false;
  }
  return true;
}
const AmxTiming* Pipeline::amx_timing(const Record& r) const {
  if (!r.amx()) return nullptr;
  const auto it = config_.amx_timing.find(r.cpu_opcode);
  require(it != config_.amx_timing.end(), "AMX instruction has no explicit timing profile");
  return &it->second;
}
bool Pipeline::can_issue(const Record& r) const {
  if (r.memory() && (!r.rq || r.fault || !store_order_ready(r))) return false;
  if (const auto* timing = amx_timing(r); timing && next_amx_issue_.at(timing->unit) > now_) {
    amx_blocked_ = true;
    return false;
  }
  if (!r.memory()) return true;
  if (r.kind != Kind::Pim) return true;
  if (bounded_backend_) return bounded_backend_->can_accept(bounded_route(r).first);
  return running_ < config_.inflight && std::any_of(next_engine_issue_.begin(), next_engine_issue_.end(), [&](u64 next) { return next <= now_; });
}
unsigned Pipeline::issue(Record& r) {
  require(r.issued == NEVER && can_issue(r), "premature or duplicate execution");
  r.issued = now_;
  if (r.memory()) { r.rq = false; --rq_; }
  if (r.kind == Kind::Pim) {
    if (bounded_backend_) {
      const auto [group, lane] = bounded_route(r);
      r.engine = group; r.bounded_ticket = bounded_backend_->accept(r.id, group, lane, r.data_ready);
      r.running = true; ++running_; ++stats_.issued_pim;
      // CPU timer is only a minimum handoff delay; can_complete gates wakeup.
      return 1;
    }
    auto it = std::find_if(next_engine_issue_.begin(), next_engine_issue_.end(), [&](u64 next) { return next <= now_; });
    r.engine = static_cast<unsigned>(std::distance(next_engine_issue_.begin(), it));
    *it = now_ + config_.initiation_interval; r.running = true; ++running_; ++stats_.issued_pim;
    return config_.latency;
  }
  if (const auto* timing = amx_timing(r)) {
    next_amx_issue_.at(timing->unit) = now_ + timing->initiation_interval;
    ++stats_.amx_opcode_issues[r.cpu_opcode];
    return timing->latency;
  }
  return r.memory() ? config_.cpu_memory_latency : r.alu_latency;
}
void Pipeline::complete(Record& r) {
  require(r.issued != NEVER && !r.fault, "completion without legal issue");
  require(can_complete(r), "PIM completion before return/CPU merge");
  if (r.bounded_ticket) bounded_backend_->complete(r.bounded_ticket);
  if (config_.split_pim() && r.kind == Kind::Pim) {
    require(product_reservations_ > 0, "PIM product reservation underflow"); --product_reservations_;
  }
  r.completed = now_;
  if (r.kind == Kind::Pim) {
    require(r.address_ready != NEVER && r.translations_done != NEVER && r.issued >= r.translations_done,
            "PIM completion lacks translation lifecycle timestamps");
    const u64 address_to_complete = now_ - r.address_ready;
    const u64 translation_to_issue = r.issued - r.translations_done;
    const u64 translation_to_complete = now_ - r.translations_done;
    auto& p = stats_.pim_isa;
    ++p.completed;
    p.address_to_complete_sum += address_to_complete;
    p.address_to_complete_max = std::max(p.address_to_complete_max, address_to_complete);
    p.translation_to_issue_sum += translation_to_issue;
    p.translation_to_issue_max = std::max(p.translation_to_issue_max, translation_to_issue);
    p.translation_to_complete_sum += translation_to_complete;
    p.translation_to_complete_max = std::max(p.translation_to_complete_max, translation_to_complete);
    p.address_to_complete_samples.push_back(address_to_complete);
    p.translation_to_issue_samples.push_back(translation_to_issue);
    p.translation_to_complete_samples.push_back(translation_to_complete);
  }
  if (r.running) { r.running = false; --running_; }
}
void Pipeline::retire(Record& r) {
  require(r.completed != NEVER && !r.fault, "retiring fault/incomplete instruction");
  r.retired = now_; records_.erase(r.id);
}
bool Pipeline::drained() const { return records_.empty() && pending_.empty() && pending_data_.empty() && perfect_pending_.empty() &&
  mmu_.idle() && !tq_ && !rq_ && !running_ && !product_reservations_ && !translation_owner_ && (!bounded_backend_ || bounded_backend_->idle()); }
std::string Pipeline::head_reason(const Record& r) const {
  if (r.fault) return "fault";
  if (r.renamed == NEVER) return "rename_or_schedule";
  if (r.memory() && r.address_ready == NEVER) return "address_RAW";
  if (r.memory() && r.translations_done == NEVER) return "translation";
  if (r.data_ready == NEVER && !(config_.split_pim() && r.kind == Kind::Pim)) return "data_RAW";
  if (!data_done(r)) return "data_memory";
  if (r.issued == NEVER) return "queue_or_issue";
  if (r.completed == NEVER) return r.bounded_ticket ? bounded_backend_->reason(*r.bounded_ticket) : "execution_or_completion";
  return "retire_ready";
}
std::pair<unsigned, unsigned> Pipeline::bounded_route(const Record& r) const {
  require(r.kind == Kind::Pim && r.translations_done != NEVER && !r.addresses.empty() &&
          r.addresses.front().returned && !r.fault, "PIM route before demanded translations completed");
  const auto location = data_memory_->pim_location(r.addresses.front().pa);
  require(location.channels == config_.bounded_backend.return_lanes, "PIM return lanes must match decoded channel count");
  return {bounded::route_group(location.channel, location.bankgroup, location.channels, config_.bounded_backend.groups), location.channel};
}
bool Pipeline::can_complete(const Record& r) const {
  if (bounded_backend_ && r.kind == Kind::Pim) return r.bounded_ticket && bounded_backend_->ready(*r.bounded_ticket);
  return true;
}
} // namespace pim::ooo
