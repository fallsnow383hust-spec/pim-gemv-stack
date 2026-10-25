#include "runner.h"
#include "stage511_metrics.h"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <unistd.h>
#include <zlib.h>
#include <lzma.h>

namespace pim::ooo {
namespace {
struct TempTrace {
  char path[64] = ".pim-wide-test-XXXXXX";
  TempTrace() { const int fd = mkstemp(path); if (fd < 0) throw std::runtime_error("mkstemp"); close(fd); }
  ~TempTrace() { std::remove(path); }
};
struct TempGzip {
  std::string path;
  explicit TempGzip(const char* source) : path(std::string(source) + ".gz") {}
  ~TempGzip() { std::remove(path.c_str()); }
};
void check(bool value, const char* message) { if (!value) throw std::runtime_error(message); }
void compress_trace(const char* source, const std::string& destination) {
  std::ifstream input(source, std::ios::binary);
  check(input.good(), "compression test input");
  gzFile output = gzopen(destination.c_str(), "wb1");
  check(output != nullptr, "compression test output");
  std::array<char, 65536> block{};
  while (input.read(block.data(), block.size()) || input.gcount()) {
    const auto count = static_cast<unsigned>(input.gcount());
    if (gzwrite(output, block.data(), count) != static_cast<int>(count)) {
      gzclose(output); throw std::runtime_error("compression test write failed");
    }
  }
  const int status = gzclose(output);
  check(!input.bad() && status == Z_OK, "compression test close/read failed");
}
void compress_xz(const char* source, const std::string& destination) {
  std::ifstream input(source, std::ios::binary);
  const std::string bytes((std::istreambuf_iterator<char>(input)), std::istreambuf_iterator<char>());
  std::vector<uint8_t> output(lzma_stream_buffer_bound(bytes.size())); size_t pos = 0;
  check(lzma_easy_buffer_encode(3, LZMA_CHECK_CRC64, nullptr,
      reinterpret_cast<const uint8_t*>(bytes.data()), bytes.size(), output.data(), &pos, output.size()) == LZMA_OK, "XZ test compression");
  std::ofstream file(destination, std::ios::binary); file.write(reinterpret_cast<const char*>(output.data()), pos);
  check(file.good(), "XZ test output");
}
json cpu_event(u64 seq) {
  return {{"event", "CPU_INSTR"}, {"event_seq", seq}, {"pc", 0x400000}, {"asid", 1},
    {"cpu_opcode", "VMOVUPS"}, {"source_registers", json::array()}, {"destination_registers", {60}},
    {"address_source_registers", {100}}, {"memory_accesses", {{{"va", 0x1ff0}, {"bytes", 64}, {"write", false}}}}};
}
void write_trace(const char* path, u64 boundary, const std::vector<json>& events, bool large_map = false,
                 json windows = json::array()) {
  std::ofstream out(path);
  out << json{{"event", "TRACE_HEADER"}, {"schema", "pim-mixed-trace-v10"},
    {"measurement_begin_event_seq", boundary}, {"decode_windows", windows}}.dump() << '\n';
  json mapping = {{"event", "VM_MAP"}, {"asid", 1}, {"segments", {{{"page_size", 4096}, {"length", 8192},
    {"va_base", 4096}, {"pa_base", 0x100000000ULL}}}}};
  if (large_map) mapping["uninterpreted_padding"] = std::string(200000, 'x');
  out << mapping.dump() << '\n';
  for (const auto& event : events) out << event.dump() << '\n';
}
}
int wide_trace_self_test() {
  unsigned failed = 0;
  const auto test = [&](const char* name, auto body) {
    try { body(); std::cout << "PASS\t" << name << '\n'; }
    catch (const std::exception& e) { ++failed; std::cout << "FAIL\t" << name << '\t' << e.what() << '\n'; }
  };
  const auto windows = [] {
    return json::array({{{"decode_index", 0}, {"phase", "warmup"}, {"begin_event_seq", 0}, {"end_event_seq", 1}},
      {{"decode_index", 1}, {"phase", "measured"}, {"begin_event_seq", 1}, {"end_event_seq", 3}},
      {{"decode_index", 2}, {"phase", "measured"}, {"begin_event_seq", 3}, {"end_event_seq", 4}}});
  };
  test("decode_prefix_equals_materialized_complete_window_and_drains", [&] {
    TempTrace long_trace, short_trace;
    write_trace(long_trace.path, 1, {cpu_event(0), cpu_event(1), cpu_event(2), cpu_event(3)}, false, windows());
    json prefix = windows(); prefix.erase(prefix.end() - 1);
    write_trace(short_trace.path, 1, {cpu_event(0), cpu_event(1), cpu_event(2)}, false, prefix);
    auto bounded = simulate_trace(long_trace.path, {}, {}, {}, {}, false, 1000000, 1);
    auto materialized = simulate_trace(short_trace.path, {}, {}, {}, {}, false);
    check(bounded.summary["retired"] == 3 && bounded.summary["measurement"]["retired"] == 2, "prefix/drain counts");
    bounded.summary.erase("host_decode_prefix");
    check(serialize(bounded) == serialize(materialized), "bounded source changes model events");
  });
  test("decode_prefix_typed_async_matches_sync_and_gzip", [&] {
    TempTrace trace; TempGzip compressed(trace.path);
    write_trace(trace.path, 1, {cpu_event(0), cpu_event(1), cpu_event(2), cpu_event(3)}, true, windows());
    compress_trace(trace.path, compressed.path);
    const char* async_env = std::getenv("PIM_HOST_ASYNC_TRACE"); const std::string saved_async = async_env ? async_env : "";
    const char* typed_env = std::getenv("PIM_HOST_TYPED_TRACE"); const std::string saved_typed = typed_env ? typed_env : "";
    setenv("PIM_HOST_ASYNC_TRACE", "0", 1); setenv("PIM_HOST_TYPED_TRACE", "0", 1);
    const auto sync = simulate_trace(trace.path, {}, {}, {}, {}, false, 1000000, 1);
    setenv("PIM_HOST_ASYNC_TRACE", "1", 1); setenv("PIM_HOST_TYPED_TRACE", "0", 1);
    const auto json_async = simulate_trace(compressed.path, {}, {}, {}, {}, false, 1000000, 1);
    setenv("PIM_HOST_TYPED_TRACE", "1", 1);
    const auto typed = simulate_trace(compressed.path, {}, {}, {}, {}, false, 1000000, 1);
    if (saved_async.empty()) unsetenv("PIM_HOST_ASYNC_TRACE"); else setenv("PIM_HOST_ASYNC_TRACE", saved_async.c_str(), 1);
    if (saved_typed.empty()) unsetenv("PIM_HOST_TYPED_TRACE"); else setenv("PIM_HOST_TYPED_TRACE", saved_typed.c_str(), 1);
    check(serialize(sync) == serialize(json_async) && serialize(sync) == serialize(typed), "host prefix async differs");
  });
  test("decode_prefix_unavailable_tokens_rejected", [&] {
    TempTrace trace; write_trace(trace.path, 1, {cpu_event(0), cpu_event(1), cpu_event(2), cpu_event(3)}, false, windows());
    bool rejected = false; try { simulate_trace(trace.path, {}, {}, {}, {}, true, 1000000, 3); }
    catch (const std::exception&) { rejected = true; }
    check(rejected, "unavailable windows accepted");
  });
  test("decode_prefix_premature_EOF_rejected", [&] {
    TempTrace trace; write_trace(trace.path, 1, {cpu_event(0), cpu_event(1)}, false, windows());
    bool rejected = false; try { simulate_trace(trace.path, {}, {}, {}, {}, true, 1000000, 1); }
    catch (const std::exception&) { rejected = true; }
    check(rejected, "partial decode accepted");
  });
  test("decode_prefix_missing_metadata_rejected", [] {
    TempTrace trace; write_trace(trace.path, 1, {cpu_event(0), cpu_event(1)});
    bool rejected = false; try { simulate_trace(trace.path, {}, {}, {}, {}, true, 1000000, 1); }
    catch (const std::exception&) { rejected = true; }
    check(rejected, "absent windows accepted");
  });
  test("decode_prefix_invalid_window_order_rejected", [&] {
    TempTrace trace; auto w = windows(); w[1]["decode_index"] = 9;
    write_trace(trace.path, 1, {cpu_event(0), cpu_event(1), cpu_event(2), cpu_event(3)}, false, w);
    bool rejected = false; try { simulate_trace(trace.path, {}, {}, {}, {}, true, 1000000, 1); }
    catch (const std::exception&) { rejected = true; }
    check(rejected, "noncontiguous windows accepted");
  });
  test("v10_measurement_keeps_warm_tlb_and_cache", [] {
    TempTrace trace;
    write_trace(trace.path, 1, {cpu_event(0), cpu_event(1)});
    MemoryConfig memory; memory.enabled = true;
    auto run = simulate_trace(trace.path, {}, {}, {}, memory, false);
    const auto& measured = run.summary.at("measurement");
    check(measured["warmup_instructions"] == 1 && measured["instructions"] == 1, "measurement instruction partition");
    check(measured["mmu"]["walks"] == 0 && run.summary["mmu"]["walks"].get<unsigned>() > 0, "warm TLB was reset");
    check(measured["translation"]["cpu"]["l1_dtlb_hits"] == 2, "wide crossing-page operands lost");
    check(measured["memory_hierarchy"]["l1d"]["data_hits"] == 2, "warm cache was reset");
    check(run.records[1]->addresses.size() == 2 && run.records[1]->data_accesses.size() == 2, "CPU bytes truncated");
    unsigned bytes = 0; for (const auto& a : run.records[1]->data_accesses) bytes += a.bytes;
    check(bytes == 64, "cross-page load byte conservation");
  });
  test("v10_missing_cpu_width_rejected", [] {
    TempTrace trace; auto event = cpu_event(0); event["memory_accesses"][0].erase("bytes");
    write_trace(trace.path, 0, {event}); bool rejected = false;
    try { simulate_trace(trace.path); } catch (const std::exception&) { rejected = true; }
    check(rejected, "missing width silently accepted");
  });
  test("v10_more_than_two_destinations_not_truncated", [] {
    TempTrace trace; auto event = cpu_event(0);
    event["destination_registers"] = {60, 61, 62, 63, 64, 65, 66, 67, 68};
    write_trace(trace.path, 0, {event});
    auto run = simulate_trace(trace.path, {}, {}, {}, {}, false);
    check(run.records[0]->physical_destinations.size() == 9, "TILECFG destination registers truncated");
  });
  test("v10_invalid_measurement_boundary_rejected", [] {
    TempTrace trace; write_trace(trace.path, 2, {cpu_event(0)}); bool rejected = false;
    try { simulate_trace(trace.path); } catch (const std::exception&) { rejected = true; }
    check(rejected, "incomplete warmup accepted");
  });
  test("v10_gzip_streaming_matches_plain_with_large_VM_MAP", [] {
    TempTrace trace; TempGzip compressed(trace.path);
    write_trace(trace.path, 1, {cpu_event(0), cpu_event(1)}, true);
    compress_trace(trace.path, compressed.path);
    const auto plain = simulate_trace(trace.path, {}, {}, {}, {}, false);
    const auto zipped = simulate_trace(compressed.path, {}, {}, {}, {}, false);
    check(serialize(plain) == serialize(zipped), "compressed trace changed replay or truncated a long VM_MAP line");
  });
  test("v10_truncated_gzip_fails_closed", [] {
    TempTrace trace; TempGzip compressed(trace.path);
    write_trace(trace.path, 0, {cpu_event(0)});
    compress_trace(trace.path, compressed.path);
    std::ifstream input(compressed.path, std::ios::binary | std::ios::ate);
    const auto size = input.tellg(); input.close();
    check(size > 8 && truncate(compressed.path.c_str(), static_cast<off_t>(size) - 8) == 0, "test gzip truncation failed");
    bool rejected = false;
    try { simulate_trace(compressed.path); } catch (const std::exception&) { rejected = true; }
    check(rejected, "gzip with missing CRC/footer was accepted");
  });
  test("v10_xz_matches_plain_large_VM_MAP_and_reopens", [] {
    TempTrace trace; TempGzip zipped(trace.path); zipped.path = std::string(trace.path) + ".xz";
    write_trace(trace.path, 1, {cpu_event(0), cpu_event(1)}, true); compress_xz(trace.path, zipped.path);
    const auto expected = serialize(simulate_trace(trace.path, {}, {}, {}, {}, false));
    check(expected == serialize(simulate_trace(zipped.path, {}, {}, {}, {}, false)), "XZ changes trace semantics");
    check(expected == serialize(simulate_trace(zipped.path, {}, {}, {}, {}, false)), "XZ reader cannot reopen");
  });
  test("v10_truncated_and_corrupt_xz_fail_closed", [] {
    TempTrace trace; TempGzip zipped(trace.path); zipped.path = std::string(trace.path) + ".xz";
    write_trace(trace.path, 0, {cpu_event(0)}); compress_xz(trace.path, zipped.path);
    std::ifstream input(zipped.path, std::ios::binary | std::ios::ate); const auto size = input.tellg(); input.close();
    check(size > 12 && truncate(zipped.path.c_str(), static_cast<off_t>(size) - 12) == 0, "XZ truncate setup");
    bool rejected = false; try { simulate_trace(zipped.path); } catch (const std::exception&) { rejected = true; }
    check(rejected, "truncated XZ accepted");
    compress_xz(trace.path, zipped.path);
    std::fstream corrupt(zipped.path, std::ios::in | std::ios::out | std::ios::binary);
    corrupt.seekg(20); char byte; corrupt.get(byte); corrupt.seekp(20); corrupt.put(byte ^ 0x5a); corrupt.close();
    rejected = false; try { simulate_trace(zipped.path); } catch (const std::exception&) { rejected = true; }
    check(rejected, "corrupt XZ accepted");
  });
  test("exact_latency_matches_sort_and_window_subtraction", [] {
    ExactLatency histogram, warm;
    std::vector<u64> values;
    for (u64 i = 0; i < 10003; ++i) {
      const u64 value = i % 37 == 0 ? 1000000 : (i * i + 7 * i) % 331;
      histogram.push_back(value); values.push_back(value);
      if (i == 1000) warm = histogram;
    }
    const auto verify = [](std::vector<u64> sorted, const ExactLatency& h) {
      std::sort(sorted.begin(), sorted.end());
      for (unsigned percent : {1, 50, 95, 99, 100})
        check(h.percentile(percent) == sorted[(percent * sorted.size() + 99) / 100 - 1], "histogram quantile changed");
      check(h.count == sorted.size(), "histogram count changed");
      check(h.sum == std::accumulate(sorted.begin(), sorted.end(), u64{0}), "histogram sum changed");
    };
    verify(values, histogram);
    verify(std::vector<u64>(values.begin() + 1001, values.end()), histogram.after(warm));
    check(histogram.after(histogram).count == 0 && ExactLatency{}.percentile(95) == 0, "empty histogram");
    bool rejected = false;
    try { warm.after(histogram); } catch (const std::exception&) { rejected = true; }
    check(rejected, "negative histogram delta accepted");
  });
  test("prefetch_measured_trigger_cohort_and_warm_carry", [] {
    mmu::PrefetchAudit warm, measured, unused;
    warm.instruction = 10; warm.outcome = "timely"; warm.first_use = 150;
    measured.instruction = 11; measured.outcome = "late"; measured.trigger_pim = true;
    measured.target_known_pim_page = true; measured.first_use_same_pim_instruction = true;
    measured.first_use_other_pim_instruction = true; measured.source = "pc_stride";
    measured.generated = 100; measured.issued = 102; measured.demand_arrived = 103; measured.first_use = 110;
    unused = measured; unused.instruction = 12; unused.outcome = "resident"; unused.first_use = NEVER;
    const auto cohort = stage511::prefetch_cohort({warm, measured, unused}, 10, 100);
    check(cohort["audited"] == 2 && cohort["issued"] == 2, "warmup contaminated denominator");
    check(cohort["outcomes"]["timely"] == 0 && cohort["outcomes"]["late"] == 1, "warmup outcome contaminated numerator");
    check(cohort["warmup_trigger_first_used_during_measurement"]["timely"] == 1, "lost warm carry");
    check(cohort["useful_by_consumer"]["same_pim_instruction"]["late"] == 1 &&
          cohort["useful_by_consumer"]["other_pim_instruction"]["late"] == 1, "consumer overlap lost");
    check(cohort["useful_translation_accuracy"] == 0.5 && cohort["timeliness_among_useful"] == 0.0, "accuracy denominators");
    check(cohort["late_remaining_cycles"]["sum"] == 7, "remaining delay");
  });
  test("v10_no_prefetch_measured_counters_are_zero", [] {
    TempTrace trace; write_trace(trace.path, 1, {cpu_event(0), cpu_event(1)});
    const auto run = simulate_trace(trace.path);
    const auto& m = run.summary.at("measurement");
    check(m["prefetch"]["issued"] == 0 && m["prefetch"]["event_counters"]["candidates"] == 0, "baseline generated prefetch");
    check(m["prefetch"]["useful_translation_accuracy"].is_null(), "zero denominator not null");
    check(m["translation_requests"] == m["translation_responses"], "translation delta mismatch");
    check(m["data_requests"] == m["data_responses"], "data delta mismatch");
  });
  std::cout << "WIDE_SUMMARY\t15\t" << failed << '\n';
  return failed ? 1 : 0;
}
}
