#include "firered_result.hpp"

#include <stdexcept>
#include <utility>

int main() {
    const auto result = firered_result("你好", 2, 16000, 1024);
    if (!result.success || result.confidence || result.text != "你好" ||
        result.tokens.size() != 1 || !result.tokens[0].approximate_timing ||
        result.tokens[0].start_ms != 0 || result.tokens[0].end_ms != 1000)
        throw std::runtime_error("A complete FireRed result must retain its window and missing evidence");
    for (const auto& input : {std::pair<int, int>{399, 0}, {16000, 8}, {16000, -1}}) {
        bool rejected = false;
        try { (void)firered_result("x", input.second, input.first, 1024); }
        catch (const std::runtime_error&) { rejected = true; }
        if (!rejected) throw std::runtime_error("Unverified or exhausted decoder budget must fail");
    }
    bool rejected = false;
    try { (void)firered_result("\xef\xbf\xbd", 1, 16000, 1024); }
    catch (const std::runtime_error&) { rejected = true; }
    if (!rejected) throw std::runtime_error("Replacement characters must fail");
    rejected = false;
    try { (void)firered_result("\xff", 1, 16000, 1024); }
    catch (const std::runtime_error&) { rejected = true; }
    if (!rejected) throw std::runtime_error("Invalid UTF-8 must fail");
    rejected = false;
    try { (void)firered_result("", 1, 16000, 1024); }
    catch (const std::runtime_error&) { rejected = true; }
    if (!rejected) throw std::runtime_error("Tokens without text must not be silently dropped");
}
