#pragma once

#include <exception>
#include <functional>

using CancellationCheck = std::function<bool()>;

class OperationCancelled final : public std::exception {
public:
    const char* what() const noexcept override { return "Operation cancelled"; }
};

inline void check_cancelled(const CancellationCheck& cancelled) {
    if (cancelled && cancelled()) throw OperationCancelled{};
}
