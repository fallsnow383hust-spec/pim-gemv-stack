// Zig 0.14 WASI libc++ has no exception unwinder. Abort on the first throw.
// The native build keeps its ordinary C++ exceptions.
#if defined(__wasi__)
#include <cstddef>
#include <cstdio>
#include <cstdlib>

namespace {
[[noreturn]] void unsupported_exception()
{
  std::fputs("A C++ exception occurred in the WASI fixture.\n", stderr);
  std::abort();
}
}

extern "C" {
void* __cxa_allocate_exception(std::size_t) noexcept { unsupported_exception(); }
[[noreturn]] void __cxa_throw(void*, void*, void (*)(void*)) { unsupported_exception(); }
}
#endif
