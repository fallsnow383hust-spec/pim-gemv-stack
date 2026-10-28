// Full dense-model GEMV address sequence. Functional TLB only: no clock or PTW.
#include <array>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
using U = std::uint64_t;
constexpr U INVALID = ~U{0};

template<unsigned SETS, unsigned WAYS> struct Tlb {
  std::array<std::array<U, WAYS>, SETS> tags;
  Tlb() { for (auto& set : tags) set.fill(INVALID); }
  // MRU at index zero; exact per-set LRU, VPN modulo set count.
  bool probe(U vpn) {
    auto& s = tags[vpn % SETS];
    if (s[0] == vpn) return true;
    for (unsigned j = 1; j < WAYS; ++j) if (s[j] == vpn) {
      for (unsigned k = j; k; --k) s[k] = s[k-1];
      s[0] = vpn; return true;
    }
    return false;
  }
  void fill(U vpn) {
    auto& s = tags[vpn % SETS];
    for (unsigned j = WAYS-1; j; --j) s[j] = s[j-1];
    s[0] = vpn;
  }
};
struct Counts {
  U requests=0, l1_miss=0, stlb_miss=0, tiles=0, matrix_requests=0, vector_requests=0;
};
struct Hierarchy {
  Tlb<16,4> l1;
  Tlb<256,6> stlb;
  unsigned shift;
  Counts counts;
  explicit Hierarchy(unsigned s):shift(s){}
  void access(U address, bool matrix) {
    ++counts.requests;
    if (matrix) ++counts.matrix_requests; else ++counts.vector_requests;
    U vpn = address >> shift;
    if (l1.probe(vpn)) return;
    ++counts.l1_miss;
    if (!stlb.probe(vpn)) { ++counts.stlb_miss; stlb.fill(vpn); }
    l1.fill(vpn);
  }
};
struct Matrix { std::string name; unsigned layer; U m,n,base,vector; };
void require(bool p, const char* msg) { if (!p) throw std::runtime_error(msg); }
void emit(std::ostream& out, unsigned token, const Matrix& a, const Counts& c) {
  out << "{\"token\":" << token << ",\"matrix\":\"" << a.name << "\",\"layer\":" << a.layer
      << ",\"pim_instructions\":" << c.tiles << ",\"requests\":" << c.requests
      << ",\"matrix_requests\":" << c.matrix_requests << ",\"vector_requests\":" << c.vector_requests
      << ",\"l1_misses\":" << c.l1_miss << ",\"stlb_misses\":" << c.stlb_miss << "}\n";
  out.flush();
}
int main(int argc, char** argv) {
  try {
    require(argc==6, "usage: tlb_stream matrices.txt row|column page_shift tokens result.jsonl");
    bool row=std::string(argv[2])=="row";
    require(row || std::string(argv[2])=="column", "bad layout");
    unsigned shift=std::stoul(argv[3]), tokens=std::stoul(argv[4]);
    require(shift==12 || shift==21, "unsupported page size");
    require(tokens>=2 && tokens<=4, "need complete successive tokens");
    std::ifstream input(argv[1]); require(bool(input), "missing matrix inventory");
    std::vector<Matrix> matrices; Matrix a;
    while (input >> a.name >> a.layer >> a.m >> a.n >> a.base >> a.vector) {
      require(a.m && a.n && a.m%32==0 && a.n%128==0, "invalid tile geometry");
      require(a.m<=65536 && a.n<=262144, "out of supported geometry");
      require(a.base%2097152==0 && a.vector%2097152==0, "alignment contract");
      require(a.base+2*a.m*a.n<(U{1}<<47), "not lower canonical VA");
      require(a.vector>= (U{1}<<44), "vector namespace must not alias weights");
      matrices.push_back(a);
    }
    require(input.eof() && !matrices.empty(), "malformed inventory");
    std::ofstream output(argv[5]); require(bool(output), "cannot write output");
    Hierarchy h(shift); // One hierarchy across ALL matrices, layers and tokens.
    for (unsigned token=0; token<tokens; ++token) {
      for (const auto& a : matrices) {
        h.counts = {}; // Counters only: never reset tags at an operator boundary.
        for (U block=0; block<a.n; block+=128)
          for (U i=0; i<a.m; i+=32)
            for (U slot=0; slot<4; ++slot) {
              U o=block+32*slot;
              U first=a.base+2*(row ? i*a.n+o : o*a.m+i);
              U stride=2*(row ? a.n : a.m), previous=INVALID;
              // Segments are increasing and 64B aligned, so equal 4KiB
              // pages are adjacent. Coalesce on 4KiB in BOTH page-policy arms.
              for (U j=0; j<32; ++j) {
                U address=first+j*stride, page=address>>12;
                require((address&4095)<=4032, "segment crosses 4KiB");
                if (page!=previous) h.access(address,true);
                previous=page;
              }
              h.access(a.vector+2*i,false);
              ++h.counts.tiles;
            }
        require(h.counts.tiles==a.m*a.n/1024, "missing PIM tiles");
        emit(output,token,a,h.counts);
        std::cerr << "TOKEN " << token << " MATRIX " << a.name << " LAYER " << a.layer
                  << " TILES " << h.counts.tiles << '\n';
      }
    }
  } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
