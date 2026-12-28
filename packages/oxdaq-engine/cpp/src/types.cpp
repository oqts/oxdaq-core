#include "oxdaq/types.hpp"

namespace oxdaq {

std::string_view to_string(RejectReason reason) {
  switch (reason) {
    case oxdaq::RejectReason::PriceBelowOne:
      return "PriceBelowOne";
    case oxdaq::RejectReason::VolumeBelowOne:
      return "VolumeBelowOne";
    case oxdaq::RejectReason::OrderAlreadyResting:
      return "OrderAlreadyResting";
  }
  return "Unknown";
}

std::optional<RejectReason> validate(Ticks price, Volume volume) {
  if (price < Ticks{1}) {
    return RejectReason::PriceBelowOne;
  }
  if (volume < Volume{1}) {
    return RejectReason::VolumeBelowOne;
  }
  return std::nullopt;
}

}  // namespace oxdaq
