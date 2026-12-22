#pragma once

#include <compare>  // IWYU pragma: keep
#include <cstdint>
#include <optional>
#include <string_view>

namespace oxdaq {

// Volume with ordering and subtraction operation allowed
struct Volume {
  std::int64_t value;
  friend auto operator<=>(Volume, Volume) = default;
};
inline Volume& operator-=(Volume& v1, Volume v2) {
  v1.value -= v2.value;
  return v1;
}

// Ticks with ordering and subtraction operation explicitly NOT allowed
struct Ticks {
  std::int64_t value;
  friend auto operator<=>(Ticks, Ticks) = default;
};

enum class Side : std::uint8_t {
  Bid = 0,
  Ask = 1,
};

enum class RejectReason : std::uint8_t {
  PriceBelowOne,
  VolumeBelowOne,
  OrderAlreadyResting,
};

std::string_view to_string(RejectReason reason);
std::optional<RejectReason> validate(Ticks price, Volume volume);
}  // namespace oxdaq
