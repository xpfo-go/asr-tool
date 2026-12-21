#include "src/domains/transcription/windows.hpp"
#include <algorithm>
#include <cmath>
#include <set>

double repetition_ratio(const std::vector<int32_t>& tokens) {
    std::set<std::vector<int32_t>> ngrams;
    size_t repeated = 0;
    for (size_t i = 0; i + 4 <= tokens.size(); ++i) {
        if (!ngrams.insert({tokens.begin() + i, tokens.begin() + i + 4}).second) ++repeated;
    }
    return tokens.empty() ? 0.0 : static_cast<double>(repeated) / tokens.size();
}

int choose_language(const std::vector<float>& probabilities, int previous_language) {
    if (probabilities.empty()) return -1;
    const auto best = std::max_element(probabilities.begin(), probabilities.end());
    const int detected = static_cast<int>(best - probabilities.begin());
    if (previous_language >= 0 && previous_language < static_cast<int>(probabilities.size())) {
        const float previous = probabilities[previous_language];
        // Use continuity only when the audio itself still supports the previous language.
        if (*best < .75f && previous >= .15f && *best < previous * 4.0f) {
            return previous_language;
        }
    }
    return detected;
}

std::vector<SpeechWindow> plan_speech_windows(
    const std::vector<TimeRange>& speech, double duration_ms,
    const std::vector<SpeakerTurn>& turns) {
    std::vector<TimeRange> ranges;
    for (const auto& span : speech) {
        if (!std::isfinite(span.start_ms) || !std::isfinite(span.end_ms)) {
            continue;
        }
        const TimeRange clipped{std::clamp(span.start_ms, 0.0, duration_ms),
                                std::clamp(span.end_ms, 0.0, duration_ms)};
        if (clipped.end_ms > clipped.start_ms) {
            ranges.push_back(clipped);
        }
    }
    std::sort(ranges.begin(), ranges.end(), [](const auto& a, const auto& b) {
        return a.start_ms < b.start_ms;
    });
    // Multiple VAD passes can overlap or contain one another. Only gaps in their
    // union are real pause candidates for splitting an ASR window.
    std::vector<TimeRange> combined;
    for (const auto& range : ranges) {
        if (!combined.empty() && range.start_ms <= combined.back().end_ms) {
            combined.back().end_ms = std::max(combined.back().end_ms, range.end_ms);
        } else {
            combined.push_back(range);
        }
    }
    ranges = std::move(combined);
    std::vector<TimeRange> groups;
    for (const auto& span : ranges) {
        if (!groups.empty() && span.start_ms - groups.back().end_ms <= 4000.0) {
            groups.back().end_ms = std::max(groups.back().end_ms, span.end_ms);
        } else {
            groups.push_back(span);
        }
    }

    std::vector<double> speaker_boundaries;
    for (size_t i = 1; i < turns.size(); ++i) {
        const auto& previous = turns[i - 1];
        const auto& next = turns[i];
        if (previous.speaker < 0 || next.speaker < 0 || previous.speaker == next.speaker ||
            previous.confidence < 0.2 || next.confidence < 0.2 ||
            previous.end_ms - previous.start_ms < 1500.0 ||
            next.end_ms - next.start_ms < 1500.0 ||
            next.start_ms < previous.end_ms || next.start_ms - previous.end_ms > 1000.0) continue;
        const double boundary = (previous.end_ms + next.start_ms) / 2.0;
        if (std::none_of(turns.begin(), turns.end(), [boundary](const auto& turn) {
                return turn.start_ms < boundary && turn.end_ms > boundary;
            })) speaker_boundaries.push_back(boundary);
    }

    std::vector<SpeechWindow> windows;
    for (const auto& group : groups) {
        double begin = group.start_ms;
        while (begin < group.end_ms) {
            double end = std::min(begin + 26000.0, group.end_ms);
            // Keep enough context for ASR, but prefer a clean change of speaker.
            const auto boundary = std::lower_bound(speaker_boundaries.begin(), speaker_boundaries.end(),
                                                   begin + 6000.0);
            if (boundary != speaker_boundaries.end() && *boundary <= end &&
                group.end_ms - *boundary >= 3000.0) end = *boundary;
            if (end < group.end_ms) {
                // Prefer a real pause near the boundary; keep continuous speech intact.
                for (size_t i = 1; i < ranges.size(); ++i) {
                    const double pause = (ranges[i - 1].end_ms + ranges[i].start_ms) / 2.0;
                    if (ranges[i].start_ms > ranges[i - 1].end_ms &&
                        pause >= begin + 18000.0 && pause <= end) {
                        end = pause;
                    }
                }
            }
            windows.push_back({{begin, end}, {begin, end}});
            begin = end;
        }
    }
    return windows;
}

