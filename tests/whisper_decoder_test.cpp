#include "whisper_decoder.hpp"

#include <stdexcept>

int main() {
    whisper_decoder::Decoder decoder("", Backend::CPU, false);
    if (decoder.is_ready()) throw std::runtime_error("Missing model must not initialize");
}
