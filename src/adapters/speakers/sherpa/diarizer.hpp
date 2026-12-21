#pragma once

#include "src/domains/meetings/speaker_diarizer.hpp"

#include <filesystem>
#include <iosfwd>
#include <string>
#include <vector>

std::vector<SpeakerTurn> diarize(PcmView samples,
                                const std::filesystem::path& model_dir,
                                std::string& error, std::string& model_name,
                                const SpeakerProgressSink& progress,
                                bool check_single_speaker = false);

// Call after planning ASR windows from the original turns. Returns changed regions.
size_t refine_diarization(PcmView samples,
                         const std::filesystem::path& model_dir,
                         std::vector<SpeakerTurn>& turns, std::string& error);

// Private offline review protocol. Each 1.5 s mono window produces one embedding.
bool stream_speaker_vectors(const std::filesystem::path& model_dir, size_t count,
                            std::istream& input, std::ostream& output);
