#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <unistd.h>

static uint64_t value(uint64_t i) {
    return (i * UINT64_C(0x9e3779b97f4a7c15)) ^ (i >> 7) ^ UINT64_C(0x123456789abcdef0);
}
int main(int argc,char **argv) {
    if(argc!=2)return 2;
    const size_t bytes=128UL*1024*1024, words=bytes/8;
    uint64_t block[8192];
    int fd=open(argv[1],O_RDWR|O_CREAT|O_EXCL,0600);
    if(fd<0){perror("create");return 3;}
    for(size_t i=0;i<words;i+=8192) {
        for(size_t j=0;j<8192;j++)block[j]=value(i+j);
        size_t off=0;
        while(off<sizeof(block)){
            ssize_t n=write(fd,(char*)block+off,sizeof(block)-off);
            if(n<=0){perror("write");return 4;}off+=(size_t)n;
        }
    }
    if(fsync(fd)){perror("fsync");return 5;}
    const uint64_t *p=mmap(NULL,bytes,PROT_READ,MAP_SHARED,fd,0);
    if(p==MAP_FAILED){perror("mmap");return 6;}
    if(madvise((void*)p,bytes,MADV_RANDOM)){perror("madvise");return 7;}
    for(size_t i=0;i<words;i++)if(p[i]!=value(i)){fprintf(stderr,"linear mismatch %zu\n",i);return 8;}
    const size_t pages=bytes/4096;
    for(size_t k=0;k<pages;k++) {
        size_t i=((k*8191)%pages)*512;
        if(p[i]!=value(i)||p[i+511]!=value(i+511)){fprintf(stderr,"strided mismatch %zu\n",i);return 9;}
    }
    struct rusage ru;getrusage(RUSAGE_SELF,&ru);
    printf("{\"file_bytes\":%zu,\"all_words_checked\":%zu,\"strided_pages_checked\":%zu,\"maxrss_kib\":%ld,\"major_faults\":%ld,\"minor_faults\":%ld}\n",bytes,words,pages,ru.ru_maxrss,ru.ru_majflt,ru.ru_minflt);
    munmap((void*)p,bytes);close(fd);return 0;
}
