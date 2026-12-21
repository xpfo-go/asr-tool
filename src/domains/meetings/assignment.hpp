#pragma once

#include "src/contracts/native/types.hpp"

struct SpeakerAssignment {
    int speaker = -1;
    bool overlap = false;
};

void normalize_speakers(std::vector<SpeakerTurn>& turns);
SpeakerAssignment assign_speaker(double start_ms, double end_ms,
                                 const std::vector<SpeakerTurn>& turns);
