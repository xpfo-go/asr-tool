#pragma once

#include "src/domains/transcription/windows.hpp"

struct TranscriptParagraph {
    TimeRange audio;
    std::string text;
    int speaker;
    bool overlap;
    bool approximate_timing;
};

std::vector<TranscriptParagraph> transcript_paragraphs(const std::vector<Segment>& segments);

void append_decoded_window(TranscriptionResult& result, const std::vector<TimedText>& tokens,
                           const SpeechWindow& window, const std::vector<SpeakerTurn>& turns,
                           std::optional<double> confidence, const std::vector<std::string>& review_reasons);
