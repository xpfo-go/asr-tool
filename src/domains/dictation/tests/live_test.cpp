#include "src/domains/dictation/live.hpp"
#include "src/domains/correction/review.hpp"
#include "src/contracts/native/types.hpp"
#include "src/domains/transcripts/output.hpp"

#include <chrono>
#include <future>
#include <limits>
#include <sstream>
#include <stdexcept>

namespace {

void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

LiveReviewTask task(uint64_t id, int64_t start, size_t samples, const std::string& text) {
    return {id, 3, start, start + static_cast<int64_t>(samples), text, std::vector<float>(samples, .1f)};
}

void review_confidence_applies_to_every_segment() {
    TranscriptionResult result;
    result.full_text = "review";
    result.segments.resize(2);
    check(!assess_live_review(result).reliable, "failed decode must not replace live speech");
    result.success = true;
    for (auto& segment : result.segments) segment.confidence = 0.65;
    auto review = assess_live_review(result);
    check(review.reliable && review.allow_broad_correction && review.text == result.full_text,
          "exact threshold permits broader review");
    result.segments.back().confidence = 0.649;
    review = assess_live_review(result);
    check(review.reliable && !review.allow_broad_correction, "one weaker segment restricts correction");
    result.segments.back().confidence = 0.9;
    for (const auto reason : {"repetition", "low_asr_confidence"}) {
        result.segments.front().review_reasons = {reason};
        review = assess_live_review(result);
        check(!review.reliable && !review.allow_broad_correction && review.reason == "low_asr_confidence",
              "flagged segments block corrections");
    }
    result.segments.back().confidence.reset();
    review = assess_live_review(result);
    check(!review.reliable && review.reason == "confidence_unavailable", "missing confidence takes precedence");
}

void bounded_queue_keeps_ingestion_moving() {
    std::promise<void> release, started;
    auto gate = release.get_future().share();
    auto ready = started.get_future();
    std::vector<LiveEvent> events;
    std::mutex events_mutex;
    int calls = 0;
    LiveReviewQueue queue([&](const auto&) {
        if (++calls == 1) {
            started.set_value();
            if (gate.wait_for(std::chrono::seconds(3)) != std::future_status::ready)
                throw std::runtime_error("Test review gate timed out");
        }
        return LiveReviewResult{"same", true, {}};
    }, [&](const auto& event) {
        std::lock_guard<std::mutex> lock(events_mutex);
        events.push_back(event);
    });
    check(queue.submit(task(1, 0, 12 * LIVE_SAMPLE_RATE, "same")), "First review must fit");
    check(ready.wait_for(std::chrono::seconds(1)) == std::future_status::ready, "Review must start");
    const auto begin = std::chrono::steady_clock::now();
    check(queue.submit(task(2, 12 * LIVE_SAMPLE_RATE, 8 * LIVE_SAMPLE_RATE, "same")), "Exact budget must fit");
    check(!queue.submit(task(3, 20 * LIVE_SAMPLE_RATE, LIVE_SAMPLE_RATE, "preserve me")), "Overload must decline");
    check(std::chrono::steady_clock::now() - begin < std::chrono::milliseconds(250), "Submission waited for the reviewer");
    check(queue.pending_samples() == LIVE_REVIEW_SAMPLE_LIMIT, "In-flight audio must count toward budget");
    check(events.size() == 1 && events[0].utterance_id == 3 && events[0].kind == LiveEventKind::Final &&
          !events[0].reviewed && events[0].text == "preserve me" && events[0].reason == "review_queue_full",
          "Overload must finalize the identified original, not silently drop it");
    release.set_value();
    queue.finish();
    check(events.size() == 3 && queue.pending_samples() == 0 &&
          queue.peak_pending_samples() == LIVE_REVIEW_SAMPLE_LIMIT, "Finish must drain accepted work");
    queue.finish();
    bool rejected = false;
    try { queue.submit(task(4, 21 * LIVE_SAMPLE_RATE, 1, "late")); }
    catch (const std::logic_error&) { rejected = true; }
    check(rejected, "Closed queue must reject new input");
}

void revisions_preserve_meaning_and_identity() {
    int call = 0;
    std::vector<LiveEvent> events;
    const std::vector<std::string> originals{
        "Compare the cicle distance", "Ship 12 items", "We cannot send this shipment",
        "uncertain original", "failed original"};
    LiveReviewQueue queue([&](const auto&) -> LiveReviewResult {
        switch (++call) {
            case 1: return {"Compare the cycle distance.", true, {}};
            case 2: return {"Ship 13 items", true, {}};
            case 3: return {"We can send this shipment", true, {}};
            case 4: return {"uncertain candidate", false, "low_asr_confidence"};
            default: throw std::runtime_error("Recognizer failed");
        }
    }, [&](const auto& event) { events.push_back(event); });
    for (size_t i = 0; i < originals.size(); ++i) queue.submit(task(i + 1, i * 16000, 16000, originals[i]));
    queue.finish();
    check(events.size() == 6, "One revision plus exactly one final per utterance");
    check(events[0].kind == LiveEventKind::Revision && events[1].kind == LiveEventKind::Final &&
          events[0].utterance_id == 1 && events[1].utterance_id == 1 && events[0].revision == 4 &&
          events[1].revision == 5 && events[1].reviewed && events[1].original_text == originals[0],
          "Correction must replace a stable utterance and retain its original");
    for (size_t i : {size_t(2), size_t(3)}) {
        check(events[i].kind == LiveEventKind::Final && !events[i].reviewed &&
              events[i].reason == "correction_rejected" && events[i].text == originals[i - 1] &&
              !events[i].review_text.empty(), "Protect numbers and negation without discarding the alternative");
    }
    check(!events[4].reviewed && events[4].text == originals[3] && events[4].reason == "low_asr_confidence",
          "Uncertain review cannot replace text");
    check(!events[5].reviewed && events[5].text == originals[4] && events[5].reason == "review_failed",
          "Review exception must retain and finalize the initial text");
}

void streaming_contractions_preserve_negation() {
    const std::string raw = "WE DONT APPROVE THE REPOT";
    const std::string reviewed = "We don’t approve the report.";
    check(correction_is_live_review_safe(raw, reviewed, true), "Restore a matching spoken contraction");
    check(!correction_is_live_review_safe(raw, reviewed), "Require opt-in for apostrophe restoration");
    check(correction_is_live_review_safe(raw, raw, true), "Unchanged bare negatives remain valid");
    check(!correction_is_conservative(raw, reviewed), "Strict review still requires explicit punctuation");
    check(correction_is_live_review_safe("确认 I CANT SEND IT", "确认 I can't send it.", true),
          "Mixed speech may include a contracted negative");
    for (const auto& bad : {"We do approve the report", "They don't approve the report",
                            "We don't reject the report", "We won't approve the report",
                            "We don't approve 5 reports", "We don't approve the report, don't sign"}) {
        check(!correction_is_conservative(raw, bad) && !correction_is_live_review_safe(raw, bad, true),
              "Protect a bare negative, its subject, following word and other facts");
    }
    check(!correction_is_live_review_safe("THE CANT OF THE ROOF", "The can't of the roof", true),
          "An unanchored English noun is not a contraction");
    check(!correction_is_live_review_safe("I WANT THIS REPORT", "I won't this report", true),
          "Do not infer a negation from an arbitrary nt suffix");
    check(!correction_is_live_review_safe("WE WONT SEND THE REPORT", "We will send the report", true),
          "Protect the negative even with no apostrophe");
    check(!correction_is_live_review_safe("WE CANT", "We can't", true),
          "A standalone contraction has no following anchor");
    check(!correction_is_live_review_safe("WE CAN'T SHIP IT", "We cant ship it", true),
          "Never strip a known apostrophe");
    check(!correction_rejection_reason(raw, reviewed).empty(), "File retry rules remain separate");
    for (bool enabled : {false, true}) {
        std::vector<LiveEvent> events;
        LiveReviewQueue queue([&](const auto&) {
            return LiveReviewResult{reviewed, true, "", true, enabled, enabled};
        }, [&](const auto& event) { events.push_back(event); });
        queue.submit(task(1, 0, LIVE_SAMPLE_RATE, raw));
        queue.finish();
        check(events.size() == (enabled ? 2u : 1u) && events.back().kind == LiveEventKind::Final &&
              events.back().original_text == raw && events.back().review_text == reviewed &&
              events.back().text == (enabled ? reviewed : raw) && events.back().reviewed == enabled,
              "An opt-in repair keeps both sources and produces a single final");
    }
}

void partial_reviews_keep_the_disputed_clause() {
    const std::string original = "预算为三万请大家确认然后开始测式";
    const std::string candidate = "预算为五万请大家确认，然后开始测试。";
    const std::string expected = "预算为三万请大家确认然后开始测试。";
    check(partial_audio_review(original, candidate) == expected,
          "A numeric conflict must preserve the entire original clause");
    check(partial_audio_review("不允许更改请大家确认然后开始测式",
                               "允许更改请大家确认，然后开始测试。") ==
          "不允许更改请大家确认然后开始测试。", "Keep the negated clause intact");
    check(partial_audio_review("please send the repot by email then review the budget of 30",
                               "Please send the report by email, then review the budget of 40.") ==
          "Please send the report by email, then review the budget of 30",
          "Match whole English words and retain whitespace at the join");
    check(partial_audio_review(original, "预算为五万请大家确认然后开始测试。").empty(),
          "A shared phrase alone does not imply a clause boundary");
    check(partial_audio_review(original, "预算为五万请大家确认，然后开始测式。").empty(),
          "Do not publish a punctuation-only partial change");
    check(partial_audio_review("三万请大家确认然后大家确认然后开始测式", candidate).empty(),
          "Refuse ambiguous repeated anchors");
    check(partial_audio_review(original, "预算为五万请大家确认，然后开始测试。确认，然后开会。").empty(),
          "Refuse repeated anchors in the reviewer");
    check(partial_audio_review("三万的预算大家确认然后开始测式",
                               "五万的预算大家确认，然后开始完全无关的特别长的讨论内容。").empty(),
          "The replacement must pass its own local edit limit");
    check(partial_audio_review(original, std::string("\xff") + candidate).empty() &&
          partial_audio_review("", candidate).empty() &&
          partial_audio_review(original, std::string(4097, 'a') + candidate).empty(),
          "Invalid, empty or excessive input cannot trigger partial review");

    for (const bool enabled : {false, true}) {
        std::vector<LiveEvent> events;
        LiveReviewQueue queue([&](const auto&) {
            return LiveReviewResult{candidate, true, "", true, enabled};
        }, [&](const auto& event) { events.push_back(event); });
        queue.submit(task(1, 0, LIVE_SAMPLE_RATE, original));
        queue.finish();
        check(events.size() == (enabled ? 2u : 1u) && events.back().kind == LiveEventKind::Final &&
              events.back().original_text == original && events.back().review_text == candidate &&
              events.back().text == (enabled ? expected : original) &&
              events.back().reviewed == enabled, "Only the opted-in reviewer may salvage a clause");
        std::ostringstream out;
        write_live_event(out, events.back());
        check((out.str().find("\"partial_review\":true") != std::string::npos) == enabled,
              "Label partial reviews without changing rejected events");
    }
}

void output_failure_is_not_success() {
    LiveReviewQueue queue([](const auto&) { return LiveReviewResult{"same", true, {}}; },
                          [](const auto&) { throw std::runtime_error("Output failed"); });
    queue.submit(task(1, 0, 100, "same"));
    bool failed = false;
    try { queue.finish(); } catch (const std::runtime_error&) { failed = true; }
    check(failed, "Output failure must reach the caller");
}

void review_deadline_finalizes_originals_before_slow_reviewer_returns() {
    std::promise<void> started, release;
    auto ready = started.get_future();
    auto gate = release.get_future();
    std::vector<LiveEvent> events;
    LiveReviewQueue queue([&](const auto&) {
        started.set_value();
        gate.wait_for(std::chrono::seconds(3));
        return LiveReviewResult{"Compare the cycle distance.", true, {}};
    }, [&](const auto& event) { events.push_back(event); });
    queue.submit(task(1, 0, 100, "Compare the cicle distance"));
    check(ready.wait_for(std::chrono::seconds(1)) == std::future_status::ready, "Review must start");
    queue.submit(task(2, 100, 100, "Keep the next utterance"));
    queue.finish_until(std::chrono::steady_clock::now());
    check(events.size() == 2, "Finals must be available before the stalled review returns");
    for (size_t i = 0; i < events.size(); ++i) {
        check(events[i].utterance_id == i + 1 && events[i].revision == 4 &&
              events[i].kind == LiveEventKind::Final && !events[i].reviewed &&
              events[i].text == events[i].original_text && events[i].reason == "review_deadline",
              "Each fallback must finalize its original exactly once");
    }
    release.set_value();
    queue.finish();
    check(events.size() == 2 && queue.pending_samples() == 0, "Late review cannot alter the finals");
}

void validate_audio_ownership_and_json() {
    LiveReviewQueue queue([](const auto&) { return LiveReviewResult{"same", true, {}}; }, [](const auto&) {});
    auto bad = task(1, 0, 10, "same");
    bad.end_sample = 11;
    bool rejected = false;
    try { queue.submit(bad); } catch (const std::invalid_argument&) { rejected = true; }
    check(rejected, "Inconsistent sample ownership must fail");
    queue.submit(task(1, 0, 10, "same"));
    rejected = false;
    try { queue.submit(task(2, 9, 10, "same")); } catch (const std::invalid_argument&) { rejected = true; }
    check(rejected, "Overlapping ownership must fail");
    queue.finish();
    LiveEvent event{7, 2, LiveEventKind::Final, 0, 16000, "quote\"\n\\", "initial", "candidate",
                    "correction_rejected", false};
    std::ostringstream output;
    write_live_event(output, event);
    const auto json = output.str();
    check(json.find("quote\\\"\\u000a\\\\") != std::string::npos &&
          json.find("\"type\":\"final\"") != std::string::npos &&
          json.find("\"reviewed\":false") != std::string::npos && json.back() == '\n',
          "JSONL must escape content and expose final review state");
    check(json.find("join_previous") == std::string::npos, "ordinary events should omit the join hint");
    event.join_previous = true;
    std::ostringstream joined;
    write_live_event(joined, event);
    check(joined.str().find("\"join_previous\":true") != std::string::npos, "missing display join hint");
    std::ostringstream successful_end;
    write_live_end(successful_end, 32000, 0, 2, LiveRunOutcome::Completed);
    check(successful_end.str() == "{\"type\":\"run_end\",\"received_samples\":32000,\"pending_review_samples\":0,\"utterance_count\":2,\"status\":\"completed\"}\n",
          "A completed live run must report its outcome");
    std::ostringstream failed_end;
    write_live_end(failed_end, 16000, 0, 0, LiveRunOutcome::CaptureFailed);
    check(failed_end.str() == "{\"type\":\"run_end\",\"received_samples\":16000,\"pending_review_samples\":0,\"utterance_count\":0,\"status\":\"failed\",\"error\":\"capture_failed\"}\n",
          "A capture failure must be observable in JSONL");
    for (const auto& item : {std::pair{LiveRunOutcome::TranscriptionFailed, "transcription_failed"},
                             std::pair{LiveRunOutcome::ReviewFailed, "review_failed"}}) {
        std::ostringstream end;
        write_live_end(end, 16000, 0, 1, item.first);
        check(end.str().find(std::string("\"error\":\"") + item.second + "\"") != std::string::npos &&
              end.str().find("\"status\":\"failed\"") != std::string::npos,
              "A live processing failure must expose its type");
    }
    for (double invalid : {std::numeric_limits<double>::quiet_NaN(),
                           std::numeric_limits<double>::infinity(),
                           -std::numeric_limits<double>::infinity()}) {
        event.emitted_seconds = invalid;
        std::ostringstream invalid_output;
        rejected = false;
        try { write_live_event(invalid_output, event); }
        catch (const std::invalid_argument&) { rejected = true; }
        check(rejected && invalid_output.str().empty(), "invalid JSONL must fail before emitting a partial line");
    }
}

}  // namespace

int main() {
    try {
        review_confidence_applies_to_every_segment();
        bounded_queue_keeps_ingestion_moving();
        revisions_preserve_meaning_and_identity();
        streaming_contractions_preserve_negation();
        partial_reviews_keep_the_disputed_clause();
        output_failure_is_not_success();
        review_deadline_finalizes_originals_before_slow_reviewer_returns();
        validate_audio_ownership_and_json();
        return 0;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "%s\n", error.what());
        return 1;
    }
}
