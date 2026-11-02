// Output routing only: no instruction, emulation, register or address mutation.
#include <ostream>
#include <streambuf>
#include <fstream>
class SampleBuffer : public std::streambuf {
public:
  std::ofstream selected, full;
  bool keep = true;
  std::streamsize xsputn(const char* s, std::streamsize n) override {
    if (keep) selected.write(s,n);
    if (full.is_open()) full.write(s,n);
    return ((!keep || selected.good()) && (!full.is_open() || full.good())) ? n : 0;
  }
  int overflow(int c) override {
    if (c==traits_type::eof()) return traits_type::not_eof(c);
    const char b=static_cast<char>(c);return xsputn(&b,1)==1 ? c : traits_type::eof();
  }
  int sync() override {selected.flush();if(full.is_open())full.flush();return selected && (!full.is_open()||full) ? 0 : -1;}
};
class SampleOutput : public std::ostream {
  SampleBuffer buffer;
public:
  SampleOutput():std::ostream(&buffer){}
  void open(const char* p) {buffer.selected.open(p);if(!buffer.selected)setstate(std::ios::failbit);}
  void open(const std::string& p) {open(p.c_str());}
  void validation(const std::string& p) {if(!p.empty()){buffer.full.open(p);if(!buffer.full)setstate(std::ios::failbit);}}
  bool has_validation() const {return buffer.full.is_open();}
  void keep(bool b){buffer.keep=b;}
  void close(){flush();buffer.selected.close();if(buffer.full.is_open())buffer.full.close();}
};
