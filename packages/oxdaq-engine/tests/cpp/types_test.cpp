// The engine's vocabulary types (cpp/include/oxdaq/types.hpp). design.md 4.5.
#include "oxdaq/types.hpp"

#include <gtest/gtest.h>

#include <algorithm>
#include <cstdint>
#include <limits>
#include <optional>
#include <string_view>
#include <type_traits>

using oxdaq::RejectReason;
using oxdaq::Side;
using oxdaq::Ticks;
using oxdaq::Volume;

namespace {

constexpr std::int64_t kMax64 = std::numeric_limits<std::int64_t>::max();

// Each asks the compiler "would this expression compile?" and gives true or false.
template <typename A, typename B>
concept CanSubtractAssign = requires(A a, B b) { a -= b; };
template <typename A, typename B>
concept CanAdd = requires(A a, B b) { a + b; };
template <typename A, typename B>
concept CanCompare = requires(A a, B b) { a < b; };

}  // namespace

// --- Ticks and Volume are different types, not nicknames for an integer ------

TEST(StrongTypes, PriceAndVolumeDoNotMix) {
  EXPECT_FALSE((std::is_same_v<Ticks, Volume>));
  EXPECT_FALSE((std::is_convertible_v<Ticks, Volume>));
  EXPECT_FALSE((std::is_convertible_v<Volume, Ticks>));
  EXPECT_FALSE((CanCompare<Ticks, Volume>));
}

TEST(StrongTypes, PlainIntegersDoNotConvert) {
  EXPECT_FALSE((std::is_convertible_v<std::int64_t, Ticks>));
  EXPECT_FALSE((std::is_convertible_v<std::int64_t, Volume>));
  EXPECT_FALSE((std::is_convertible_v<Ticks, std::int64_t>));
  EXPECT_FALSE((std::is_convertible_v<Volume, std::int64_t>));
}

TEST(StrongTypes, SwappedArgumentsDoNotCompile) {
  EXPECT_TRUE((std::is_invocable_v<decltype(&oxdaq::validate), Ticks, Volume>));
  EXPECT_FALSE((std::is_invocable_v<decltype(&oxdaq::validate), Volume, Ticks>));
}

TEST(StrongTypes, CostNothingOverTheInteger) {
  EXPECT_EQ(sizeof(Ticks), sizeof(std::int64_t));
  EXPECT_EQ(sizeof(Volume), sizeof(std::int64_t));
}

// --- the operations each type allows -----------------------------------------

TEST(TicksOperations, Compares) {
  EXPECT_TRUE(Ticks{100} < Ticks{101});
  EXPECT_TRUE(Ticks{101} >= Ticks{101});
  EXPECT_TRUE(Ticks{101} <= Ticks{101});
  EXPECT_TRUE(Ticks{101} == Ticks{101});
  EXPECT_TRUE(Ticks{-1} < Ticks{1});
}

TEST(TicksOperations, HasNoArithmetic) {
  EXPECT_FALSE((CanSubtractAssign<Ticks, Ticks>));
  EXPECT_FALSE((CanAdd<Ticks, Ticks>));
  EXPECT_FALSE((CanAdd<Ticks, Volume>));
}

TEST(VolumeOperations, ComparesAndTakesMin) {
  EXPECT_TRUE(Volume{3} > Volume{0});
  EXPECT_TRUE(Volume{0} == Volume{0});
  EXPECT_EQ(std::min(Volume{7}, Volume{4}).value, 4);
}

TEST(VolumeOperations, SubtractChangesTheLeftSideOnly) {
  Volume remaining{10};
  const Volume filled{4};
  remaining -= filled;
  EXPECT_EQ(remaining.value, 6);
  EXPECT_EQ(filled.value, 4);
}

TEST(VolumeOperations, SubtractGivesBackTheSameVariable) {
  Volume remaining{10};
  EXPECT_EQ(&(remaining -= Volume{1}), &remaining);
}

TEST(VolumeOperations, SubtractsOnlyVolumes) {
  EXPECT_TRUE((CanSubtractAssign<Volume, Volume>));
  EXPECT_FALSE((CanSubtractAssign<Volume, Ticks>));
  EXPECT_FALSE((CanSubtractAssign<Volume, std::int64_t>));
}

// --- Side --------------------------------------------------------------------

TEST(SideValues, MatchThePythonEngine) {  // design.md 4.5: BID = 0, ASK = 1
  EXPECT_EQ(static_cast<int>(Side::Bid), 0);
  EXPECT_EQ(static_cast<int>(Side::Ask), 1);
}

TEST(EnumTypes, OneByteAndNoImplicitConversion) {
  EXPECT_EQ(sizeof(Side), 1u);
  EXPECT_EQ(sizeof(RejectReason), 1u);
  EXPECT_FALSE((std::is_convertible_v<Side, int>));
  EXPECT_FALSE((std::is_convertible_v<RejectReason, int>));
}

// --- RejectReason ------------------------------------------------------------

TEST(ToString, NamesEveryReason) {
  EXPECT_EQ(oxdaq::to_string(RejectReason::PriceBelowOne), "PriceBelowOne");
  EXPECT_EQ(oxdaq::to_string(RejectReason::VolumeBelowOne), "VolumeBelowOne");
  EXPECT_EQ(oxdaq::to_string(RejectReason::OrderAlreadyResting), "OrderAlreadyResting");
}

TEST(ToString, AValueWithNoNameIsNotMistakenForAReason) {
  const std::string_view text = oxdaq::to_string(static_cast<RejectReason>(200));
  EXPECT_FALSE(text.empty());
  EXPECT_NE(text, "PriceBelowOne");
  EXPECT_NE(text, "VolumeBelowOne");
  EXPECT_NE(text, "OrderAlreadyResting");
}

// --- validate ----------------------------------------------------------------

TEST(Validate, AcceptsFromOneUpwards) {
  EXPECT_EQ(oxdaq::validate(Ticks{1}, Volume{1}), std::nullopt);
  EXPECT_EQ(oxdaq::validate(Ticks{10'000}, Volume{5}), std::nullopt);
  EXPECT_EQ(oxdaq::validate(Ticks{kMax64}, Volume{kMax64}), std::nullopt);
}

TEST(Validate, RefusesAPriceBelowOne) {
  EXPECT_EQ(oxdaq::validate(Ticks{0}, Volume{5}), RejectReason::PriceBelowOne);
  EXPECT_EQ(oxdaq::validate(Ticks{-3}, Volume{5}), RejectReason::PriceBelowOne);
}

TEST(Validate, RefusesAVolumeBelowOne) {
  EXPECT_EQ(oxdaq::validate(Ticks{100}, Volume{0}), RejectReason::VolumeBelowOne);
  EXPECT_EQ(oxdaq::validate(Ticks{100}, Volume{-3}), RejectReason::VolumeBelowOne);
}

TEST(Validate, ReportsThePriceFirst) {  // both wrong: the order of the checks decides
  EXPECT_EQ(oxdaq::validate(Ticks{0}, Volume{0}), RejectReason::PriceBelowOne);
}
