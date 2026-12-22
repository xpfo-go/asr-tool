#pragma once

#include "src/adapters/platform/windows_process.hpp"
#include <aclapi.h>
#include <sddl.h>

namespace asr::windows {

// A protected ACL prevents shared parent directories from granting access to transcripts.
inline void private_directory(const std::filesystem::path& path) {
    HANDLE token = nullptr;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) fail("Open user token");
    Handle guard(token);
    DWORD bytes = 0;
    GetTokenInformation(token, TokenUser, nullptr, 0, &bytes);
    std::vector<BYTE> buffer(bytes);
    if (!GetTokenInformation(token, TokenUser, buffer.data(), bytes, &bytes)) fail("Read user identity");
    const auto user = reinterpret_cast<TOKEN_USER*>(buffer.data())->User.Sid;
    LPWSTR sid = nullptr;
    if (!ConvertSidToStringSidW(user, &sid)) fail("Read user SID");
    // Elevated tokens may otherwise assign ownership to the Administrators group.
    std::wstring policy = L"O:" + std::wstring(sid) + L"D:P(A;OICI;FA;;;" + sid + L")";
    LocalFree(sid);
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(policy.c_str(), SDDL_REVISION_1,
                                                              &descriptor, nullptr)) fail("Create private ACL");
    std::unique_ptr<void, decltype(&LocalFree)> release(descriptor, LocalFree);
    SECURITY_ATTRIBUTES security{sizeof(security), descriptor, FALSE};
    if (!CreateDirectoryW(path.c_str(), &security) && GetLastError() != ERROR_ALREADY_EXISTS)
        fail("Create private task directory");
    const auto attrs = GetFileAttributesW(path.c_str());
    if (attrs == INVALID_FILE_ATTRIBUTES || !(attrs & FILE_ATTRIBUTE_DIRECTORY) ||
        attrs & FILE_ATTRIBUTE_REPARSE_POINT) throw std::runtime_error("Expected a private task directory");
    PACL acl = nullptr;
    PSID owner = nullptr;
    PSECURITY_DESCRIPTOR actual = nullptr;
    if (GetNamedSecurityInfoW(path.c_str(), SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
                              &owner, nullptr, &acl, nullptr, &actual) != ERROR_SUCCESS)
        throw std::runtime_error("Cannot verify private task directory");
    std::unique_ptr<void, decltype(&LocalFree)> cleanup(actual, LocalFree);
    if (!owner || !EqualSid(owner, user) || !acl) throw std::runtime_error("Expected user-owned task directory");
    for (DWORD i = 0; i < acl->AceCount; ++i) {
        void* entry = nullptr;
        if (!GetAce(acl, i, &entry)) fail("Inspect task directory permissions");
        const auto ace = static_cast<ACCESS_ALLOWED_ACE*>(entry);
        if (ace->Header.AceType != ACCESS_ALLOWED_ACE_TYPE ||
            !(EqualSid(&ace->SidStart, user) || IsWellKnownSid(&ace->SidStart, WinLocalSystemSid) ||
              IsWellKnownSid(&ace->SidStart, WinBuiltinAdministratorsSid)))
            throw std::runtime_error("The task directory must be private");
    }
}

}  // namespace asr::windows
