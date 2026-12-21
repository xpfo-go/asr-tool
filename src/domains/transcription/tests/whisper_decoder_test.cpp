#include "src/adapters/recognition/whisper/whisper_decoder.hpp"

#include <whisper.h>

#include <stdexcept>
#include <string>
#include <type_traits>

int main() {
    whisper_decoder::PromptContext context{"earlier speech", "special terms"};
    if (context.history != "earlier speech" || context.terms != "special terms")
        throw std::runtime_error("Prompt context must preserve text separately");
    static_assert(std::is_same_v<decltype(whisper_decoder::DecodeResult{}.confident_language), std::string>,
                  "Language evidence must use a portable language code");
    for (int id = 0; id <= whisper_lang_max_id(); ++id) {
        const char* code = whisper_lang_str(id);
        if (!code || whisper_lang_id(code) != id)
            throw std::runtime_error("Whisper language code does not round-trip");
    }
    whisper_decoder::Decoder decoder("", Backend::CPU, false);
    if (decoder.is_ready()) throw std::runtime_error("Missing model must not initialize");
}
