#include "src/contracts/native/messages.hpp"
#include "src/contracts/native/json_string.hpp"
#include "src/domains/transcripts/output.hpp"

#include "src/domains/dictation/live.hpp"
#include "src/domains/transcripts/assembly.hpp"
#include "src/contracts/native/types.hpp"
#include "src/adapters/platform/temporary_directory.hpp"

#include <cstdio>
#include <cmath>
#include <cctype>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <sstream>
#include <string>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace {

bool valid_time(double milliseconds) {
    return std::isfinite(milliseconds) && milliseconds >= 0 &&
           std::round(milliseconds) < static_cast<double>((std::numeric_limits<int64_t>::max)());
}

bool valid_numbers(const TranscriptionResult& result) {
    if (!std::isfinite(result.duration_seconds) || result.duration_seconds < 0) return false;
    const auto& settings = result.decoding_settings;
    if (!std::isfinite(settings.review_threshold) || !std::isfinite(settings.correction_confidence_gain) ||
        !std::isfinite(settings.vad_threshold)) return false;
    for (const auto& segment : result.segments) {
        if (!valid_time(segment.start_ms) || !valid_time(segment.end_ms) ||
            segment.end_ms < segment.start_ms ||
            (segment.confidence && !std::isfinite(*segment.confidence))) return false;
    }
    for (const auto& turn : result.speaker_turns) {
        if (!valid_time(turn.start_ms) || !valid_time(turn.end_ms) ||
            turn.end_ms < turn.start_ms || !std::isfinite(turn.confidence)) return false;
    }
    for (const auto& correction : result.corrections) {
        if (!valid_time(correction.start_ms) || !valid_time(correction.end_ms) ||
            correction.end_ms < correction.start_ms) return false;
    }
    for (const auto& review : result.decoding_reviews) {
        if (!valid_time(review.start_ms) || !valid_time(review.end_ms) ||
            review.end_ms < review.start_ms ||
            (review.original_score && !std::isfinite(*review.original_score)) ||
            (review.candidate_score && !std::isfinite(*review.candidate_score))) return false;
    }
    return true;
}

void write_vtt_text(std::ostream& output, const std::string& text) {
    for (char character : text) {
        switch (character) {
            case '&': output << "&amp;"; break;
            case '<': output << "&lt;"; break;
            case '>': output << "&gt;"; break;
            case '\r': case '\n': output << ' '; break;
            default: output << character; break;
        }
    }
}

std::string ms_to_srt_time(double ms) {
    int64_t total_ms = static_cast<int64_t>(std::round(ms));
    int64_t hours = total_ms / 3600000;
    int64_t minutes = (total_ms % 3600000) / 60000;
    int64_t seconds = (total_ms % 60000) / 1000;
    int64_t millis = total_ms % 1000;

    char buf[32];
    std::snprintf(buf, sizeof(buf), "%02lld:%02lld:%02lld,%03lld",
                  static_cast<long long>(hours),
                  static_cast<long long>(minutes),
                  static_cast<long long>(seconds),
                  static_cast<long long>(millis));
    return buf;
}

std::string ms_to_vtt_time(double ms) {
    int64_t total_ms = static_cast<int64_t>(std::round(ms));
    int64_t hours = total_ms / 3600000;
    int64_t minutes = (total_ms % 3600000) / 60000;
    int64_t seconds = (total_ms % 60000) / 1000;
    int64_t millis = total_ms % 1000;

    char buf[32];
    std::snprintf(buf, sizeof(buf), "%02lld:%02lld:%02lld.%03lld",
                  static_cast<long long>(hours),
                  static_cast<long long>(minutes),
                  static_cast<long long>(seconds),
                  static_cast<long long>(millis));
    return buf;
}

std::string trim_copy(const std::string& s) {
    std::size_t begin = 0;
    while (begin < s.size() &&
           std::isspace(static_cast<unsigned char>(s[begin])) != 0) {
        ++begin;
    }
    std::size_t end = s.size();
    while (end > begin &&
           std::isspace(static_cast<unsigned char>(s[end - 1])) != 0) {
        --end;
    }
    return s.substr(begin, end - begin);
}

std::string speaker_label(int speaker, bool overlap, bool available) {
    if (!available) {
        return "";
    }
    if (speaker < 0) return overlap ? "[重叠发言] " : "[说话人不确定] ";
    return "[说话人 " + std::to_string(speaker + 1) + "] " + (overlap ? "[重叠发言] " : "");
}

