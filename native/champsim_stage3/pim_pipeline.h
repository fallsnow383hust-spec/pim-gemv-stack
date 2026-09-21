#pragma once
#include "mmu.h"
#include <array>
#include <map>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

namespace pim::ooo {
using mmu::u64;
constexpr u64 NEVER = ~u64{0};
enum class Kind { Alu, Load, Store, Pim };
struct Config {
  unsigned translation_queue = 32, ready_queue = 32, data_ports = 1;
  unsigned latency = 32, initiation_interval = 1, engines = 1, inflight = 64;
  unsigned cpu_memory_latency = 1;
  bool early_translation = true, ideal_translation = false;
  bool perfect_l1 = false;
  mmu::PrefetchConfig prefetch;
  void validate() const;
};
struct DataRequest { u64 token, pa, pc, instruction; unsigned bytes; bool write; };
class DataPort {
 public:
  virtual ~DataPort() = default;
  virtual bool issue_data(const DataRequest& request) = 0;
  virtual std::vector<u64> take_data_completed() = 0;
};
struct Access {
  u64 va, pa = 0;
  unsigned bytes;
  bool write = false, returned = false, fault = false;
  u64 submitted = NEVER, completed = NEVER, submission_order = NEVER;
  unsigned page_shift = 0;
  std::string path;
  int column = -1;
};
struct DataAccess {
  u64 token = 0, pa = 0;
  unsigned bytes = 0;
  bool write = false;
  u64 submitted = NEVER, completed = NEVER;
};
struct CpuOperand {
  u64 va = 0;
  unsigned bytes = 1;
  bool write = false;
};
struct Record {
  u64 id = 0, pc = 0, asid = 0;
  Kind kind = Kind::Alu;
  u64 matrix = 0, vector = 0, stride = 0, cpu_va = 0;
  unsigned valid_m = 32, valid_k = 32, cpu_bytes = 0, address_sources = 0;
  unsigned alu_latency = 1; // only overridden by explicitly synthetic unit tests
  std::vector<CpuOperand> cpu_operands;
  std::vector<Access> addresses;
  std::vector<u64> known_vpns;
  std::vector<DataAccess> data_accesses;
  std::vector<int> physical_sources, physical_destinations;
  std::vector<u64> producers;
  u64 dispatched = NEVER, renamed = NEVER, address_ready = NEVER, data_ready = NEVER;
  u64 translation_issue_start = NEVER, translation_issue_done = NEVER;
  u64 translations_done = NEVER, ready_queued = NEVER, issued = NEVER, completed = NEVER, retired = NEVER;
  u64 translation_only_wait = 0, raw_only_wait = 0, joint_wait = 0;
  unsigned next_address = 0, returned = 0, next_data = 0, data_returned = 0, engine = 0;
  bool tq = false, rq = false, running = false, fault = false;
  bool memory() const { return kind != Kind::Alu; }
  void expand();
};
struct TranslationSourceStats {
  u64 requests = 0, completed = 0;
  u64 l1_hits = 0, pb_hits = 0, stlb_hits = 0, stlb_misses = 0;
  u64 service_cycles_sum = 0, service_cycles_max = 0;
};
struct TranslationRoleStats {
  u64 requests = 0, completed = 0;
  u64 l1_hits = 0, pb_hits = 0, stlb_hits = 0, stlb_misses = 0;
  u64 service_cycles_sum = 0, service_cycles_max = 0;
  std::vector<u64> service_samples;
};
struct PimCriticalStats {
  u64 instructions = 0, matrix = 0, vector = 0, matrix_base = 0, matrix_base_unique = 0;
  u64 matrix_base_slowest_gap_sum = 0, matrix_base_slowest_gap_max = 0;
  std::array<u64, 32> matrix_columns{};
  u64 submission_wait_sum = 0, submission_wait_max = 0;
  u64 service_sum = 0, service_max = 0;
  u64 all_translation_sum = 0, all_translation_max = 0;
  u64 slowest_gap_sum = 0, slowest_gap_max = 0;
  std::vector<u64> submission_wait_samples, service_samples;
  std::vector<u64> all_translation_samples, slowest_gap_samples;
  std::map<std::string, u64> paths;
};
struct PimInstructionStats {
  u64 completed = 0;
  u64 address_to_complete_sum = 0, address_to_complete_max = 0;
  u64 translation_to_issue_sum = 0, translation_to_issue_max = 0;
  u64 translation_to_complete_sum = 0, translation_to_complete_max = 0;
  std::vector<u64> address_to_complete_samples, translation_to_issue_samples, translation_to_complete_samples;
};
struct Stats {
  u64 admitted = 0, issued_pim = 0, translation_requests = 0, translation_responses = 0;
  u64 data_requests = 0, data_responses = 0, data_port_rejections = 0;
  u64 peak_tq = 0, peak_rq = 0, peak_inflight = 0;
  u64 tq_full_cycles = 0, rq_full_cycles = 0, engine_blocked_cycles = 0;
  u64 dtlb_request_slots = 0, dtlb_ingress_block_cycles = 0, translation_groups_started = 0;
  std::map<std::string, u64> tq_entry_cycles, tq_blocked_entry_cycles;
  std::map<std::string, u64> cpu_tq_entry_cycles, pim_tq_entry_cycles;
  u64 cpu_instructions = 0, cpu_memory_instructions = 0, pim_instructions = 0;
  TranslationSourceStats cpu_translation, pim_translation;
  TranslationRoleStats pim_matrix_base_translation;
  PimCriticalStats pim_critical;
  PimInstructionStats pim_isa;
};
class Pipeline {
 public:
  Pipeline(Config config = {}, mmu::Config mmu_config = {}, mmu::MemoryPort* pte_memory = nullptr, DataPort* data_memory = nullptr);
  void map(const mmu::Entry& entry);
  void begin_cycle(u64 now);
  void finish_cycle();
  bool can_admit(const Record& record) const;
  void admit(const std::shared_ptr<Record>& record);
  void observe(Record& record, bool address_ready, bool all_sources_ready);
  bool can_issue(const Record& record) const;
  unsigned issue(Record& record);
  void complete(Record& record);
  void retire(Record& record);
  void dispatch_blocked() { dispatch_blocked_ = true; }
  std::string head_reason(const Record& record) const;
  const Stats& stats() const { return stats_; }
  const mmu::Stats& mmu_stats() const { return mmu_.stats(); }
  const mmu::PrefetchStats& prefetch_stats() const { return mmu_.prefetch_stats(); }
  const std::vector<mmu::PrefetchAudit>& prefetch_audit() const { return mmu_.prefetch_audit(); }
  void stop_prefetch() { mmu_.stop_prefetch(); }
  bool drained() const;
  bool ideal() const { return config_.ideal_translation; }
 private:
  Config config_;
  unsigned dtlb_request_width_ = 1;
  mmu::Model mmu_;
  DataPort* data_memory_ = nullptr;
  mmu::PageTable ideal_table_;
  std::map<u64, std::shared_ptr<Record>> records_;
  std::unordered_map<u64, std::pair<u64, unsigned>> pending_;
  std::unordered_map<u64, std::pair<u64, unsigned>> pending_data_;
  std::vector<std::pair<u64, unsigned>> perfect_pending_;
  std::vector<u64> next_engine_issue_;
  u64 now_ = 0, next_tag_ = 0, next_data_tag_ = 1, next_submission_order_ = 0;
  u64 tq_ = 0, rq_ = 0, running_ = 0, translation_owner_ = 0, last_data_record_ = 0;
  bool dispatch_blocked_ = false, rq_blocked_ = false, engine_blocked_ = false;
  Stats stats_;
  void response(Record& record, unsigned index, const mmu::Response& response);
  void prepare_data(Record& record);
  bool data_done(const Record& record) const;
  mmu::Response ideal_response(const Record& record, const Access& address) const;
  bool store_order_ready(const Record& record) const;
};
} // namespace pim::ooo
