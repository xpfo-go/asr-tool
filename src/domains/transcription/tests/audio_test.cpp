#include "src/adapters/media/audio.hpp"
#include "src/adapters/platform/temporary_directory.hpp"

#include <cstdint>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}
void u32(std::ostream& out, uint32_t value) {
    for (int i = 0; i < 4; ++i) out.put(static_cast<char>(value >> (8 * i)));
}
void fixture(const std::filesystem::path& path, bool truncated, bool unaligned = false,
             bool padded = true) {
    std::ofstream out(path, std::ios::binary);
    out.write("RIFF", 4); u32(out, 64); out.write("WAVE", 4);
    if (padded) { out.write("JUNK", 4); u32(out, 1); out.write("x\0", 2); }
    out.write("fmt ", 4); u32(out, 16);
    const char format[16] = {3, 0, 1, 0, char(0x80), char(0x3e), 0, 0,
                            0, char(0xfa), 0, 0, 4, 0, 32, 0};
    out.write(format, sizeof(format));
    out.write("data", 4); u32(out, unaligned ? 9 : 8);
    const float samples[] = {.25f, -.5f};
    out.write(reinterpret_cast<const char*>(samples), truncated ? 4 : 8);
    if (!truncated) { out.write("LIST", 4); u32(out, 4); out.write("tail", 4); }
}
}

int main(int argc, char** argv) {
    if (argc != 2) return 1;
    try {
        const char* old_path = std::getenv("PATH");
        const std::string path = std::string(argv[1]) +
#ifdef _WIN32
            ";" + (old_path ? old_path : "");
        _putenv_s("PATH", path.c_str());
#else
            ":" + (old_path ? old_path : "");
        setenv("PATH", path.c_str(), 1);
#endif
        TemporaryDirectory directory(std::filesystem::temp_directory_path());
        const auto input = directory.path() / std::filesystem::u8path(u8"meeting \u4f1a\u8bae.wav");
        fixture(input, false);
        {
            AudioReader first(input), second(input);
            check(!first.map_samples(), "unaligned data must use ordinary reads");
            const auto chunk = first.read_chunk();
            check(chunk.samples == std::vector<float>({.25f, -.5f}), "read only declared data, skipping odd chunk padding");
            check(first.is_eof() && first.read_chunk().samples.empty(), "EOF must match data boundary");
            check(second.read_all() == chunk.samples, "simultaneous readers must own separate temporary files");
            first.rewind();
            check(!first.is_eof() && first.processed_seconds() == 0,
                  "rewind must reset EOF and the sample clock");
            std::vector<float> reused{0.0f, 0.0f};
            const auto* storage = reused.data();
            first.read_all_into(reused);
            check(reused == chunk.samples && reused.data() == storage && first.is_eof(),
                  "reread must reuse capacity and stop at the original data boundary");
            first.read_range_into(1, 1, reused);
            check(reused == std::vector<float>{-.5f} && reused.data() == storage && first.is_eof(),
                  "range reads must seek to the requested sample and stop before metadata");
            first.read_range_into(0, 1, reused);
            check(reused == std::vector<float>{.25f} && first.processed_seconds() == 1.0 / 16000,
                  "range reads must seek backward and update the sample clock");
            bool cancelled = false;
            try { first.read_range_into(0, 1, reused, [] { return true; }); }
            catch (const OperationCancelled&) { cancelled = true; }
            check(cancelled && first.read_chunk().samples == std::vector<float>{-.5f},
                  "cancelled range reads must leave the previous position intact");
            bool invalid_range = false;
            try { first.read_range_into(1, 2, reused); }
            catch (const std::out_of_range&) { invalid_range = true; }
            check(invalid_range, "reject ranges extending into the trailing WAV metadata");
        }
#ifdef __APPLE__
        fixture(input, false, false, false);
        const auto mapping = AudioReader(input).map_samples();
        check(mapping.has_value(), "aligned temporary WAV must map on macOS");
        const auto mapped = mapping->samples();
        check(mapped.size() == 2 && mapped.data()[0] == .25f && mapped.data()[1] == -.5f,
              "mapped view must retain the PCM across reader destruction and exclude trailing metadata");
        bool mapping_cancelled = false;
        AudioReader aligned(input);
        try { aligned.map_samples([] { return true; }); }
        catch (const OperationCancelled&) { mapping_cancelled = true; }
        check(mapping_cancelled, "mapping must honor cancellation");
        fixture(input, true, false, false);
        bool truncated_mapping = false;
        try { AudioReader(input).map_samples(); }
        catch (const std::runtime_error&) { truncated_mapping = true; }
        check(truncated_mapping, "mapping must reject a truncated data chunk before access");
#endif
        const auto normalized = directory.path() / "normalized.wav";
        fixture(normalized, false);
        check(AudioReader(normalized, true).read_all() == std::vector<float>({.25f, -.5f}),
              "offline normalization must pass the bounded filter to FFmpeg");
        bool filter_rejected = false;
        try { AudioReader reader(normalized); }
        catch (const std::runtime_error&) { filter_rejected = true; }
        check(filter_rejected, "a failed FFmpeg preprocessing command must fail the read");
        fixture(input, true);
        bool rejected = false;
        try { AudioReader reader(input); reader.read_chunk(); }
        catch (const std::runtime_error&) { rejected = true; }
        check(rejected, "chunk API must reject truncated data");
        rejected = false;
        try {
            AudioReader reader(input);
            std::vector<float> samples;
            reader.read_range_into(1, 1, samples);
        } catch (const std::runtime_error&) { rejected = true; }
        check(rejected, "range API must reject truncated data");
        fixture(input, false, true);
        rejected = false;
        try { AudioReader reader(input); }
        catch (const std::runtime_error&) { rejected = true; }
        check(rejected, "reject partial float sample");
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
