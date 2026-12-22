#pragma once

#include "src/contracts/native/cancellation.hpp"
#include "src/domains/transcription/speech_detector.hpp"
#include "src/domains/transcription/speech_decoder.hpp"
#include "src/domains/meetings/speaker_diarizer.hpp"
#include "src/contracts/native/types.hpp"
#include <filesystem>
#include <memory>
#include <string>

class Transcriber {
public:
    explicit Transcriber(const std::string& model_path,
                         const std::string& language,
                         const std::string& prompt,
                         DecoderAdapter adapter,
                         bool speakers = true,
                         std::unique_ptr<SpeechDetector> detector = nullptr,
                         std::unique_ptr<SpeechDecoder> decoder = nullptr,
                         std::unique_ptr<SpeakerDiarizer> diarizer = nullptr);
    ~Transcriber();

    TranscriptionResult transcribe(const std::filesystem::path& audio_path,
                                   const CancellationCheck& cancelled = {},
                                   const TranscriptionProgressSink& progress = {},
                                   const std::filesystem::path& scratch_directory = {});
    TranscriptionResult transcribe_samples(const std::vector<float>& samples,
                                           const CancellationCheck& cancelled = {});

    // Realtime callers preload the decoder before admitting audio. File tasks
    // initialize it after preprocessing has released its working buffers.
    bool prepare_decoder();
    asr::inference::Selection device() const;
    bool is_ready() const { return ready_; }
    std::string error_message() const { return error_message_; }

private:
    TranscriptionResult transcribe_impl(const std::vector<float>& live_samples,
                                       const std::filesystem::path* audio_path,
                                       const CancellationCheck& cancelled,
                                       const TranscriptionProgressSink& progress,
                                       const std::filesystem::path& scratch_directory);
    struct Impl;
    std::unique_ptr<Impl> impl_;
    bool ready_ = false;
    std::string error_message_;
};
