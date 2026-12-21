#include "src/domains/transcripts/text.hpp"
#include <cctype>
#include <cstdint>

bool valid_utf8(const std::string& text) {
    size_t pos = 0;
    while (pos < text.size()) {
        const auto c = static_cast<unsigned char>(text[pos]);
        const size_t width = c < 0x80 ? 1 : c >= 0xc2 && c <= 0xdf ? 2 :
                             c >= 0xe0 && c <= 0xef ? 3 : c >= 0xf0 && c <= 0xf4 ? 4 : 0;
        if (width == 0 || pos + width > text.size()) return false;
        if (width >= 3) {
            const auto next = static_cast<unsigned char>(text[pos + 1]);
            if ((c == 0xe0 && next < 0xa0) || (c == 0xed && next >= 0xa0) ||
                (c == 0xf0 && next < 0x90) || (c == 0xf4 && next >= 0x90)) return false;
        }
        for (size_t i = 1; i < width; ++i) {
            if ((static_cast<unsigned char>(text[pos + i]) & 0xc0) != 0x80) return false;
        }
        pos += width;
    }
    return true;
}

namespace transcript {
bool ascii_word(char c) {
    return std::isalnum(static_cast<unsigned char>(c)) && static_cast<unsigned char>(c) < 128;
}
}  // namespace transcript
