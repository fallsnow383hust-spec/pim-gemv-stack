"""Add observation outside the ROI; retain the exact Stage537 arithmetic kernels."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PARENT=ROOT.parent/'stage537-scale-pilot-v1'

def main():
    original=(PARENT/'native_shape.cpp').read_text()
    expected='2250e9bc237aea1f07744dc54af99ddd5113c2dc9a78b1003357224b7d710d75'
    assert hashlib.sha256((PARENT/'native_shape.cpp').read_bytes()).hexdigest()==expected
    source=original.replace('#include <vector>','#include <vector>\n#include <sched.h>')
    extra=r'''
static std::map<std::string,uint64_t> placement(uintptr_t base,size_t bytes) {
    std::ifstream input("/proc/self/numa_maps");std::string line;
    std::map<std::string,uint64_t> out;
    while(std::getline(input,line)) {
        std::istringstream words(line);std::string start,token;words>>start;
        const auto addr=std::stoull(start,nullptr,16);
        if(addr<base || addr>=base+bytes)continue;
        ++out["regions"];
        while(words>>token) {
            const auto eq=token.find('=');if(eq==std::string::npos)continue;
            const auto key=token.substr(0,eq);
            if(key.size()>1 && key[0]=='N' && key.find_first_not_of("0123456789",1)==std::string::npos)
                out[key]+=std::stoull(token.substr(eq+1));
        }
    }
    if(!out["regions"])throw std::runtime_error("matrix NUMA observation missing");
    return out;
}
static uint64_t observed_khz() {
    std::ifstream f("/sys/devices/system/cpu/cpu2/cpufreq/scaling_cur_freq");uint64_t v=0;f>>v;return v;
}
'''
    source=source.replace('int main(int argc,char** argv) {',extra+'\nint main(int argc,char** argv) {')
    source=source.replace('const auto before=page_evidence(bytes,huge);',
       'const auto before=page_evidence(bytes,huge);const auto numa_before=placement(base,bytes);\n'
       '        const auto khz_before=observed_khz();const auto cpu_before=sched_getcpu();')
    source=source.replace('validate();const auto after=page_evidence(bytes,huge);window.save(measured,true);',
       'const auto cpu_after=sched_getcpu();const auto khz_after=observed_khz();\n'
       '        validate();const auto after=page_evidence(bytes,huge);const auto numa_after=placement(base,bytes);window.save(measured,true);')
    source=source.replace('print_evidence(std::cout,after);std::cout<<"}\\n";',
       'print_evidence(std::cout,after);std::cout<<",\\"numa_before\\":";print_evidence(std::cout,numa_before);\n'
       '        std::cout<<",\\"numa_after\\":";print_evidence(std::cout,numa_after);\n'
       '        std::cout<<",\\"cpu_before\\":"<<cpu_before<<",\\"cpu_after\\":"<<cpu_after\n'
       '                 <<",\\"khz_before\\":"<<khz_before<<",\\"khz_after\\":"<<khz_after<<"}\\n";')
    assert 'numa_before' in source and source!=original
    a=original[original.index('// Four independent'):original.index('static std::map')]
    b=source[source.index('// Four independent'):source.index('static std::map')]
    assert a==b
    (ROOT/'native_shape.cpp').write_text(source,newline='\n')
    (ROOT/'native-source.json').write_text(json.dumps({'parent_sha256':expected,
        'generated_sha256':hashlib.sha256(source.encode()).hexdigest(),'kernel_source_unchanged':True,
        'instrumentation':'NUMA placement and instantaneous CPU frequency outside ROI only'},indent=2)+'\n')
if __name__=='__main__':main()
