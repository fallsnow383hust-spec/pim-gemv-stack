#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace pim::mmu {
using u64 = std::uint64_t;

struct CacheConfig { unsigned entries, ways, latency; };
struct Config {
  CacheConfig l1{64, 4, 1}, stlb{1536, 6, 8}, pb{64, 64, 2};
  std::array<CacheConfig, 3> psc{{{2, 2, 2}, {4, 4, 2}, {32, 4, 2}}};
  unsigned l1_mshrs = 4, stlb_mshrs = 4, walkers = 4;
  unsigned ingress = 32, max_waiters = 32, demand_quota = 8;
  unsigned psc_latency = 2, memory_latency = 50, memory_slots = 4;
  unsigned l1_ports = 1, pb_ports = 1, stlb_ports = 1;
  unsigned walk_ports = 1, memory_ports = 1, fill_ports = 1;
  bool merge_memory_lines = true;
  void validate() const;
  static Config read(const std::string& path);
};

struct Entry {
  u64 asid = 0, va = 0, pa = 0;
  unsigned shift = 12;
  bool readable = true, writable = true;
};

// Shared capacity across page sizes. Probe the candidate set for each supported
// size in parallel. ASID is tagged, not hashed. This is an explicit model choice.
class Cache {
 public:
  explicit Cache(CacheConfig config);
  std::optional<Entry> find(u64 asid, u64 va);
  void insert(const Entry& entry);
  void erase(const Entry& entry);
  void clear();
  std::size_t size() const;
 private:
  struct Slot { Entry entry; u64 age; };
  CacheConfig config_;
  u64 age_ = 0;
  std::vector<std::vector<Slot>> sets_;
};

struct Descriptor {
  bool present = false, leaf = false;
  u64 address = 0;
  unsigned shift = 0;
  bool readable = true, writable = true;
};

// Real four-level descriptor tree: the walker discovers leaves on PTE returns.
// No page-size oracle is exposed to the request/front-end path.
class PageTable {
 public:
  void map(const Entry& entry);
  u64 root(u64 asid) const;
  Descriptor read(u64 pte_pa) const;
  void freeze() { frozen_ = true; }
  static bool canonical(u64 va);
 private:
  u64 allocate_table();
  // Reserve top 1/16 of the modeled 52-bit PA space for synthetic page tables.
  u64 next_table_ = 0x000F000000000000ULL;
  std::map<u64, u64> roots_;
  std::map<u64, Descriptor> entries_;
  std::vector<Entry> mappings_;
  bool frozen_ = false;
};

enum class Kind { Demand, Prefetch };

// Optional asynchronous physical-memory path for page-table cache lines.
// The MMU owns descriptor consumption and same-line coalescing. With no port
// attached, the Stage 2 fixed-latency memory model remains unchanged.
class MemoryPort {
 public:
  virtual ~MemoryPort() = default;
  virtual bool issue(u64 line) = 0;
  virtual std::vector<u64> take_completed() = 0;
};

struct Request { u64 tag, asid, va; Kind kind = Kind::Demand; bool write = false; };
struct Response {
  u64 tag, va, pa, submitted, completed;
  unsigned page_shift;
  Kind kind;
  bool fault;
  std::string path;
};
struct Stats {
  u64 accepted = 0, rejected = 0, completed = 0, faults = 0;
  u64 l1_hits = 0, pb_hits = 0, stlb_hits = 0, walks = 0;
  u64 psc_hits = 0, pte_references = 0, memory_transactions = 0;
  u64 memory_line_merges = 0, request_merges = 0, late_prefetch_merges = 0;
  u64 memory_port_rejections = 0, memory_latency_sum = 0, memory_latency_max = 0;
  u64 l1_full_cycles = 0, stlb_full_cycles = 0, walker_full_cycles = 0;
  u64 memory_full_cycles = 0, ingress_full_cycles = 0;
  u64 l1_occupancy_sum = 0, stlb_occupancy_sum = 0, walker_occupancy_sum = 0;
  u64 peak_l1 = 0, peak_stlb = 0, peak_walkers = 0, peak_memory = 0, peak_ingress = 0;
  std::vector<u64> walk_start_cycles;
};

class Model {
 public:
  explicit Model(Config config = {}, MemoryPort* memory_port = nullptr);
  void map(const Entry& entry) { table_.map(entry); }
  bool submit(const Request& request);
  void tick();
  void run(u64 maximum_ticks = 1000000);
  bool idle() const { return operations_.empty(); }
  u64 cycle() const { return cycle_; }
  std::vector<Response> take_completed();
  const Stats& stats() const { return stats_; }
  void clear_translation_caches(bool l1 = true, bool stlb = true, bool pb = true, bool psc = true);
  std::array<u64, 4> occupancy() const;
 private:
  enum class State { L1Wait, L1Probe, L1Miss, PBWait, PBProbe, STWait,
    STProbe, STMiss, WalkWait, PSCProbe, MemoryWait, MemoryPending, FillWait, Done };
  struct Waiter { Request request; u64 submitted; };
  struct Operation {
    u64 id, asid, va;
    std::vector<Waiter> waiters;
    State state = State::L1Wait;
    u64 ready = 0, table = 0;
    unsigned level = 4;
    bool l1_reserved = false, stlb_reserved = false, walker_reserved = false;
    bool fault = false;
    std::optional<Entry> result;
    std::string path;
    bool demand() const;
  };
  struct MemoryRead { u64 line, issued, ready; std::vector<std::pair<u64, u64>> consumers; };
  Config config_;
  PageTable table_;
  Cache l1_, stlb_, pb_;
  std::array<Cache, 3> psc_;
  std::map<u64, Operation> operations_;
  std::vector<MemoryRead> memory_;
  MemoryPort* memory_port_ = nullptr;
  std::vector<Response> responses_;
  std::array<unsigned, 8> demand_streak_{};
  u64 cycle_ = 0, next_id_ = 0, outstanding_ = 0;
  Stats stats_;
  Operation* select(State state, unsigned arbiter, const std::function<bool(const Operation&)>& eligible = {});
  void finish(Operation& op);
  void consume_pte(Operation& op, u64 address);
  void complete_memory_line(u64 line);
  void probe(State waiting, State probing, Cache& cache, unsigned ports, unsigned latency, unsigned arbiter);
  void record_occupancy();
};
} // namespace pim::mmu