bool owns_timestamp(const SpeechWindow& window, double start_ms, double end_ms) {
    const double midpoint = (start_ms + end_ms) / 2.0;
    return midpoint >= window.ownership.start_ms && midpoint < window.ownership.end_ms;
}

bool align_token_timestamps(std::vector<TimedText>& tokens,
                            const std::vector<double>& acoustic_times,
                            double segment_end_ms, double duration_ms) {
    if (tokens.empty() || tokens.size() != acoustic_times.size() ||
        !std::isfinite(segment_end_ms) || !std::isfinite(duration_ms) ||
        !std::all_of(acoustic_times.begin(), acoustic_times.end(),
                     [duration_ms](double time) { return std::isfinite(time) &&
                         time >= 0.0 && time < duration_ms; }) ||
        !std::is_sorted(acoustic_times.begin(), acoustic_times.end())) {
        for (auto& token : tokens) token.approximate_timing = true;
        return false;
    }
    std::vector<TimedText> aligned;
    // Tokens sharing one acoustic frame (including split UTF-8) stay together.
    for (size_t a = 0; a < tokens.size();) {
        size_t b = a + 1;
        std::string text = tokens[a].text;
        while (b < tokens.size() && acoustic_times[b] == acoustic_times[a]) {
            text += tokens[b++].text;
        }
        const double end = b < tokens.size() ? acoustic_times[b]
            : std::min(duration_ms, std::max(segment_end_ms, acoustic_times[a] + 20.0));
        aligned.push_back({text, acoustic_times[a], end, tokens[a].segment});
        a = b;
    }
    tokens = std::move(aligned);
    return true;
}

bool repair_token_timestamps(std::vector<TimedText>& tokens, double duration_ms) {
    bool repaired = false;
    double previous_end = 0.0;
    for (size_t begin = 0; begin < tokens.size();) {
        size_t end = begin + 1;
        while (end < tokens.size() && tokens[end].segment == tokens[begin].segment) ++end;
        double start_ms = std::clamp(tokens[begin].start_ms, 0.0, duration_ms);
        double end_ms = std::clamp(tokens[end - 1].end_ms, start_ms, duration_ms);
        bool invalid = start_ms < previous_end;
        double last = previous_end;
        for (size_t i = begin; i < end; ++i) {
            invalid = invalid || !std::isfinite(tokens[i].start_ms) ||
                      !std::isfinite(tokens[i].end_ms) || tokens[i].start_ms < last ||
                      tokens[i].end_ms <= tokens[i].start_ms || tokens[i].end_ms > duration_ms;
            last = tokens[i].end_ms;
        }
        if (invalid) {
            repaired = true;
            start_ms = std::max(previous_end, std::isfinite(start_ms) ? start_ms : previous_end);
            if (!std::isfinite(end_ms) || end_ms <= start_ms) {
                start_ms = previous_end;
                end_ms = end < tokens.size() && std::isfinite(tokens[end].start_ms)
                    ? std::clamp(tokens[end].start_ms, start_ms, duration_ms) : duration_ms;
            }
            std::vector<size_t> weights;
            size_t total = 0;
            for (size_t i = begin; i < end; ++i) {
                size_t weight = 0;
                for (unsigned char c : tokens[i].text) weight += (c & 0xc0) != 0x80;
                weights.push_back(std::max<size_t>(1, weight));
                total += weights.back();
            }
            size_t consumed = 0;
            for (size_t i = begin; i < end; ++i) {
                tokens[i].approximate_timing = true;
                tokens[i].start_ms = start_ms + (end_ms - start_ms) * consumed / total;
                consumed += weights[i - begin];
                tokens[i].end_ms = start_ms + (end_ms - start_ms) * consumed / total;
            }
        }
        previous_end = tokens[end - 1].end_ms;
        begin = end;
    }
    return repaired;
}
