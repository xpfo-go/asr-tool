#pragma once

#include <ostream>
#include <string>

inline void write_json_string(std::ostream& os, const std::string& text) {
    os << '"';
    for (unsigned char c : text) {
        if (c == '"' || c == '\\') {
            os << '\\' << c;
        } else if (c < 0x20) {
            const char* hex = "0123456789abcdef";
            os << "\\u00" << hex[c >> 4] << hex[c & 15];
        } else {
            os << c;
        }
    }
    os << '"';
}