void write_to_stream(std::ostream& os, const TranscriptionResult& result,
                    OutputFormat format) {
    switch (format) {
        case OutputFormat::Text: {
            if (!result.segments.empty()) {
                for (const auto& paragraph : transcript_paragraphs(result.segments)) {
                    if (result.speakers_available)
                        os << '[' << ms_to_vtt_time(paragraph.audio.start_ms) << "] ";
                    os << speaker_label(paragraph.speaker, paragraph.overlap, result.speakers_available)
                       << paragraph.text << '\n';
                }
            } else {
                const std::string text = trim_copy(result.full_text);
                if (!text.empty()) {
                    os << text;
                }
                os << "\n";
            }
            break;
        }

        case OutputFormat::Json: {
            os << std::fixed;
            os << "{\n";
            os << "  \"text\": ";
            write_json_string(os, result.full_text);
            os << ",\n";

            os << "  \"segments\": [\n";
            for (size_t i = 0; i < result.segments.size(); ++i) {
                const auto& seg = result.segments[i];
                os << "    {\n";
                os << "      \"start\": " << std::fixed
                   << std::setprecision(3) << seg.start_ms / 1000.0 << ",\n";
                os << "      \"end\": " << std::fixed
                   << std::setprecision(3) << seg.end_ms / 1000.0 << ",\n";
                os << "      \"text\": ";
                write_json_string(os, seg.text);
                os << ",\n      \"speaker\": ";
                if (seg.speaker < 0) {
                    os << "null";
                } else {
                    write_json_string(os, "speaker_" + std::to_string(seg.speaker + 1));
                }
                os << ",\n      \"overlap\": " << (seg.overlap ? "true" : "false");
                os << ",\n      \"needs_review\": " << (seg.needs_review ? "true" : "false");
                os << ",\n      \"confidence\": ";
                if (seg.confidence) os << std::setprecision(4) << *seg.confidence;
                else os << "null";
                os << ",\n      \"review_reasons\": [";
                for (size_t j = 0; j < seg.review_reasons.size(); ++j) {
                    if (j) os << ", ";
                    write_json_string(os, seg.review_reasons[j]);
                }
                os << "]";
                os << "\n    }";
                if (i + 1 < result.segments.size()) {
                    os << ",";
                }
                os << "\n";
            }
            os << "  ],\n";

            if (!result.source_sha256.empty()) {
                os << "  \"source\": {\"sha256\": ";
                write_json_string(os, result.source_sha256);
                os << "},\n";
            }

            const auto paragraphs = transcript_paragraphs(result.segments);
            os << "  \"paragraphs\": [";
            for (size_t i = 0; i < paragraphs.size(); ++i) {
                const auto& paragraph = paragraphs[i];
                if (i) os << ',';
                os << "\n    {\"id\": " << i
                   << ", \"start_ms\": " << std::llround(paragraph.audio.start_ms)
                   << ", \"end_ms\": " << std::llround(paragraph.audio.end_ms)
                   << ", \"speaker\": ";
                if (paragraph.speaker < 0) os << "null";
                else write_json_string(os, "speaker_" + std::to_string(paragraph.speaker + 1));
                os << ", \"overlap\": " << (paragraph.overlap ? "true" : "false")
                   << ", \"timing\": \"" << (paragraph.approximate_timing ? "approximate" : "estimated")
                   << "\", \"text\": ";
                write_json_string(os, paragraph.text);
                os << '}';
            }
            os << "\n  ],\n";

            os << "  \"language\": ";
            write_json_string(os, result.language);
            os << ",\n  \"model\": ";
            write_json_string(os, result.model_name);
            const auto& settings = result.decoding_settings;
            os << ",\n  \"decoding_settings\": {\"strategy\": ";
            write_json_string(os, settings.strategy);
            os << ", \"threads\": " << settings.threads
               << ", \"retry_beam_size\": " << settings.retry_beam_size
               << ", \"review_threshold\": " << settings.review_threshold
               << ", \"correction_confidence_gain\": " << settings.correction_confidence_gain
               << ", \"vad_threshold\": " << settings.vad_threshold
               << ", \"acoustic_timestamps\": " << (settings.acoustic_timestamps ? "true" : "false")
               << ", \"history_prompt\": " << (settings.history_prompt ? "true" : "false")
               << ", \"speaker_aware_windows\": " << (settings.speaker_aware_windows ? "true" : "false")
               << ", \"local_token_selection\": " << (settings.local_token_selection ? "true" : "false")
               << ", \"volume_normalization\": " << (settings.volume_normalization ? "true" : "false")
               << ", \"requested_language\": ";
            write_json_string(os, settings.requested_language);
            os << ", \"requested_backend\": ";
            write_json_string(os, settings.backend);
            if (!settings.engine.empty()) {
                os << ", \"engine\": ";
                write_json_string(os, settings.engine);
                os << ", \"selected_backend\": ";
                write_json_string(os, settings.selected_backend);
                os << ", \"selection_reason\": ";
                write_json_string(os, settings.selection_reason);
                if (settings.selected_backend != "cpu")
                    os << ", \"gpu_index\": " << settings.device_index;
            }
            os << "}";
            os << ",\n  \"decoding_stats\": {\"windows\": " << result.decoded_windows
               << ", \"retry_windows\": " << result.retried_windows
               << ", \"local_retry_windows\": " << result.local_retry_windows << "}";
            os << ",\n  \"decoding_reviews\": [";
            for (size_t i = 0; i < result.decoding_reviews.size(); ++i) {
                const auto& review = result.decoding_reviews[i];
                if (i) os << ",";
                os << "\n    {\"start\": " << std::setprecision(3) << review.start_ms / 1000.0
                   << ", \"end\": " << review.end_ms / 1000.0 << ", \"original_text\": ";
                write_json_string(os, review.original_text);
                os << ", \"candidate_text\": ";
                write_json_string(os, review.candidate_text);
                os << ", \"original_score\": ";
                if (review.original_score) os << std::setprecision(6) << *review.original_score;
                else os << "null";
                os << ", \"candidate_score\": ";
                if (review.candidate_score) os << std::setprecision(6) << *review.candidate_score;
                else os << "null";
                os << ", \"selected\": " << (review.selected ? "true" : "false")
                   << ", \"rejection_reasons\": [";
                for (size_t j = 0; j < review.rejection_reasons.size(); ++j) {
                    if (j) os << ", ";
                    write_json_string(os, review.rejection_reasons[j]);
                }
                os << "]}";
            }
            os << "\n  ]";
            os << ",\n  \"speakers_available\": " << (result.speakers_available ? "true" : "false");
            os << ",\n  \"speaker_model\": ";
            write_json_string(os, result.speaker_model);
            os << ",\n  \"speaker_turns\": [";
            for (size_t i = 0; i < result.speaker_turns.size(); ++i) {
                const auto& turn = result.speaker_turns[i];
                if (i) os << ",";
                os << "\n    {\"start\": " << std::setprecision(3) << turn.start_ms / 1000.0
                   << ", \"end\": " << turn.end_ms / 1000.0 << ", \"speaker\": ";
                if (turn.speaker < 0) os << "null";
                else write_json_string(os, "speaker_" + std::to_string(turn.speaker + 1));
                os << ", \"confidence\": " << std::setprecision(4) << turn.confidence;
                if (turn.original_speaker >= 0) {
                    os << ", \"original_speaker\": ";
                    write_json_string(os, "speaker_" + std::to_string(turn.original_speaker + 1));
                    os << ", \"attribution_method\": \"local_embedding_review\"";
                }
                os << "}";
            }
            os << "\n  ]";
            os << ",\n  \"warnings\": [";
            for (size_t i = 0; i < result.warnings.size(); ++i) {
                if (i) os << ", ";
                write_json_string(os, result.warnings[i]);
            }
            os << "],\n  \"corrections\": [";
            for (size_t i = 0; i < result.corrections.size(); ++i) {
                const auto& change = result.corrections[i];
                if (i) os << ",";
                os << "\n    {\"start\": " << std::setprecision(2) << change.start_ms / 1000.0
                   << ", \"end\": " << change.end_ms / 1000.0 << ", \"original_text\": ";
                write_json_string(os, change.original_text);
                os << ", \"corrected_text\": ";
                write_json_string(os, change.corrected_text);
                os << ", \"reason\": ";
                write_json_string(os, change.reason);
                os << "}";
            }
            os << "\n  ],\n";
            os << "  \"duration\": " << std::fixed << std::setprecision(3)
               << result.duration_seconds << "\n";
            os << "}\n";
            break;
        }

        case OutputFormat::Srt: {
            for (size_t i = 0; i < result.segments.size(); ++i) {
                const auto& seg = result.segments[i];
                os << (i + 1) << "\n";
                os << ms_to_srt_time(seg.start_ms) << " --> "
                   << ms_to_srt_time(seg.end_ms) << "\n";
                os << speaker_label(seg.speaker, seg.overlap, result.speakers_available) << seg.text << "\n\n";
            }
            break;
        }

        case OutputFormat::Vtt: {
            os << "WEBVTT\n\n";
            for (size_t i = 0; i < result.segments.size(); ++i) {
                const auto& seg = result.segments[i];
                os << ms_to_vtt_time(seg.start_ms) << " --> "
                   << ms_to_vtt_time(seg.end_ms) << "\n";
                write_vtt_text(os, speaker_label(seg.speaker, seg.overlap, result.speakers_available) + seg.text);
                os << "\n\n";
            }
            break;
        }
    }
}

