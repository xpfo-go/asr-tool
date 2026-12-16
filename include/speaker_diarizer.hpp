#pragma once

#include "meeting.hpp"

#include <string>
#include <vector>

class SpeakerDiarizer {
public:
    virtual ~SpeakerDiarizer() = default;
    // Times are finite, nonempty intervals within the supplied 16 kHz audio,
    // in milliseconds. Speaker and original_speaker use -1 for unknown.
    // Confidence must be finite. Turns may overlap or be unordered.
    virtual std::vector<SpeakerTurn> analyze(const std::vector<float>& samples,
                                             std::string& warning,
                                             std::string& model_name) = 0;
    // Refinement of nonempty turns must retain at least one valid turn.
    virtual void refine(const std::vector<float>& samples, std::vector<SpeakerTurn>& turns,
                        std::string& warning) = 0;
};
