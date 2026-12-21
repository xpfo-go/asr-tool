#pragma once

#include "src/contracts/native/cancellation.hpp"

#include <CommonCrypto/CommonDigest.h>
#include <array>
#include <filesystem>
#include <fstream>
#include <string>

inline std::string source_sha256(const std::filesystem::path& path, const CancellationCheck& cancelled) {
    std::ifstream input(path, std::ios::binary);
    if (!input) return {};
    CC_SHA256_CTX context;
    CC_SHA256_Init(&context);
    std::array<char, 64 * 1024> buffer;
    while (input.read(buffer.data(), buffer.size()) || input.gcount() > 0) {
        check_cancelled(cancelled);
        CC_SHA256_Update(&context, buffer.data(), static_cast<CC_LONG>(input.gcount()));
    }
    if (!input.eof() || input.bad()) return {};
    std::array<unsigned char, CC_SHA256_DIGEST_LENGTH> bytes;
    CC_SHA256_Final(bytes.data(), &context);
    constexpr char hex[] = "0123456789abcdef";
    std::string hash;
    hash.reserve(bytes.size() * 2);
    for (const auto byte : bytes) {
        hash += hex[byte >> 4];
        hash += hex[byte & 15];
    }
    return hash;
}
