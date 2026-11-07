#pragma once
#include <condition_variable>
#include <cstdlib>
#include <deque>
#include <exception>
#include <functional>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace pim::ooo {
inline bool host_flag(const char* name) {
  const char* value = std::getenv(name);
  if (!value || std::string(value) == "1") return true;
  if (std::string(value) == "0") return false;
  throw std::invalid_argument(std::string(name) + " must be 0 or 1");
}

// Host-only producer. A blocked consumer waits in wall time, never advances
// simulated time. Two queued batches + one producer + one consumer batch.
template <typename T> class HostAsync {
 public:
  explicit HostAsync(std::function<std::optional<T>()> source,
                     std::size_t batch_size = 256, std::size_t queue_batches = 2)
      : source_(std::move(source)), batch_size_(batch_size), capacity_(queue_batches) {
    if (!batch_size_ || !capacity_) throw std::invalid_argument("empty host queue");
    worker_ = std::thread([this] { produce(); });
  }
  HostAsync(const HostAsync&) = delete;
  HostAsync& operator=(const HostAsync&) = delete;
  ~HostAsync() {
    { std::lock_guard<std::mutex> lock(mutex_); cancelled_ = true; }
    room_.notify_all(); ready_.notify_all();
    worker_.join();
  }
  std::optional<T> next() {
    if (cursor_ == current_.size()) {
      current_.clear(); cursor_ = 0;
      std::unique_lock<std::mutex> lock(mutex_);
      ready_.wait(lock, [this] { return !batches_.empty() || done_; });
      if (batches_.empty()) {
        if (error_) std::rethrow_exception(error_);
        return std::nullopt;
      }
      current_ = std::move(batches_.front()); batches_.pop_front();
      lock.unlock(); room_.notify_one();
    }
    return std::move(current_[cursor_++]);
  }
 private:
  std::function<std::optional<T>()> source_;
  std::size_t batch_size_, capacity_, cursor_ = 0;
  std::vector<T> current_;
  std::deque<std::vector<T>> batches_;
  std::mutex mutex_;
  std::condition_variable ready_, room_;
  bool cancelled_ = false, done_ = false;
  std::exception_ptr error_;
  std::thread worker_;
  void produce() noexcept {
    try {
      for (;;) {
        {
          std::unique_lock<std::mutex> lock(mutex_);
          room_.wait(lock, [this] { return cancelled_ || batches_.size() < capacity_; });
          if (cancelled_) return;
        }
        std::vector<T> batch; batch.reserve(batch_size_);
        bool ended = false; std::exception_ptr error;
        try {
          for (std::size_t i = 0; i < batch_size_; ++i) {
            auto item = source_();
            if (!item) { ended = true; break; }
            batch.push_back(std::move(*item));
          }
        } catch (...) { ended = true; error = std::current_exception(); }
        {
          std::lock_guard<std::mutex> lock(mutex_);
          if (cancelled_) return;
          if (!batch.empty()) batches_.push_back(std::move(batch));
          // Valid records already read are delivered before a read/parse error.
          if (ended) { done_ = true; error_ = error; }
        }
        ready_.notify_one();
        if (ended) return;
      }
    } catch (...) {
      { std::lock_guard<std::mutex> lock(mutex_); error_ = std::current_exception(); done_ = true; }
      ready_.notify_one();
    }
  }
};
} // namespace pim::ooo
