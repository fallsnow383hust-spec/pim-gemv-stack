#pragma once
#include <array>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <lzma.h>
#include <stdexcept>
#include <string>

namespace pim::ooo {
// Host input only. Independent open positions preserve the runner's header
// probe followed by its full reader; no architectural event is changed.
class XzLines {
  struct Decoder {
    lzma_stream value = LZMA_STREAM_INIT;
    Decoder() {
      const auto rc = lzma_stream_decoder(&value, 128ULL * 1024 * 1024, LZMA_CONCATENATED);
      if (rc != LZMA_OK) { lzma_end(&value); throw std::runtime_error("XZ decoder initialization failed"); }
    }
    ~Decoder() { lzma_end(&value); }
  } decoder_;
  std::ifstream file_;
  std::array<uint8_t, 65536> input_{}, output_{};
  size_t pos_ = 0, end_ = 0;
  bool input_eof_ = false, finished_ = false;
  bool fill() {
    if (finished_) return false;
    auto& s = decoder_.value;
    s.next_out = output_.data(); s.avail_out = output_.size();
    while (s.avail_out == output_.size() && !finished_) {
      if (s.avail_in == 0 && !input_eof_) {
        file_.read(reinterpret_cast<char*>(input_.data()), input_.size());
        if (file_.bad()) throw std::runtime_error("XZ input read failed");
        s.next_in = input_.data(); s.avail_in = static_cast<size_t>(file_.gcount());
        input_eof_ = file_.eof();
      }
      const auto rc = lzma_code(&s, input_eof_ ? LZMA_FINISH : LZMA_RUN);
      if (rc == LZMA_STREAM_END) finished_ = true;
      else if (rc != LZMA_OK) throw std::runtime_error("XZ integrity/decompression failure: " + std::to_string(rc));
    }
    pos_ = 0; end_ = output_.size() - s.avail_out;
    return end_ != 0;
  }
 public:
  explicit XzLines(const std::string& path) : file_(path, std::ios::binary) {
    if (!file_) throw std::runtime_error("cannot open XZ trace");
  }
  XzLines(const XzLines&) = delete;
  XzLines& operator=(const XzLines&) = delete;
  bool getline(std::string& line) {
    line.clear();
    for (;;) {
      if (pos_ == end_ && !fill()) return !line.empty();
      const auto* begin = output_.data() + pos_;
      const auto* nl = static_cast<const uint8_t*>(std::memchr(begin, '\n', end_ - pos_));
      const size_t count = nl ? static_cast<size_t>(nl - begin) : end_ - pos_;
      if (std::memchr(begin, '\0', count)) throw std::runtime_error("NUL byte in XZ JSONL trace");
      line.append(reinterpret_cast<const char*>(begin), count); pos_ += count;
      if (nl) { ++pos_; return true; }
    }
  }
};
}
