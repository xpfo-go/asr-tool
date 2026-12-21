#include "src/domains/transcription/speech_detector.hpp"

#include <stdexcept>
#include <cstring>
#include <fstream>
#include <iterator>

int main(int argc, char** argv) {
    for (auto make : {make_whisper_speech_detector, make_onnx_speech_detector}) {
        try {
            auto detector = make("");
            throw std::runtime_error("Missing model was accepted");
        } catch (const std::invalid_argument&) {
        }
    }
    if (argc == 4) {
        std::ifstream audio(argv[3], std::ios::binary);
        if (!audio) throw std::runtime_error("Could not open audio fixture");
        std::vector<char> bytes((std::istreambuf_iterator<char>(audio)), {});
        if (bytes.empty() || bytes.size() % sizeof(float) != 0)
            throw std::runtime_error("Invalid float audio fixture");
        std::vector<float> samples(bytes.size() / sizeof(float));
        std::memcpy(samples.data(), bytes.data(), bytes.size());
        auto whisper = make_whisper_speech_detector(argv[1]);
        auto onnx = make_onnx_speech_detector(argv[2]);
        for (auto* detector : {whisper.get(), onnx.get()}) {
            if (!detector->detect(std::vector<float>(16000, 0.0f), 0.5f).empty())
                throw std::runtime_error("Silence was detected as speech");
            if (detector->detect(samples, 0.5f).empty())
                throw std::runtime_error("Speech was not detected");
            try {
                detector->detect(std::vector<float>(16000, 0.0f), 0.5f, [] { return true; });
                throw std::runtime_error("Cancellation was ignored");
            } catch (const OperationCancelled&) {
            }
        }
    }
}
