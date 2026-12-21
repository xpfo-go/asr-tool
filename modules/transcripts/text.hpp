#pragma once

#include <string>

bool valid_utf8(const std::string& text);

namespace transcript {
bool ascii_word(char c);
}
