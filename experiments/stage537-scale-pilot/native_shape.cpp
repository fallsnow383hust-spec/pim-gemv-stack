// Stage537 shape-derived CPU GEMV pilot. No model weights, PIM execution or oneDNN.
#include "perf_window.h"
#include <immintrin.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <cerrno>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <vector>
#ifndef MADV_COLLAPSE
#define MADV_COLLAPSE 25
#endif

static volatile float sink=0;
static uint16_t bf16(float f) { uint32_t x; std::memcpy(&x,&f,4); return uint16_t(x>>16); }
static float weight(size_t i,size_t j) { return float(int((i*13+j*7)%31)-15)/16; }
static float input(size_t i) { return float(int(i%7)-3)/8; }
static __m512 expand(const uint16_t* p) {
    return _mm512_castsi512_ps(_mm512_slli_epi32(_mm512_cvtepu16_epi32(
        _mm256_loadu_si256(reinterpret_cast<const __m256i*>(p))),16));
}

// Four independent output dot-products; BF16 storage, explicit FP32 arithmetic.
__attribute__((noinline)) void column_gemv(const uint16_t* a,const float* x,float* y,size_t m,size_t n) {
    for(size_t j=0;j<n;j+=4) {
        __m512 s0=_mm512_setzero_ps(),s1=s0,s2=s0,s3=s0;
        for(size_t i=0;i<m;i+=16) {
            const auto v=_mm512_loadu_ps(x+i);
            s0=_mm512_add_ps(s0,_mm512_mul_ps(expand(a+(j+0)*m+i),v));
            s1=_mm512_add_ps(s1,_mm512_mul_ps(expand(a+(j+1)*m+i),v));
            s2=_mm512_add_ps(s2,_mm512_mul_ps(expand(a+(j+2)*m+i),v));
            s3=_mm512_add_ps(s3,_mm512_mul_ps(expand(a+(j+3)*m+i),v));
        }
        y[j]=_mm512_reduce_add_ps(s0);y[j+1]=_mm512_reduce_add_ps(s1);
        y[j+2]=_mm512_reduce_add_ps(s2);y[j+3]=_mm512_reduce_add_ps(s3);
    }
}

// 32 output accumulators stay in registers while streaming the reduction axis.
__attribute__((noinline)) void row_gemv(const uint16_t* a,const float* x,float* y,size_t m,size_t n) {
    for(size_t j=0;j<n;j+=32) {
        __m512 s0=_mm512_setzero_ps(),s1=s0;
        for(size_t i=0;i<m;++i) {
            const auto v=_mm512_set1_ps(x[i]);
            s0=_mm512_add_ps(s0,_mm512_mul_ps(expand(a+i*n+j),v));
            s1=_mm512_add_ps(s1,_mm512_mul_ps(expand(a+i*n+j+16),v));
        }
        _mm512_storeu_ps(y+j,s0);_mm512_storeu_ps(y+j+16,s1);
    }
}

static std::map<std::string,uint64_t> page_evidence(size_t bytes,bool huge) {
    std::ifstream in("/proc/self/smaps");std::string line;bool selected=false;
    std::map<std::string,uint64_t> v{{"Size",0},{"Rss",0},{"AnonHugePages",0},{"Swap",0}};
    unsigned regions=0;
    while(std::getline(in,line)) {
        unsigned long long lo=0,hi=0;
        if(std::sscanf(line.c_str(),"%llx-%llx",&lo,&hi)==2) {
            selected=line.find("[anon:stage537-weights]")!=std::string::npos;
            regions+=selected;continue;
        }
        if(selected)for(auto& kv:v)if(line.rfind(kv.first+":",0)==0) {
            std::istringstream p(line.substr(kv.first.size()+1));uint64_t kib=0;p>>kib;kv.second+=kib*1024;
        }
    }
    if(!regions || v.at("Size")!=bytes || v.at("Rss")<bytes || v.at("Swap"))
        throw std::runtime_error("matrix residency/swap evidence failed");
    if((huge && v.at("AnonHugePages")*100 < bytes*95) || (!huge && v.at("AnonHugePages")))
        throw std::runtime_error("matrix page policy evidence failed");
    return v;
}
static void print_evidence(std::ostream& out,const std::map<std::string,uint64_t>& p) {
    out<<"{";bool first=true;for(const auto& kv:p){if(!first)out<<",";first=false;out<<'"'<<kv.first<<"\":"<<kv.second;}out<<"}";
}

