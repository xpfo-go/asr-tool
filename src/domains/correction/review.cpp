#include "src/domains/correction/review.hpp"
#include "src/domains/transcripts/text.hpp"
#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <map>
#include <set>

namespace {

enum class GuardMode { File, Streaming, AudioReview };

// Zipformer can emit unpunctuated English. Only compare a missing
// apostrophe as equivalent inside the same pronoun + negative + word.
std::string negative_phrase(const std::string& text, size_t begin, size_t end,
                            std::string word, bool restore) {
    static const std::set<std::string> forms{
        "cant", "dont", "doesnt", "didnt", "wont", "wouldnt", "shouldnt", "couldnt",
        "mustnt", "isnt", "arent", "wasnt", "werent", "hasnt", "havent", "hadnt"};
    static const std::set<std::string> subjects{"i", "we", "you", "he", "she", "it", "they"};
    if (word.size() < 4 || word.back() != 't') return {};
    const bool explicit_mark = word[word.size()-2] == '\'';
    auto bare = word;
    if (explicit_mark) bare.erase(bare.size()-2, 1);
    if (!forms.count(bare)) return {};
    auto a = begin, b = end;
    while (a && text[a-1] == ' ') --a;
    while (b < text.size() && text[b] == ' ') ++b;
    auto left = a, right = b;
    while (left && transcript::ascii_word(text[left-1])) --left;
    while (right < text.size() && transcript::ascii_word(text[right])) ++right;
    const auto subject = text.substr(left, a-left);
    const auto next = text.substr(b, right-b);
    if (a == begin || b == end || !subjects.count(subject) || next.empty() ||
        next.find_first_not_of("abcdefghijklmnopqrstuvwxyz") != std::string::npos) return word;
    if (restore && !explicit_mark) word.insert(word.size()-1, "'");
    return subject + " " + word + " " + next;
}

std::string sensitive_content(const std::string& input, GuardMode mode, bool restore = false) {
    std::string text = input;
    for (size_t pos = 0; (pos = text.find("\xe2\x80\x99", pos)) != std::string::npos; ++pos)
        text.replace(pos, 3, "'");
    for (char& ch : text) {
        if (ch >= 'A' && ch <= 'Z') ch += 'a' - 'A';
    }
    std::string result;
    const std::string numbers = "零〇一二三四五六七八九十百千万亿两点负壹贰叁肆伍陆柒捌玖拾佰仟萬億兩";
    const std::string negations = "不没无否未非";
    static const std::set<std::string> protected_words{
        "no", "not", "never", "without", "cannot", "neither", "nor", "none",
        "nobody", "nothing", "nowhere", "zero", "one", "two", "three", "four",
        "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
        "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
        "eighty", "ninety", "hundred", "thousand", "million", "billion", "trillion",
        "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth",
        "ninth", "tenth", "half", "quarter", "dozen", "minus", "plus", "percent"};
    for (size_t i = 0; i < text.size();) {
        const auto c = static_cast<unsigned char>(text[i]);
        if (c >= 128) {
            const size_t width = (c & 0xe0) == 0xc0 ? 2 : (c & 0xf0) == 0xe0 ? 3 : 4;
            const auto character = text.substr(i, width);
            if (numbers.find(character) != std::string::npos ||
                negations.find(character) != std::string::npos) result += character + "|";
            i += width;
        } else if (std::isdigit(c) || ((text[i] == '-' || text[i] == '+' || text[i] == '.') &&
                   i + 1 < text.size() && std::isdigit(static_cast<unsigned char>(text[i + 1])))) {
            const size_t begin = i++;
            while (i < text.size() && (std::isdigit(static_cast<unsigned char>(text[i])) ||
                    text[i] == '.' || text[i] == ',' || text[i] == '/' || text[i] == '%')) ++i;
            result += text.substr(begin, i - begin) + "|";
        } else if (transcript::ascii_word(text[i]) || text[i] == '\'') {
            const size_t begin = i++;
            while (i < text.size() && (transcript::ascii_word(text[i]) || text[i] == '\'')) ++i;
            const auto word = text.substr(begin, i - begin);
            const auto phrase = mode == GuardMode::File ? std::string{} :
                negative_phrase(text, begin, i, word, restore);
            if (!phrase.empty()) {
                result += phrase + "|";
            } else if (protected_words.count(word) ||
                (word.size() >= 3 && word.compare(word.size() - 3, 3, "n't") == 0)) {
                result += word + "|";
            }
            for (char ch : word) if (ch >= '0' && ch <= '9') result += std::string(1, ch) + "|";
        } else {
            ++i;
        }
    }
    return result;
}

std::vector<uint32_t> wording(const std::string& text) {
    std::vector<uint32_t> characters;
    for (size_t i = 0; i < text.size();) {
        const auto c = static_cast<unsigned char>(text[i++]);
        uint32_t character = c;
        const size_t continuation = c < 0x80 ? 0 : (c & 0xe0) == 0xc0 ? 1 :
                                    (c & 0xf0) == 0xe0 ? 2 : 3;
        if (continuation) {
            character = c & (0x7f >> continuation);
            for (size_t j = 0; j < continuation; ++j) {
                character = (character << 6) | (static_cast<unsigned char>(text[i++]) & 0x3f);
            }
        }
        if (character < 128) {
            if (!std::isalnum(static_cast<unsigned char>(character))) continue;
            character = static_cast<uint32_t>(std::tolower(static_cast<unsigned char>(character)));
        } else if (character == 0x3000 || character == 0x3001 || character == 0x3002 ||
                   character == 0xff0c || character == 0xff1a || character == 0xff1b ||
                   character == 0xff01 || character == 0xff1f ||
                   (character >= 0x2018 && character <= 0x201d)) {
            continue;
        }
        characters.push_back(character);
    }
    return characters;
}

std::string correction_guard(const std::string& original, const std::string& candidate,
                             GuardMode mode, bool allow_contraction_repair = false) {
    if (!valid_utf8(original) || !valid_utf8(candidate)) return "invalid_utf8";
    const auto proposed = sensitive_content(candidate, mode);
    if (sensitive_content(original, mode) != proposed &&
        !(allow_contraction_repair && sensitive_content(original, mode, true) == proposed))
        return "protected_content";
    const double maximum_edit_fraction = mode == GuardMode::AudioReview ? 0.60 : 0.25;
    const auto before = wording(original);
    const auto after = wording(candidate);
    if (before.empty() || after.empty()) return before == after ? "" : "edit_limit";
    std::vector<size_t> distance(after.size() + 1);
    for (size_t j = 0; j < distance.size(); ++j) distance[j] = j;
    for (size_t i = 0; i < before.size(); ++i) {
        size_t diagonal = distance[0]++;
        for (size_t j = 0; j < after.size(); ++j) {
            const size_t previous = distance[j + 1];
            distance[j + 1] = std::min({previous + 1, distance[j] + 1,
                                       diagonal + (before[i] != after[j])});
            diagonal = previous;
        }
    }
    return distance.back() <= std::max(before.size(), after.size()) * maximum_edit_fraction
        ? "" : "edit_limit";
}

}  // namespace