// A successful publication makes all bytes visible at once. An occupied
// directory entry counts as a collision, including a dangling symlink.
bool publish_output(const std::filesystem::path& staged, const std::filesystem::path& target) {
#ifdef _WIN32
    if (MoveFileExW(staged.c_str(), target.c_str(), 0)) return true;
    const auto error = GetLastError();
    if (error == ERROR_FILE_EXISTS || error == ERROR_ALREADY_EXISTS) return false;
    throw std::system_error(error, std::system_category(), "Publish output");
#else
#ifdef __APPLE__
    if (renamex_np(staged.c_str(), target.c_str(), RENAME_EXCL) == 0) return true;
#else
    if (link(staged.c_str(), target.c_str()) == 0) return true;
#endif
    const int error = errno;
    if (error == EEXIST) return false;
    throw std::system_error(error, std::generic_category(), "Publish output");
#endif
}

template<class Writer>
bool save_transcript(const std::filesystem::path& output_path, OutputDestination destination,
                     const CancellationCheck& cancelled, Writer write) {
    try {
        const auto parent = output_path.has_parent_path() ? output_path.parent_path() : std::filesystem::path(".");
        TemporaryDirectory staging(parent);
        const auto staged_path = staging.path() / "transcript";
        std::ofstream file(staged_path);
        if (!file.is_open()) {
            (void)fprintf(stderr, (asr::ui::chinese() ? "[ERROR] 无法写入输出文件: %s\n" : "[ERROR] Cannot write output file: %s\n"),
                           output_path.string().c_str());
            return false;
        }
        write(file);
        if (!file.good()) {
            (void)fprintf(stderr, (asr::ui::chinese() ? "[ERROR] 写入输出文件失败: %s\n" : "[ERROR] Failed to write output file: %s\n"),
                           output_path.string().c_str());
            return false;
        }
        file.close();
        if (!file.good()) {
            (void)fprintf(stderr, (asr::ui::chinese() ? "[ERROR] 关闭输出文件失败: %s\n" : "[ERROR] Failed to close output file: %s\n"),
                           output_path.string().c_str());
            return false;
        }
        auto target = output_path;
        for (size_t number = 2;; ++number) {
            check_cancelled(cancelled);
            if (publish_output(staged_path, target)) break;
            if (destination == OutputDestination::Exact) {
                (void)fprintf(stderr, (asr::ui::chinese() ? "[ERROR] 输出文件已存在: %s\n" : "[ERROR] Output file already exists: %s\n"), target.string().c_str());
                return false;
            }
            auto name = output_path.stem();
            name += "-" + std::to_string(number);
            name += output_path.extension();
            target.replace_filename(name);
        }
        (void)printf((asr::ui::chinese() ? "[DONE] 输出已保存: %s\n" : "[DONE] Saved: %s\n"), target.string().c_str());
        return true;
    } catch (const OperationCancelled&) {
        throw;
    } catch (const std::exception& error) {
        (void)fprintf(stderr, (asr::ui::chinese() ? "[ERROR] 无法保存输出: %s\n" : "[ERROR] Cannot save output: %s\n"), error.what());
        return false;
    } catch (...) {
        (void)fprintf(stderr, "[ERROR] Could not save output; check directory permissions and free space\n");
        return false;
    }
}

}  // anonymous namespace

