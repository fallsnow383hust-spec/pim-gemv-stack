#pragma once
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <poll.h>
#include <stdexcept>
#include <string>
#include <sys/resource.h>
#include <unistd.h>

inline uint64_t xeon_wall_us() {
    return std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}

class PerfWindow {
    int control = -1, acknowledgement = -1;
    uint64_t start_us = 0, elapsed_us = 0;
    bool active = false, completed = false;
    struct rusage before{}, after{};
    std::string prefix;

    void command(const char* value) {
        if (control < 0) return;
        const std::string text(value);
        if (write(control, text.data(), text.size()) != ssize_t(text.size()))
            throw std::runtime_error("perf control write failed");
        std::string reply;
        for (unsigned bytes = 0; bytes < 32; ++bytes) {
            struct pollfd pfd{acknowledgement, POLLIN, 0};
            if (poll(&pfd, 1, 5000) != 1 || !(pfd.revents & POLLIN))
                throw std::runtime_error("perf acknowledgement timeout");
            char c;
            if (read(acknowledgement, &c, 1) != 1)
                throw std::runtime_error("perf acknowledgement closed");
            // perf writes sizeof("ack\n"), including a trailing NUL on Linux.
            // Accept either line- or NUL-terminated acknowledgement and skip
            // the previous acknowledgement's trailing delimiter.
            if (c == '\n' || c == '\0') {
                if (reply.empty()) continue;
                break;
            }
            reply += c;
        }
        if (reply != "ack") throw std::runtime_error("invalid perf acknowledgement");
    }
    void snapshot(const char* suffix) {
        if (prefix.empty()) return;
        std::ifstream in("/proc/self/smaps_rollup");
        std::ofstream out(prefix + suffix);
        // Skip the first line, which contains virtual addresses.
        std::string line;
        std::getline(in, line);
        while (std::getline(in, line)) out << line << '\n';
        if (!in.eof() || !out) throw std::runtime_error("smaps snapshot failed");
    }
public:
    PerfWindow() {
        const char* c = std::getenv("LLM_PERF_CTL_FD");
        const char* a = std::getenv("LLM_PERF_ACK_FD");
        if (bool(c) != bool(a)) throw std::runtime_error("incomplete perf control descriptors");
        if (c) {
            control = std::stoi(c);
            acknowledgement = std::stoi(a);
            if (control < 0 || acknowledgement < 0)
                throw std::runtime_error("invalid perf control descriptors");
        }
        const char* p = std::getenv("LLM_RUN_PREFIX");
        if (p) prefix = p;
    }
    void begin() {
        if (active || completed) throw std::runtime_error("duplicate ROI begin");
        snapshot(".smaps-before.txt");
#ifdef LLM_PAIRED_BOUNDARY_WARM
        // Exercise the complete disabled control/ACK path before the fault
        // baseline. This never enables PMU events or adds a measured token.
        command("disable\n");
        (void)xeon_wall_us();
        struct rusage scratch{};
        getrusage(RUSAGE_SELF, &scratch);
#endif
        getrusage(RUSAGE_SELF, &before);
        command("enable\n");
        start_us = xeon_wall_us();
        active = true;
    }
    void end() {
        if (!active) throw std::runtime_error("ROI end without begin");
        elapsed_us = xeon_wall_us() - start_us;
        command("disable\n");
        active = false;
        getrusage(RUSAGE_SELF, &after);
        completed = true;
        snapshot(".smaps-after.txt");
    }
    void save(unsigned units, bool scientific_iterations = false) {
        if (!completed || active || !units) throw std::runtime_error("incomplete measured ROI");
        if (prefix.empty()) return;
        std::ofstream out(prefix + ".roi.json");
        out << "{\"schema\":\"" << (scientific_iterations ? "xeon-scientific-perf-roi-v1" : "xeon-perf-roi-v1")
            << "\",\"completed\":true,"
            << "\"perf_controlled\":" << (control >= 0 ? "true" : "false")
            << (scientific_iterations ? ",\"measured_iterations\":" : ",\"measured_tokens\":") << units
            << ",\"wall_us\":" << elapsed_us
            << ",\"minor_faults\":" << after.ru_minflt-before.ru_minflt
            << ",\"major_faults\":" << after.ru_majflt-before.ru_majflt
            << ",\"voluntary_context_switches\":" << after.ru_nvcsw-before.ru_nvcsw
            << ",\"involuntary_context_switches\":" << after.ru_nivcsw-before.ru_nivcsw
            << ",\"max_rss_kib\":" << after.ru_maxrss << "}\n";
        if (!out) throw std::runtime_error("ROI report failed");
    }
};
