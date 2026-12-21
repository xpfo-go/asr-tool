#pragma once

#include "src/contracts/native/time_range.hpp"
#include "src/contracts/native/types.hpp"
#include <cstdint>

struct SpeechWindow {
    TimeRange audio;
    TimeRange ownership;
};

struct TimedText {
    std::string text;
    double start_ms = 0.0;
    double end_ms = 0.0;
    int segment = 0;
    bool approximate_timing = false;
};

std::vector<SpeechWindow> plan_speech_windows(
    const std::vector<TimeRange>& speech, double duration_ms,
    const std::vector<SpeakerTurn>& turns = {});

bool owns_timestamp(const SpeechWindow& window, double start_ms, double end_ms);

double repetition_ratio(const std::vector<int32_t>& tokens);
int choose_language(const std::vector<float>& probabilities, int previous_language);
bool repair_token_timestamps(std::vector<TimedText>& tokens, double duration_ms);
bool align_token_timestamps(std::vector<TimedText>& tokens,
                            const std::vector<double>& acoustic_times,
                            double segment_end_ms, double duration_ms);
