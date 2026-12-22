#pragma once

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <mmsystem.h>

#include <array>
#include <atomic>
#include <cstdint>
#include <stdexcept>

namespace asr::windows {

// All WinMM calls and ASR input stay on one worker. The driver only signals
// an event. A bounded ring holds at most two seconds of 16 kHz mono PCM.
class Microphone {
    static constexpr unsigned frames = 1600;
    HANDLE ready_ = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    HWAVEIN device_ = nullptr;
    std::array<std::array<int16_t, frames>, 20> samples_{};
    std::array<WAVEHDR, 20> headers_{};
    unsigned prepared_ = 0;

    static void check(MMRESULT result) {
        if (result != MMSYSERR_NOERROR) throw std::runtime_error("Microphone unavailable");
    }
    void enqueue(WAVEHDR& header) {
        header.dwBytesRecorded = 0;
        check(waveInAddBuffer(device_, &header, sizeof(header)));
    }
public:
    Microphone() = default;
    Microphone(const Microphone&) = delete;
    Microphone& operator=(const Microphone&) = delete;
    ~Microphone() {
        if (device_) {
            waveInReset(device_);
            for (unsigned i = 0; i < prepared_; ++i)
                waveInUnprepareHeader(device_, &headers_[i], sizeof(WAVEHDR));
            waveInClose(device_);
        }
        if (ready_) CloseHandle(ready_);
    }

    template<class Sink>
    void capture(const std::atomic<bool>& stop, Sink push) {
        if (!ready_) throw std::runtime_error("Cannot initialize microphone event");
        WAVEFORMATEX format{WAVE_FORMAT_PCM, 1, 16000, 32000, 2, 16, 0};
        check(waveInOpen(&device_, WAVE_MAPPER, &format, reinterpret_cast<DWORD_PTR>(ready_), 0, CALLBACK_EVENT));
        for (auto& header : headers_) {
            header.lpData = reinterpret_cast<char*>(samples_[prepared_].data());
            header.dwBufferLength = frames * sizeof(int16_t);
            check(waveInPrepareHeader(device_, &header, sizeof(header)));
            ++prepared_;
            enqueue(header);
        }
        if (stop.load()) return;
        check(waveInStart(device_));
        unsigned next = 0, idle = 0;
        std::array<float, frames> pcm{};
        for (;;) {
            const bool draining = stop.load();
            if (draining) check(waveInReset(device_));
            else if (WaitForSingleObject(ready_, 100) == WAIT_FAILED || ++idle > 30)
                throw std::runtime_error("Microphone stalled");
            unsigned consumed = 0;
            while (consumed < headers_.size() && (headers_[next].dwFlags & WHDR_DONE)) {
                if (!draining && (headers_[(next + headers_.size() - 1) % headers_.size()].dwFlags & WHDR_DONE))
                    throw std::runtime_error("Microphone overrun");
                idle = 0;
                auto& header = headers_[next];
                if (header.dwBytesRecorded > header.dwBufferLength || header.dwBytesRecorded % sizeof(int16_t))
                    throw std::runtime_error("Invalid PCM buffer");
                const auto count = header.dwBytesRecorded / sizeof(int16_t);
                for (size_t i = 0; i < count; ++i) pcm[i] = samples_[next][i] / 32768.0f;
                if (count) push(pcm.data(), count);
                if (!draining) enqueue(header);
                next = (next + 1) % headers_.size();
                ++consumed;
                if (!draining && stop.load()) break;
            }
            if (draining) return;
        }
    }
};
}  // namespace asr::windows
