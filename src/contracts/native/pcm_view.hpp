#pragma once

#include <cstddef>
#include <vector>

// Borrowed mono PCM. Consumers must finish reading before its owner is released.
class PcmView {
public:
    PcmView(const float* data, std::size_t size) : data_(data), size_(size) {}
    PcmView(const std::vector<float>& samples) : PcmView(samples.data(), samples.size()) {}

    const float* data() const { return data_; }
    std::size_t size() const { return size_; }
    bool empty() const { return size_ == 0; }

private:
    const float* data_;
    std::size_t size_;
};