bool write_output(const TranscriptionResult& result, OutputFormat format,
                  const std::filesystem::path& output_path, OutputDestination destination,
                  const CancellationCheck& cancelled) {
    check_cancelled(cancelled);
    if (!valid_numbers(result)) {
        (void)fprintf(stderr, (asr::ui::chinese() ? "[ERROR] 输出包含无效时间或非有限数值\n" : "[ERROR] Invalid timestamp or non-finite value in transcript\n"));
        return false;
    }
    if (format == OutputFormat::Json) {
        // Validate paragraph times against the duration serialized to consumers.
        std::ostringstream duration;
        duration << std::fixed << std::setprecision(3) << result.duration_seconds;
        const auto duration_ms = std::round(std::stold(duration.str()) * 1000.0L);
        for (const auto& segment : result.segments) {
            if (std::round(segment.end_ms) > duration_ms) {
                (void)fprintf(stderr, "[ERROR] 段落时间超出原录音时长\n");
                return false;
            }
        }
    }
    if (output_path.empty()) {
        // 输出到 stdout
        write_to_stream(std::cout, result, format);
        if (!std::cout.flush()) {
            (void)fprintf(stderr, (asr::ui::chinese() ? "[ERROR] 无法写入 stdout\n" : "[ERROR] Cannot write to stdout\n"));
            return false;
        }
        return true;
    }
    return save_transcript(output_path, destination, cancelled,
                           [&](std::ostream& file) { write_to_stream(file, result, format); });
}

