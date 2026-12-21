#pragma once

#include "src/contracts/native/types.hpp"
#include "src/contracts/native/pcm_view.hpp"

#include <cstddef>
#include <functional>
#include <string>
#include <vector>

using SpeakerProgressSink = std::function<void(std::size_t completed, std::size_t total)>;

class SpeakerDiarizer {
public:
    virtual ~SpeakerDiarizer() = default;
    // Times are finite, nonempty intervals within the supplied 16 kHz audio,
    // in milliseconds. Speaker and original_speaker use -1 for unknown.
    // Confidence must be finite. Turns may overlap or be unordered.
    // Adapters with progress call the optional sink synchronously from analyze.
    virtual std::vector<SpeakerTurn> analyze(PcmView samples,
                                             std::string& warning,
                                             std::string& model_name,
                                             const SpeakerProgressSink& progress) = 0;
    // Refinement of nonempty turns must retain at least one valid turn.
    virtual void refine(PcmView samples, std::vector<SpeakerTurn>& turns,
                        std::string& warning) = 0;
};
