#pragma once

#include "speaker_diarizer.hpp"

#include <filesystem>
#include <string>
#include <vector>

std::vector<SpeakerTurn> diarize(PcmView samples,
                                const std::filesystem::path& model_dir,
                                std::string& error, std::string& model_name,
                                const SpeakerProgressSink& progress);

// Call after planning ASR windows from the original turns. Returns changed regions.
size_t refine_diarization(PcmView samples,
                         const std::filesystem::path& model_dir,
                         std::vector<SpeakerTurn>& turns, std::string& error);
