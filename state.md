# oxdaq-core: where it stands

**As of:** 2026-12-28 · **State:** live, in build (Phase 1)

## Now
- The wire protocol is done at version 2, and frozen by the golden corpus.
- The Python reference engine is done (2026-12-11): it passes the whole shared engine suite, which is now a required CI check.
- The C++ engine has its basic types: `Ticks`, `Volume`, `Side`, `RejectReason` and the price and volume check, with GoogleTest under dev and asan. No order book in C++ yet.
- The spec is redesigned as an HFT venue (order-by-order feed, replace, self-trade prevention, the new client; D43 to D53), and the engine suite is extended to match. The Python engine does not have replace, self-trade prevention or `best_price` yet.

## Decided
- Only the matching engine moves to C++, in process via nanobind; the Python engine stays as oracle and fallback (D19 to D24).
- Time priority is an integer arrival sequence, and engine ids are integers (D25, D26, D41); engine orders compare by identity (D42).
- Edges come from information and modelling, positions are scored at final fair value, and no bot sees exact fair value (D38 to D40).
- 2026-12-22: prices and volumes are distinct types in C++, and the C++ reject reasons are the engine's own three, not the protocol's (D54).
- Engine (Python and C++, bindings included), accounting, price maths and all async are Alec's to write by hand.

## Next
- Alec: the C++ `Order` and `Fill`, which refuse bad values when they are built.
- Alec: add replace, self-trade prevention and `best_price` to the Python engine.
- Claude, before the accounting build: its test suite.

## Open
- Dashboard stack, before the student dashboard (`docs/build.md` 2.3).
- Bot runner contract with `oxdaq-ops`, and the bot parameter distributions, before the bots.
- From D38 (design 1.2): linked instruments, before the price process; news calendar format, before the bots; risk penalty, before the trade tape; live leaderboard marking, before the admin dashboard.
- Practice exchange parameters, before the practice exchange.
- An unmerged `alec/milestone-1-protocol` branch on compute-node, probably superseded.
