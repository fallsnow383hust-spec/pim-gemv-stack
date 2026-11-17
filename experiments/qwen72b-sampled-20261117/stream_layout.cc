// The original manifest path and the native VirtualMemory allocator stay available.
#define make_physical_layout make_physical_layout_with_manifest
#include "physical_layout.cc"
#undef make_physical_layout
#include <sys/socket.h>
#include <linux/if_alg.h>
#include <cstring>
#include <string_view>
#include <optional>

namespace pim::ooo {
namespace {
class StreamingDigest {
  int operation = -1;
  std::string pending;

  void flush() {
    size_t done = 0;
    while (done < pending.size()) {
      const auto n = ::send(operation, pending.data() + done, pending.size() - done, MSG_MORE);
      check(n > 0, "kernel SHA256 update failed");
      done += static_cast<size_t>(n);
    }
    pending.clear();
  }

public:
  StreamingDigest() {
    const int algorithm = ::socket(AF_ALG, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    check(algorithm >= 0, "kernel hash socket unavailable");
    sockaddr_alg address{};
    address.salg_family = AF_ALG;
    std::memcpy(address.salg_type, "hash", 5);
    std::memcpy(address.salg_name, "sha256", 7);
    if (::bind(algorithm, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) == 0)
      operation = ::accept4(algorithm, nullptr, nullptr, SOCK_CLOEXEC);
    ::close(algorithm);
    check(operation >= 0, "kernel SHA256 unavailable");
    pending.reserve(2 * 65536);
  }
  StreamingDigest(const StreamingDigest&) = delete;
  ~StreamingDigest() { ::close(operation); }
  void add(std::string_view text) {
    pending.append(text);
    if (pending.size() >= 65536) flush();
  }
  std::string finish() {
    flush();
    unsigned char digest[32];
    check(::recv(operation, digest, sizeof(digest), MSG_WAITALL) == sizeof(digest), "kernel SHA256 final failed");
    std::ostringstream out;
    out << std::hex << std::setfill('0');
    for (auto byte : digest) out << std::setw(2) << static_cast<unsigned>(byte);
    return out.str();
  }
};
using Prefix = std::tuple<u64,unsigned,u64>;
}

// Without a saved manifest, hash the same canonical bytes a row at a time. This
// replaces the two multi-gigabyte JSON trees and their full-size strings.
PhysicalLayout make_physical_layout(std::vector<mmu::Entry> pages, MEMORY_CONTROLLER& dram,
                                    const LayoutConfig& config,const CodePages& code_pages) {
  if (!config.manifest_in.empty() || !config.manifest_out.empty())
    return make_physical_layout_with_manifest(std::move(pages),dram,config,code_pages);
  check(config.policy=="champsim" && (!pages.empty() || !code_pages.empty()),"invalid layout policy/inventory");
  auto key = [](const auto& e){return std::make_pair(e.asid,e.va);};
  std::sort(pages.begin(),pages.end(),[&](const auto& a,const auto& b){return key(a)<key(b);});
  const auto data_count=pages.size();
  for (const auto& code : code_pages) {
    auto end=pages.begin()+data_count;
    auto it=std::lower_bound(pages.begin(),end,code,[&](const auto& e,const auto& k){return key(e)<k;});
    if (it==end || key(*it)!=code) pages.push_back({code.first,code.second,0,12,true,false});
  }
  const u64 capacity=dram.size().count();
  check(capacity>1024*1024,"DRAM too small");
  std::set<Prefix> prefixes;
  std::array<std::optional<Prefix>,levels> previous{};
  StreamingDigest inventory;
  inventory.add("[");
  for (std::size_t i=0;i<pages.size();++i) {
    const auto& e=pages[i];
    check(e.shift==12 && e.asid<=std::numeric_limits<uint32_t>::max() && mmu::PageTable::canonical(e.va)
          && !(e.va&4095) && !(e.va>>(mmu::virtual_address_bits-1)), "invalid 4 KiB virtual page");
    check(!i || key(e)!=key(pages[i-1]),"duplicate virtual page");
    if(i) inventory.add(",");
    inventory.add(json::array({e.asid,e.va,e.readable,e.writable}).dump());
    for(unsigned j=0;j<levels;++j) {
      const auto level=levels-j;
      Prefix prefix{e.asid,level,e.va>>(12+9*level)};
      if(previous[j]!=prefix) {prefixes.insert(prefix);previous[j]=prefix;}
    }
  }
  inventory.add("]");
  check(pages.size()+prefixes.size()+2<(capacity-1024*1024)/page_size,
        "layout exceeds physical frame capacity; native refill prohibited");
  json contract={{"schema","pim-champsim-layout-v1"},{"allocator","ChampSim::VirtualMemory"},
    {"vmem_cc_sha256",PIM_VMEM_CC_SHA256},{"vmem_h_sha256",PIM_VMEM_H_SHA256},
    {"dram_bytes",capacity},{"page_size",page_size},{"page_table_levels",levels},
    {"virtual_address_scope",levels==4?"lower_canonical_48bit":"lower_canonical_57bit"},
    {"seed",config.seed?json(*config.seed):json(nullptr)},
    {"allocation_order",levels==4?"sorted_asid_va; each page: PTE levels 4,3,2,1 then data":
                                  "sorted_asid_va; each page: PTE levels 5,4,3,2,1 then data"},
    {"allocation_timing","host_setup_before_simulation; no minor-fault timing or cache/TLB warming"},
    {"inventory_sha256",inventory.finish()},{"data_pages",pages.size()}};
  if(!code_pages.empty()) {
    contract["data_pages"]=data_count;
    contract["instruction_pages"]=code_pages.size();
    contract["code_only_pages"]=pages.size()-data_count;
    contract["allocation_order"]="original sorted data inventory first, then sorted code-only (ASID,VA); each page: root-to-leaf PTEs then page frame";
  }
  PhysicalLayout result;
  result.rows.reserve(pages.size());
  std::vector<bool> data_frames(capacity/page_size);
  std::map<Prefix,u64> by_prefix;
  std::map<u64,Prefix> by_frame;
  previous={};
  std::array<u64,levels> previous_frame{};
  VirtualMemory vm(champsim::data::bytes{page_size},levels,champsim::chrono::clock::duration::zero(),dram,config.seed);
  StreamingDigest rows;
  rows.add("{\"contract\":"); rows.add(contract.dump()); rows.add(",\"rows\":[");
  for (const auto& e : pages) {
    const auto vpn=champsim::page_number{champsim::address{e.va}};
    LayoutRow r{e,{}};
    for(unsigned j=0;j<levels;++j) {
      const auto level=levels-j;
      const u64 pte=vm.get_pte_pa(static_cast<uint32_t>(e.asid),vpn,level).first.to<uint64_t>();
      const u64 frame=table_base(pte);
      r.ptes[j]=pte;
      check(pte<=capacity-8 && (pte&4095)==((e.va>>(12+9*(level-1)))&511)*8,"invalid native PTE range");
      Prefix prefix{e.asid,level,e.va>>(12+9*level)};
      if(previous[j]==prefix) {
        check(previous_frame[j]==frame,"conflicting native prefix");
      } else {
        auto a=by_prefix.emplace(prefix,frame); auto b=by_frame.emplace(frame,prefix);
        check((a.second || a.first->second==frame) && (b.second || b.first->second==prefix),"aliased page table");
        previous[j]=prefix;previous_frame[j]=frame;
      }
    }
    const auto pa=champsim::address{vm.va_to_pa(static_cast<uint32_t>(e.asid),vpn).first}.to<uint64_t>();
    check(!(pa&4095) && pa<=capacity-page_size && !data_frames[pa/page_size],"duplicate or invalid native frame");
    data_frames[pa/page_size]=true;r.entry.pa=pa;
    if(!result.rows.empty()) rows.add(",");
    rows.add(json::array({e.asid,e.va,pa,e.readable,e.writable,r.ptes}).dump());
    result.rows.push_back(r);
  }
  rows.add("]}");
  for(const auto& [frame,prefix] : by_frame) check(!data_frames[frame/page_size],"data/table overlap");
  result.metadata=contract;
  result.metadata["layout_sha256"]=rows.finish();
  result.metadata["page_table_pages"]=by_frame.size();
  result.metadata["source"]="native_allocator";
  result.metadata["trace_pa_ignored"]=true;
  return result;
}
}
