#include "src/domains/dictation/live.hpp"

#include "src/domains/correction/review.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>
#include <utility>

namespace {

LiveEvent final_event(const LiveReviewTask& task, const std::string& reason) {
    return {task.utterance_id, task.revision + 1, LiveEventKind::Final,
            task.start_sample, task.end_sample, task.text, task.text, {}, reason, false,
            -1, -1, task.join_previous};
}

}  // namespace

LiveReviewQueue::LiveReviewQueue(Reviewer reviewer, Sink sink)
    : reviewer_(std::move(reviewer)), sink_(std::move(sink)) {
    if (!reviewer_ || !sink_) throw std::invalid_argument("Missing live reviewer or event sink");
    worker_ = std::thread(&LiveReviewQueue::work, this);
}

LiveReviewQueue::~LiveReviewQueue() {
    try { finish(); } catch (...) { }
}

void LiveReviewQueue::rethrow_failure() const {
    if (failure_) std::rethrow_exception(failure_);
}

bool LiveReviewQueue::submit(LiveReviewTask task) {
    if (task.utterance_id == 0 || task.start_sample < 0 || task.end_sample <= task.start_sample ||
        static_cast<uint64_t>(task.end_sample - task.start_sample) != task.audio.size() ||
        task.revision > std::numeric_limits<uint32_t>::max() - 2) {
        throw std::invalid_argument("Invalid live review task");
    }
    {
        std::lock_guard<std::mutex> lock(mutex_);
        rethrow_failure();
        if (finishing_) throw std::logic_error("Live review input is already closed");
        if (task.utterance_id <= last_id_ || task.start_sample < last_end_) {
            throw std::invalid_argument("Live utterances must have increasing IDs and non-overlapping audio");
        }
        if (task.audio.size() <= LIVE_REVIEW_SAMPLE_LIMIT - pending_samples_) {
            pending_.push_back(std::move(task));
            const auto& queued = pending_.back();
            last_id_ = queued.utterance_id;
            last_end_ = queued.end_sample;
            pending_samples_ += queued.audio.size();
            peak_pending_samples_ = std::max(peak_pending_samples_, pending_samples_);
            changed_.notify_one();
            return true;
        }
        last_id_ = task.utterance_id;
        last_end_ = task.end_sample;
    }
    emit(final_event(task, "review_queue_full"));
    return false;
}

void LiveReviewQueue::emit(const LiveEvent& event) {
    std::lock_guard<std::mutex> lock(sink_mutex_);
    sink_(event);
}

void LiveReviewQueue::work() {
    try {
        for (;;) {
            std::shared_ptr<const LiveReviewTask> active;
            {
                std::unique_lock<std::mutex> lock(mutex_);
                changed_.wait(lock, [&] { return finishing_ || !pending_.empty(); });
                if (pending_.empty() || (deadline_ && std::chrono::steady_clock::now() >= *deadline_)) return;
                active_ = std::make_shared<LiveReviewTask>(std::move(pending_.front()));
                active = active_;
                pending_.pop_front();
            }
            const auto& task = *active;
            LiveReviewResult result;
            try {
                result = reviewer_(task.audio);
            } catch (...) {
                result.reason = "review_failed";
            }
            auto event = final_event(task, result.reason.empty() ? "review_uncertain" : result.reason);
            event.review_text = result.text;
            if (result.reliable) {
                const bool safe = correction_is_conservative(task.text, result.text) ||
                                  (result.allow_broad_correction &&
                                   correction_is_live_review_safe(task.text, result.text,
                                                                  result.allow_contraction_repair));
                auto partial = !safe && result.allow_broad_correction && result.allow_partial_review
                    ? partial_audio_review(task.text, result.text) : std::string{};
                if (safe || !partial.empty()) {
                    event.text = safe ? result.text : std::move(partial);
                    event.reviewed = true;
                    event.reason = "local_audio_review";
                } else {
                    event.reason = "correction_rejected";
                }
            }
            std::lock_guard<std::mutex> output_lock(sink_mutex_);
            {
                std::lock_guard<std::mutex> lock(mutex_);
                if (!active_) return;
                if (deadline_ && std::chrono::steady_clock::now() >= *deadline_)
                    event = final_event(task, "review_deadline");
            }
            if (event.text != task.text) {
                event.join_previous = false;
                event.kind = LiveEventKind::Revision;
                sink_(event);
                ++event.revision;
                event.kind = LiveEventKind::Final;
            }
            sink_(event);
            {
                std::lock_guard<std::mutex> lock(mutex_);
                active_.reset();
                pending_samples_ -= task.audio.size();
            }
            changed_.notify_all();
        }
    } catch (...) {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            failure_ = std::current_exception();
            finishing_ = true;
            active_.reset();
            pending_.clear();
            pending_samples_ = 0;
        }
        changed_.notify_all();
    }
}

void LiveReviewQueue::finish() {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        finishing_ = true;
    }
    changed_.notify_one();
    if (worker_.joinable()) worker_.join();
    std::lock_guard<std::mutex> lock(mutex_);
    rethrow_failure();
}

void LiveReviewQueue::finish_until(std::chrono::steady_clock::time_point deadline) {
    {
        std::unique_lock<std::mutex> lock(mutex_);
        finishing_ = true;
        deadline_ = deadline;
        changed_.notify_all();
        if (changed_.wait_until(lock, deadline, [&] { return pending_samples_ == 0 || failure_; })) {
            rethrow_failure();
            return;
        }
    }

    // Use the same lock order as worker publication to decide which side owns
    // the final. The worker can keep reading its private audio until it returns.
    std::lock_guard<std::mutex> output_lock(sink_mutex_);
    std::shared_ptr<const LiveReviewTask> active;
    std::deque<LiveReviewTask> pending;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        rethrow_failure();
        active = std::move(active_);
        pending.swap(pending_);
        pending_samples_ = 0;
    }
    if (active) sink_(final_event(*active, "review_deadline"));
    for (const auto& task : pending) sink_(final_event(task, "review_deadline"));
}

size_t LiveReviewQueue::pending_samples() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return pending_samples_;
}

size_t LiveReviewQueue::peak_pending_samples() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return peak_pending_samples_;
}
