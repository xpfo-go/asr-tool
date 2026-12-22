#pragma once

#include "src/contracts/native/cancellation.hpp"

#ifdef __APPLE__
#include <CommonCrypto/CommonDigest.h>
#else
#include <memory>
#include <openssl/evp.h>
#endif
#include <array>
#include <filesystem>
#include <fstream>
#include <string>

inline std::string source_sha256(const std::filesystem::path& path, const CancellationCheck& cancelled) {
    std::ifstream input(path, std::ios::binary);
    if (!input) return {};
#ifdef __APPLE__
    CC_SHA256_CTX context;
    CC_SHA256_Init(&context);
#else
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> context(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    if (!context || EVP_DigestInit_ex(context.get(), EVP_sha256(), nullptr) != 1) return {};
#endif
    std::array<char, 64 * 1024> buffer;
    while (input.read(buffer.data(), buffer.size()) || input.gcount() > 0) {
        check_cancelled(cancelled);
#ifdef __APPLE__
        CC_SHA256_Update(&context, buffer.data(), static_cast<CC_LONG>(input.gcount()));
#else
        if (EVP_DigestUpdate(context.get(), buffer.data(), static_cast<size_t>(input.gcount())) != 1) return {};
#endif
    }
    if (!input.eof() || input.bad()) return {};
    std::array<unsigned char, 32> bytes;
#ifdef __APPLE__
    CC_SHA256_Final(bytes.data(), &context);
#else
    unsigned int length = 0;
    if (EVP_DigestFinal_ex(context.get(), bytes.data(), &length) != 1 || length != bytes.size()) return {};
#endif
    constexpr char hex[] = "0123456789abcdef";
    std::string hash;
    hash.reserve(bytes.size() * 2);
    for (const auto byte : bytes) {
        hash += hex[byte >> 4];
        hash += hex[byte & 15];
    }
    return hash;
}
