#include "observer.h"
#include <cassert>
#include <iostream>
int main(int argc,char**argv){
  assert(argc==2);const bool x=std::string(argv[1])=="xor8";
  using namespace pim::mmu;
  Cache a({64,4,1}),b({64,64,1}),c({256,256,1}),st({1536,6,8});
  for(unsigned i=0;i<64;++i){Entry e{1,uint64_t(i)*16*4096,uint64_t(i)*4096,12,true,true};a.insert(e);b.insert(e);}
  unsigned na=0,nb=0;for(unsigned i=0;i<64;++i){na+=bool(a.find(1,uint64_t(i)*16*4096));nb+=bool(b.find(1,uint64_t(i)*16*4096));}
  assert(na==4 && nb==64);
  for(unsigned i=0;i<256;++i)c.insert({1,uint64_t(i)*4096,uint64_t(i)*4096,12,true,true});
  for(unsigned i=0;i<256;++i)assert(c.find(1,uint64_t(i)*4096));
  for(unsigned i=0;i<16;++i)st.insert({1,uint64_t(i)*256*4096,uint64_t(i)*4096,12,true,true});
  unsigned n=0;for(unsigned i=0;i<16;++i)n+=bool(st.find(1,uint64_t(i)*256*4096));
  assert(n==(x?16:6));
  const auto hit=st.find(1,uint64_t(15)*256*4096);assert(hit);st.erase(*hit);assert(!st.find(1,hit->va));
  std::cout<<"PASS cache geometry/index/erase "<<argv[1]<<'\n';
}