bool write_transcript_json(const std::string& document, const std::filesystem::path& output_path,
                           OutputDestination destination, const CancellationCheck& cancelled) {
    return save_transcript(output_path, destination, cancelled,
                           [&](std::ostream& file) { file << document; });
}

void write_live_end(std::ostream& output, int64_t received_samples, size_t pending_review_samples,
                    uint64_t utterance_count, LiveRunOutcome outcome) {
    const char* error = nullptr;
    switch (outcome) {
        case LiveRunOutcome::Completed: break;
        case LiveRunOutcome::CaptureFailed: error = "capture_failed"; break;
        case LiveRunOutcome::TranscriptionFailed: error = "transcription_failed"; break;
        case LiveRunOutcome::ReviewFailed: error = "review_failed"; break;
    }
    output << "{\"type\":\"run_end\",\"received_samples\":" << received_samples
           << ",\"pending_review_samples\":" << pending_review_samples
           << ",\"utterance_count\":" << utterance_count
           << ",\"status\":\"" << (error ? "failed" : "completed") << "\"";
    if (error) output << ",\"error\":\"" << error << "\"";
    output << "}\n";
}

void write_live_event(std::ostream& output, const LiveEvent& event) {
    if (!std::isfinite(event.emitted_seconds))
        throw std::invalid_argument("Non-finite live event timestamp");
    const char* kind = event.kind == LiveEventKind::Provisional ? "provisional" :
                       event.kind == LiveEventKind::Revision ? "revision" : "final";
    output << "{\"type\":\"" << kind << "\",\"utterance_id\":" << event.utterance_id
           << ",\"revision\":" << event.revision
           << ",\"start\":" << std::fixed << std::setprecision(3)
           << event.start_sample / 16000.0 << ",\"end\":"
           << event.end_sample / 16000.0 << ",\"text\":";
    write_json_string(output, event.text);
    output << ",\"reviewed\":" << (event.reviewed ? "true" : "false");
    if (!event.original_text.empty()) {
        output << ",\"original_text\":";
        write_json_string(output, event.original_text);
    }
    if (!event.review_text.empty()) {
        output << ",\"review_text\":";
        write_json_string(output, event.review_text);
        if (event.reviewed && event.text != event.review_text) output << ",\"partial_review\":true";
    }
    if (!event.reason.empty()) {
        output << ",\"reason\":";
        write_json_string(output, event.reason);
    }
    if (event.emitted_seconds >= 0) output << ",\"emitted_seconds\":" << std::setprecision(6) << event.emitted_seconds;
    if (event.received_samples >= 0) output << ",\"received_samples\":" << event.received_samples;
    if (event.join_previous) output << ",\"join_previous\":true";
    output << "}\n";
}
