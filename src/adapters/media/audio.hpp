#pragma once

#include "src/contracts/native/cancellation.hpp"
#include "src/contracts/native/pcm_view.hpp"

#include <cstddef>
#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <vector>

struct AudioChunk {
    std::vector<float> samples;
    double offset_ms;  // 此块在音频中的起始时间（毫秒）
};

class AudioReader {
public:
    class Mapping {
    public:
        PcmView samples() const { return samples_; }

    private:
        friend class AudioReader;
        struct Unmap {
            std::size_t bytes;
            void operator()(void* address) const noexcept;
        };

        Mapping(void* address, std::size_t bytes, PcmView samples)
            : storage_(address, Unmap{bytes}), samples_(samples) {}

        std::unique_ptr<void, Unmap> storage_;
        PcmView samples_;
    };

    explicit AudioReader(const std::filesystem::path& path, bool normalize_volume = false,
                         const CancellationCheck& cancelled = {},
                         const std::filesystem::path& scratch_directory = {});
    ~AudioReader();

    // 禁用拷贝，允许移动
    AudioReader(const AudioReader&) = delete;
    AudioReader& operator=(const AudioReader&) = delete;
    AudioReader(AudioReader&&) noexcept;
    AudioReader& operator=(AudioReader&&) noexcept;

    // 读取下一块音频，返回空表示结束
    AudioChunk read_chunk();
    std::vector<float> read_all(const CancellationCheck& cancelled = {});
    // View the private temporary WAV without moving the reader's cursor.
    // Use buffered reads when mapping is unavailable or the data is unaligned.
    std::optional<Mapping> map_samples(const CancellationCheck& cancelled = {}) const;
    std::size_t sample_count() const;
    // Replace samples, reusing available capacity. Read from the data start.
    void read_all_into(std::vector<float>& samples, const CancellationCheck& cancelled = {});
    // Read a sample range and leave the cursor immediately after it.
    void read_range_into(std::size_t begin, std::size_t count, std::vector<float>& samples,
                         const CancellationCheck& cancelled = {});
    // Return to the first PCM sample.
    void rewind();

    bool is_eof() const { return eof_; }
    // 输入音频总时长（秒）
    double duration_seconds() const { return total_duration_seconds_; }
    // 已处理时长（秒）
    double processed_seconds() const { return processed_seconds_; }

private:
    void seek_sample(std::size_t index);
    void read_samples(float* samples, std::size_t count);
    struct Impl;
    std::unique_ptr<Impl> impl_;
    bool eof_ = false;
    double total_duration_seconds_ = 0.0;
    double processed_seconds_ = 0.0;
};

// 检测 FFmpeg 是否可用
bool check_ffmpeg();

// 转换输入文件为 WAV PCM 流式读取器
AudioReader open_audio(const std::filesystem::path& path);
