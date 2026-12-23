#include "src/domains/transcripts/assembly.hpp"
#include "src/domains/transcripts/text.hpp"
#include "src/domains/meetings/assignment.hpp"
#include <algorithm>
#include <cctype>
#include <cmath>

namespace {
bool needs_space(const std::string& left, const std::string& right) {
    if (!transcript::ascii_word(right.front())) return false;
    if (transcript::ascii_word(left.back())) return true;
    if (left.back() == '!' || left.back() == '?') return true;
    if (left.back() != '.' || left.size() < 2) return false;
    // A period may split a decimal, a domain name or an initialism.
    const auto before = static_cast<unsigned char>(left[left.size() - 2]);
    const auto after = static_cast<unsigned char>(right.front());
    if (std::isdigit(before) && std::isdigit(after)) return false;
    if (right.size() > 1 && right[1] == '.' && std::isalpha(before)) return false;
    return std::isupper(after) || std::isdigit(after);
}
}

std::vector<TranscriptParagraph> transcript_paragraphs(const std::vector<Segment>& segments) {
    std::vector<TranscriptParagraph> paragraphs;
    for (const auto& segment : segments) {
        if (std::all_of(segment.text.begin(), segment.text.end(),
                        [](unsigned char c) { return std::isspace(c); })) continue;

        const auto& reasons = segment.review_reasons;
        const bool approximate = std::find(reasons.begin(), reasons.end(), "timing_approximate") != reasons.end();
        if (!paragraphs.empty()) {
            auto& previous = paragraphs.back();
            if (previous.speaker == segment.speaker && previous.overlap == segment.overlap &&
                segment.start_ms >= previous.audio.end_ms && segment.start_ms - previous.audio.end_ms <= 1500 &&
                segment.end_ms - previous.audio.start_ms <= 30000) {
                if (needs_space(previous.text, segment.text)) previous.text += ' ';
                previous.text += segment.text;
                previous.audio.end_ms = segment.end_ms;
                previous.approximate_timing |= approximate;
                continue;
            }
        }
        paragraphs.push_back({{segment.start_ms, segment.end_ms}, segment.text, segment.speaker,
                              segment.overlap, approximate});
    }
    for (auto& paragraph : paragraphs) {
        const auto is_text = [](unsigned char c) { return !std::isspace(c); };
        const auto first = std::find_if(paragraph.text.begin(), paragraph.text.end(), is_text);
        const auto last = std::find_if(paragraph.text.rbegin(), paragraph.text.rend(), is_text).base();
        paragraph.text = std::string(first, last);
    }
    return paragraphs;
}

void append_decoded_window(TranscriptionResult& result, const std::vector<TimedText>& input_tokens,
                           const SpeechWindow& window, const std::vector<SpeakerTurn>& turns,
                           std::optional<double> confidence, const std::vector<std::string>& review_reasons) {
    std::vector<TimedText> tokens;
    tokens.reserve(input_tokens.size());
    for (const auto& token : input_tokens) {
        if (!token.text.empty()) tokens.push_back(token);
    }
    std::vector<bool> group_utterance(tokens.size(), false);
    std::vector<SpeakerAssignment> utterance_speakers(tokens.size());
    for (size_t begin = 0; begin < tokens.size();) {
        size_t finish = begin + 1;
        while (finish < tokens.size() && tokens[finish].segment == tokens[begin].segment) ++finish;
        if (std::any_of(tokens.begin() + begin, tokens.begin() + finish,
                        [](const auto& token) { return token.approximate_timing; })) {
            const double a = tokens[begin].start_ms + window.audio.start_ms;
            const double b = tokens[finish - 1].end_ms + window.audio.start_ms;
            auto speaker = assign_speaker(a, b, turns);
            const int proposed = speaker.speaker;
            for (const auto& turn : turns) {
                if (turn.start_ms >= b) break;
                if (turn.end_ms > a && (turn.speaker != proposed ||
                    (turn.confidence < 0 && turn.confidence != -2.0))) speaker.speaker = -1;
            }
            std::fill(group_utterance.begin() + begin, group_utterance.begin() + finish, true);
            std::fill(utterance_speakers.begin() + begin, utterance_speakers.begin() + finish, speaker);
        }
        begin = finish;
    }
    std::string text;
    double start = 0.0;
    double end = 0.0;
    int last_segment = -1;
    bool first = true;
    bool approximate = false;
    for (size_t i = 0; i < tokens.size(); ++i) {
        const auto& token = tokens[i];
        if (text.empty()) start = token.start_ms + window.audio.start_ms;
        text += token.text;
        approximate = approximate || token.approximate_timing;
        end = std::max(end, token.end_ms + window.audio.start_ms);
        // Estimated token positions cannot locate a speaker change within an utterance.
        if (group_utterance[i] && i + 1 < tokens.size() &&
            tokens[i + 1].segment == token.segment) continue;
        // BPE may split a UTF-8 character or an English word across tokens.
        if (!valid_utf8(text)) continue;
        if (i + 1 < tokens.size() && tokens[i + 1].segment == token.segment &&
            !tokens[i + 1].text.empty() && transcript::ascii_word(text.back()) &&
            transcript::ascii_word(tokens[i + 1].text.front())) continue;
        if (owns_timestamp(window, start, end) ||
            (start == end && end == window.ownership.end_ms)) {
            start = std::max(start, window.ownership.start_ms);
            end = std::min(end, window.ownership.end_ms);
            if (!result.segments.empty() && start < result.segments.back().end_ms) {
                start = result.segments.back().end_ms;
            }
            if (end <= start && i + 1 < tokens.size()) {
                // Keep words with imprecise token timestamps attached to the next timed unit.
                continue;
            }
            if (end > start) {
                const auto speaker = group_utterance[i] ? utterance_speakers[i]
                                                       : assign_speaker(start, end, turns);
                auto reasons = review_reasons;
                if (!confidence && std::find(reasons.begin(), reasons.end(), "confidence_unavailable") == reasons.end())
                    reasons.push_back("confidence_unavailable");
                if (approximate) reasons.push_back("timing_approximate");
                if (speaker.overlap) reasons.push_back("overlap");
                else if (!turns.empty() && speaker.speaker < 0) reasons.push_back("speaker_uncertain");
                if (!first && last_segment == token.segment &&
                    result.segments.back().speaker == speaker.speaker &&
                    result.segments.back().overlap == speaker.overlap &&
                    result.segments.back().review_reasons == reasons) {
                    auto& segment = result.segments.back();
                    segment.text += text;
                    segment.end_ms = end;
                } else {
                    result.segments.push_back({text, start, end, speaker.speaker, speaker.overlap,
                                               !reasons.empty(), confidence, reasons});
                }
                result.full_text += text;
                first = false;
                last_segment = token.segment;
            } else if (!result.segments.empty()) {
                result.segments.back().text += text;
                result.segments.back().needs_review = true;
                auto& reasons = result.segments.back().review_reasons;
                if (std::find(reasons.begin(), reasons.end(), "timing_approximate") == reasons.end()) {
                    reasons.push_back("timing_approximate");
                }
                result.full_text += text;
            }
        }
        text.clear();
        approximate = false;
        end = 0.0;
    }
}
