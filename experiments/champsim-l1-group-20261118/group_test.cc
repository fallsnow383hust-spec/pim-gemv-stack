#include "mmu.h"
#include <algorithm>
#include <array>
#include <iostream>
#include <set>
#include <stdexcept>

using namespace pim::mmu;
namespace {
void expect(bool ok, const char* what) { if (!ok) throw std::runtime_error(what); }
struct Port : MemoryPort {
  bool ready = true;
  std::vector<u64> pending;
  bool issue(u64 line) override {
    expect(std::find(pending.begin(), pending.end(), line) == pending.end(), "duplicate physical PTE request");
    pending.push_back(line); return true;
  }
  std::vector<u64> take_completed() override {
    std::vector<u64> done;
    if (ready) { done.swap(pending); std::reverse(done.begin(), done.end()); }
    return done;
  }
};

void test(bool release) {
  Config cfg;
  cfg.model_itlb = true; cfg.l1_mshrs = 8; cfg.stlb_mshrs = 16;
  cfg.ptw_queue_entries = cfg.walkers = 4; cfg.ingress = 256;
  cfg.l1_stride_compression = true; cfg.pwc_leaf_wait_release = release; cfg.memory_slots = 0;
  Port port;
  Model model(cfg, &port);
  auto tile = std::make_shared<const StrideDescriptor>(StrideDescriptor{0x100fe0, 10240, 32, 64});
  expect(StrideDescriptor{0x100fe0,8192,32,64}.address(63) == 0x101000 + 31 * 8192, "last split index");
  std::vector<unsigned> indices;
  for (unsigned lane = 0; lane < 32; ++lane) {
    indices.push_back(2*lane);
    if ((tile->address(2*lane) & 4095) > 4096-64) indices.push_back(2*lane+1);
  }
  std::reverse(indices.begin(),indices.end());
  for (u64 asid : {1,2}) for (unsigned i : indices) {
    const u64 page = tile->address(i) & ~u64{4095};
    model.map({asid,page,page+(asid<<30),12});
  }
  expect(model.submit({1,1,tile->base}), "warm admission"); model.run(2000);
  expect(model.take_completed().size() == 1, "warm base");
  port.ready = false;
  std::map<u64,std::pair<u64,u64>> expected;
  for (unsigned i : indices) for (u64 asid : {1,2}) {
    const u64 address = tile->address(i), tag = 100*asid+i;
    Request r(tag,asid,address); r.pim = true; r.operand_role = 1; r.instruction = 77;
    r.pc=0x20; r.stride_descriptor=tile; r.stride_member=i;
    expect(model.submit(r),"tagged member admission");
    expected[tag]={address,address+(asid<<30)};
  }
  // A second dynamic instruction at the same PC shares a VPN. CPU and fetch
  // use their original banks and can join the outstanding page translation.
  Request repeated(500,1,tile->address(4)); repeated.instruction=78; repeated.pc=0x20;
  repeated.pim=true; repeated.operand_role=1; repeated.stride_descriptor=tile; repeated.stride_member=4;
  expect(model.submit(repeated),"second instruction"); expected[500]={repeated.va,repeated.va+(u64{1}<<30)};
  Request fetch(501,1,repeated.va); fetch.ifetch=true;
  expect(model.submit(fetch),"ITLB admission"); expected[501]=expected[500];
  expect(model.submit({502,1,repeated.va}),"CPU data admission"); expected[502]=expected[500];
  expect(model.submit({503,1,0x3f003}),"unmapped ordinary page");
  for (unsigned i=0;i<700;++i) model.tick();
  const auto peak=model.stats().group;
  expect(peak.hits>=1 && peak.peak_groups>=2 && peak.peak_members>8 && peak.peak_lookups<=8,
         "hits, reordered masks or bounded expansions not exercised");
  expect(model.stats().peak_l1<=8 && model.stats().peak_stlb<=16 && model.stats().peak_walkers<=4,
         "exceeded physical MMU resources");
  port.ready=true; model.run(50000);
  unsigned faults=0;
  for (const auto& reply:model.take_completed()) {
    if (reply.tag==503) { expect(reply.fault,"missing page translated"); ++faults; continue; }
    auto it=expected.find(reply.tag);
    expect(it!=expected.end() && !reply.fault && reply.va==it->second.first && reply.pa==it->second.second,
           "misdirected hit, split or out-of-order response");
    expected.erase(it);
  }
  const auto& g=model.stats().group;
  expect(expected.empty() && faults==1 && model.idle() && model.occupancy()==std::array<u64,5>{},
         "incomplete drain");
  expect(g.allocations==g.frees && g.admitted==g.expanded && g.expanded==g.completed &&
         g.admitted>g.allocations && (model.stats().leaf_wait.releases>0)==release,
         "compressed or leaf state conservation");
  std::cout<<"release="<<release<<" physical_l1_peak="<<model.stats().peak_l1
           <<" grouped_member_peak="<<g.peak_members<<" lookup_peak="<<g.peak_lookups
           <<" entries="<<g.allocations<<" members="<<g.completed<<" faults="<<faults<<'\n';
}
}
int main() { test(false); test(true); }
