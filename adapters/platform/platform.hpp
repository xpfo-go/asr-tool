#pragma once

#include "contracts/native/types.hpp"
#include <string>

Backend detect_backend();

std::string backend_name(Backend b);