int main(int argc,char** argv) {
    try {
        if(argc!=7)throw std::runtime_error("usage: native_shape M N row|column 4k|thp warm measured");
        const size_t m=std::stoull(argv[1]),n=std::stoull(argv[2]);
        const std::string layout=argv[3],policy=argv[4];
        const unsigned warm=std::stoul(argv[5]),measured=std::stoul(argv[6]);
        if(!m || !n || m%32 || n%32 || m>65536 || n>65536 || !warm || !measured ||
           warm>8 || measured>8 || (layout!="row"&&layout!="column") || (policy!="4k"&&policy!="thp"))
            throw std::runtime_error("invalid bounded dimensions/contract");
        const size_t payload=m*n*2,align=2*1024*1024,bytes=(payload+align-1)/align*align;
        if(bytes>2ULL*1024*1024*1024)throw std::runtime_error("pilot matrix exceeds 2 GiB");
        void* raw=mmap(nullptr,bytes+align,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
        if(raw==MAP_FAILED)throw std::runtime_error("mmap failed");
        const uintptr_t start=reinterpret_cast<uintptr_t>(raw),base=(start+align-1)&~(uintptr_t(align)-1);
        if(base>start)munmap(reinterpret_cast<void*>(start),base-start);
        munmap(reinterpret_cast<void*>(base+bytes),start+bytes+align-(base+bytes));
        auto* a=reinterpret_cast<uint16_t*>(base);const bool huge=policy=="thp";
        if(prctl(PR_SET_VMA,PR_SET_VMA_ANON_NAME,base,bytes,"stage537-weights") ||
           madvise(a,bytes,huge?MADV_HUGEPAGE:MADV_NOHUGEPAGE))
            throw std::runtime_error("local mapping policy/name failed");
        if(layout=="row")for(size_t i=0;i<m;++i)for(size_t j=0;j<n;++j)a[i*n+j]=bf16(weight(i,j));
        else for(size_t j=0;j<n;++j)for(size_t i=0;i<m;++i)a[j*m+i]=bf16(weight(i,j));
        // Touch padding explicitly; the coverage gate does not count untouched zero pages.
        for(size_t i=payload/2;i<bytes/2;++i)a[i]=bf16(1.0f);
        if(huge && madvise(a,bytes,MADV_COLLAPSE))
            throw std::runtime_error("MADV_COLLAPSE failed errno="+std::to_string(errno));
        std::vector<float> x(m),y(n),expected(n);
        for(size_t i=0;i<m;++i)x[i]=input(i);
        // The generator is period-31 in output j: validate all outputs from 31 independent double dots.
        double exact[31]={};for(size_t j=0;j<31;++j)for(size_t i=0;i<m;++i)exact[j]+=double(weight(i,j))*double(x[i]);
        for(size_t j=0;j<n;++j)expected[j]=float(exact[j%31]);
        auto kernel=layout=="row"?row_gemv:column_gemv;
        auto execute=[&](){kernel(a,x.data(),y.data(),m,n);sink=sink+y[0];asm volatile("":::"memory");};
        auto validate=[&](){for(size_t j=0;j<n;++j)if(y[j]!=expected[j])throw std::runtime_error("numerical output mismatch");};
        for(unsigned k=0;k<warm;++k)execute();validate();
        const auto before=page_evidence(bytes,huge);
        PerfWindow window;window.begin();for(unsigned k=0;k<measured;++k)execute();window.end();
        validate();const auto after=page_evidence(bytes,huge);window.save(measured,true);
        std::cout<<"{\"schema\":\"stage537-native-shape-v1\",\"scope\":\"shape-derived GEMV only, custom AVX512 FP32 kernels with BF16 storage\","
            <<"\"M\":"<<m<<",\"N\":"<<n<<",\"layout\":\""<<layout<<"\",\"policy\":\""<<policy
            <<"\",\"warmup\":"<<warm<<",\"measured\":"<<measured<<",\"payload_bytes\":"<<payload
            <<",\"validation\":\"all outputs exact against independent double reference\",\"matrix_before\":";
        print_evidence(std::cout,before);std::cout<<",\"matrix_after\":";print_evidence(std::cout,after);std::cout<<"}\n";
        munmap(a,bytes);return 0;
    } catch(const std::exception& e) {std::cerr<<e.what()<<"\n";return 1;}
}