bool correction_is_conservative(const std::string& original, const std::string& candidate) {
    // A higher token score alone must not justify rewriting a whole passage.
    return correction_guard(original, candidate, GuardMode::Streaming).empty();
}

std::string correction_rejection_reason(const std::string& original, const std::string& candidate) {
    return correction_guard(original, candidate, GuardMode::File);
}

bool correction_is_live_review_safe(const std::string& original, const std::string& candidate,
                                    bool allow_contraction_repair) {
    // Independent audio review can repair a bad streaming hypothesis, but it
    // still has to preserve sensitive content and stay within a bounded edit.
    return correction_guard(original, candidate, GuardMode::AudioReview, allow_contraction_repair).empty();
}

namespace {

struct ReviewWord {
    std::string key;
    size_t begin;
    bool pause_before;
};

// Use byte offsets only at verified UTF-8 boundaries. An English word is one
// anchor unit, as is a Han character. Keep punctuation in the source slices.
std::vector<ReviewWord> review_words(const std::string& text) {
    std::vector<ReviewWord> words;
    bool pause = false;
    for (size_t i = 0; i < text.size();) {
        const size_t begin = i;
        const auto c = static_cast<unsigned char>(text[i]);
        if (c < 128 && std::isalpha(c)) {
            while (i < text.size() && (transcript::ascii_word(text[i]) || text[i] == '\'')) ++i;
            auto word = text.substr(begin, i - begin);
            std::transform(word.begin(), word.end(), word.begin(), [](unsigned char ch) {
                return static_cast<char>(std::tolower(ch));
            });
            words.push_back({std::move(word), begin, pause});
        } else {
            i += c < 128 ? 1 : c < 0xe0 ? 2 : c < 0xf0 ? 3 : 4;
            const auto token = text.substr(begin, i - begin);
            if (token == " ") continue;
            if (token == "，" || token == "。" || token == "？" || token == "！" ||
                token == "；" || token == "," || token == "." || token == "?" ||
                token == "!" || token == ";") {
                pause = true;
                continue;
            }
            // Other scripts, symbols and digits break the match. In particular
            // never split a decimal or thousands grouping at a punctuation mark.
            words.push_back({token >= "一" && token <= "鿿" ? token : "", begin, pause});
        }
        pause = false;
    }
    return words;
}

using Anchor = std::array<std::string, 4>;
std::map<Anchor, size_t> unique_boundaries(const std::vector<ReviewWord>& words) {
    std::map<Anchor, size_t> result;
    for (size_t i = 2; i + 1 < words.size(); ++i) {
        Anchor key{words[i-2].key, words[i-1].key, words[i].key, words[i+1].key};
        if (std::any_of(key.begin(), key.end(), [](const auto& word) { return word.empty(); })) continue;
        const auto [it, unique] = result.emplace(std::move(key), i);
        if (!unique) it->second = 0;
    }
    return result;
}

}  // namespace

