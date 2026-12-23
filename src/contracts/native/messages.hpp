#pragma once

#include <cstdlib>
#include <initializer_list>

namespace asr::ui {

// Speech language is selected independently with -l.
inline bool chinese() {
    for (const auto* key : {"ASR_UI_LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"}) {
        const auto* value = std::getenv(key);
        if (value && *value)
            return (*value == 'z' || *value == 'Z') && (value[1] == 'h' || value[1] == 'H');
    }
    return false;
}

inline const char* text(const char* en, const char* zh) {
    return chinese() ? zh : en;
}

}  // namespace asr::ui
