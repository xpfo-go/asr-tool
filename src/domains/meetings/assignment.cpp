#include "src/domains/meetings/assignment.hpp"
#include "src/contracts/native/time_range.hpp"
#include <algorithm>
#include <map>
#include <cmath>

void normalize_speakers(std::vector<SpeakerTurn>& turns) {
    std::stable_sort(turns.begin(), turns.end(), [](const auto& a, const auto& b) {
        return a.start_ms < b.start_ms;
    });
    std::map<int, int> labels;
    std::map<int, double> durations;
    for (const auto& turn : turns) {
        if (turn.speaker >= 0 && (turn.confidence == -2.0 || turn.confidence >= 0.0)) {
            durations[turn.speaker] += turn.end_ms - turn.start_ms;
        }
    }
    for (auto& turn : turns) {
        if (turn.speaker < 0 || durations[turn.speaker] < 2000.0) {
            turn.speaker = -1;
            continue;
        }
        const auto entry = labels.emplace(turn.speaker, static_cast<int>(labels.size()));
        turn.speaker = entry.first->second;
    }
}

SpeakerAssignment assign_speaker(double start_ms, double end_ms,
                                 const std::vector<SpeakerTurn>& turns) {
    SpeakerAssignment assignment;
    std::map<int, std::vector<TimeRange>> intervals;
    const double duration = end_ms - start_ms;
    if (duration <= 0.0) {
        return assignment;
    }
    std::vector<const SpeakerTurn*> active;
    for (const auto& turn : turns) {
        if (turn.start_ms >= end_ms) {
            break;
        }
        if (turn.end_ms <= start_ms) {
            continue;
        }
        for (const auto* other : active) {
            if ((other->speaker != turn.speaker || turn.speaker < 0) &&
                std::min({other->end_ms, turn.end_ms, end_ms}) >
                    std::max({other->start_ms, turn.start_ms, start_ms})) {
                assignment.overlap = true;
            }
        }
        active.push_back(&turn);
        // Negative silhouette values indicate an ambiguous cluster assignment.
        if (turn.speaker < 0 || (turn.confidence != -2.0 && turn.confidence < 0.0)) {
            continue;
        }
        intervals[turn.speaker].push_back({std::max(start_ms, turn.start_ms),
                                           std::min(end_ms, turn.end_ms)});
    }
    if (assignment.overlap) {
        return assignment;
    }
    // DTW gives token starts: the interval to the next token may include a
    // brief pause. Bridge only gaps bounded by the same supported speaker.
    for (size_t i = 1; i < turns.size(); ++i) {
        const auto& left = turns[i - 1];
        const auto& right = turns[i];
        if (left.speaker < 0 || left.speaker != right.speaker ||
            (left.confidence < 0.0 && left.confidence != -2.0) ||
            (right.confidence < 0.0 && right.confidence != -2.0) ||
            left.end_ms >= right.start_ms || right.start_ms - left.end_ms > 500.0 ||
            left.end_ms <= start_ms || right.start_ms >= end_ms) continue;
        const bool contested = std::any_of(turns.begin(), turns.end(), [&](const auto& turn) {
            return turn.start_ms < right.start_ms && turn.end_ms > left.end_ms &&
                   (turn.speaker != left.speaker || (turn.confidence < 0.0 && turn.confidence != -2.0));
        });
        if (!contested) intervals[left.speaker].push_back({left.end_ms, right.start_ms});
    }
    double best = 0.0;
    double second = 0.0;
    for (auto& item : intervals) {
        std::sort(item.second.begin(), item.second.end(), [](const auto& a, const auto& b) {
            return a.start_ms < b.start_ms;
        });
        double covered = 0.0;
        double previous_end = start_ms;
        for (const auto& interval : item.second) {
            covered += std::max(0.0, interval.end_ms - std::max(previous_end, interval.start_ms));
            previous_end = std::max(previous_end, interval.end_ms);
        }
        if (covered > best) {
            second = best;
            best = covered;
            assignment.speaker = item.first;
        } else {
            second = std::max(second, covered);
        }
    }
    if (best < duration * 0.6 || second > duration * 0.2) {
        assignment.speaker = -1;
    }
    return assignment;
}