std::string partial_audio_review(const std::string& original, const std::string& candidate) {
    // Only salvage independent clauses when a protected-content conflict
    // blocked a full acoustic review. Never use this to relax the edit limit.
    if (original.empty() || candidate.empty() || original.size() > 4096 || candidate.size() > 4096 ||
        correction_guard(original, candidate, GuardMode::AudioReview) != "protected_content") return {};
    const auto left = review_words(original), right = review_words(candidate);
    const auto positions = unique_boundaries(left);
    std::vector<std::pair<size_t, size_t>> cuts;
    for (const auto& [key, j] : unique_boundaries(right)) {
        if (!j || !right[j].pause_before) continue;
        const auto found = positions.find(key);
        if (found != positions.end() && found->second)
            cuts.emplace_back(left[found->second].begin, right[j].begin);
    }
    if (cuts.empty()) return {};
    std::sort(cuts.begin(), cuts.end());
    cuts.emplace_back(original.size(), candidate.size());
    std::string result;
    size_t a = 0, b = 0;
    for (const auto& [i, j] : cuts) {
        if (j <= b) return {};
        const auto before = original.substr(a, i-a), after = candidate.substr(b, j-b);
        result += correction_is_live_review_safe(before, after) ? after : before;
        a = i;
        b = j;
    }
    if (wording(result) == wording(original) || !correction_is_live_review_safe(original, result)) return {};
    return result;
}

bool has_weak_token_span(const std::vector<ScoredToken>& tokens) {
    for (size_t i = 0; i + 3 <= tokens.size(); ++i) {
        double product = 1.0;
        for (size_t j = i; j < i + 3; ++j) {
            const double p = tokens[j].probability;
            if (!std::isfinite(p) || p < 0 || p > 1) return false;
            product *= p;
        }
        if (product < .45 * .45 * .45) return true;
    }
    return false;
}

bool local_correction_is_supported(const std::vector<ScoredToken>& original,
                                   const std::vector<ScoredToken>& candidate) {
    size_t begin = 0, before_end = original.size(), after_end = candidate.size();
    while (begin < before_end && begin < after_end &&
           original[begin].text == candidate[begin].text) ++begin;
    while (before_end > begin && after_end > begin &&
           original[before_end - 1].text == candidate[after_end - 1].text) {
        --before_end;
        --after_end;
    }
    // Deletions have no replacement acoustic evidence; keep the complete hypothesis.
    if (begin == before_end || begin == after_end) return false;
    const auto score = [begin](const auto& tokens, size_t end) {
        double sum = 0;
        for (size_t i = begin; i < end; ++i) {
            const double p = tokens[i].probability;
            if (!std::isfinite(p) || p < 0 || p > 1) return -1.0;
            sum += std::log(std::max(1e-8, p));
        }
        return std::exp(sum / static_cast<double>(end - begin));
    };
    const double before = score(original, before_end);
    const double after = score(candidate, after_end);
    return before >= 0 && before < .75 && after >= .65 && after > before + .08;
}
