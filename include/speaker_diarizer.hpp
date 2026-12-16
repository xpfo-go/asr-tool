#pragma once

#include "meeting.hpp"

#include <string>
#include <vector>

class SpeakerDiarizer {
public:
    virtual ~SpeakerDiarizer() = default;
    virtual std::vector<SpeakerTurn> analyze(const std::vector<float>& samples,
                                             std::string& warning,
                                             std::string& model_name) = 0;
    virtual void refine(const std::vector<float>& samples, std::vector<SpeakerTurn>& turns,
                        std::string& warning) = 0;
};
