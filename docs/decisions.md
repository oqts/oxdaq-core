# OXDAQ decisions

Spec 3.1, 2026-12-17. Every design decision that shaped the spec, oldest
first. The other documents describe the current design only; this is
where the history lives. A new decision gets the next number and a row
here, in the same pull request as the change it makes.

| # | Date | Problem | Decision | Shapes |
| --- | --- | --- | --- | --- |
| D1 | 2026-08-28 | Position limit checked on sells only, so longs were bounded by cash alone | Two worst-case bounds, each order checked against the one its side can breach | design 5.3 |
| D2 | 2026-08-28 | `lot_size` in the protocol but not validated | Enforced, rejected as `invalid_volume`; Phase 1 uses lot size 1 | design 5.5 |
| D3 | 2026-08-28 | `reserved_short` defined inconsistently with how it was updated | Replaced by unconditional `open_buy_volume` and `open_sell_volume` | design 5.2 |
| D4 | 2026-08-28 | Unclear whether buying power checks the submitted or rounded price | Normalise, then validate, then reserve and enqueue | design 5.5 |
| D5 | 2026-08-28 | `round_started` had no duration, yet the dashboard showed a countdown | `duration_s`, `ends_at`, `server_time`; client corrects clock skew | protocol 8 |
| D6 | 2026-08-28 | The trade tape, the only persistence, had no schema | Six-file CSV bundle, exact decimal strings, order flow and bot mapping confidential | operations 2 |
| D7 | 2026-08-28 | Tokens in the URL query string | First-message `auth` frame, 5 second deadline, defined close codes | protocol 2 |
| D8 | 2026-08-28 | Short proceeds create undocumented leverage | Permitted and documented; safe because D1 caps risk on both sides | design 5.4 |
| D9 | 2026-08-28 | `seq` gap detection with no recovery, and no reconnection story | `seq` diagnostic only; `resync` and `state_snapshot` for recovery | protocol 1, 5 |
| D10 | 2026-08-28 | Float prices and cash deciding a leaderboard | Integer ticks and accounting units inside, decimals at the boundary | design 3 |
| D11 | 2026-08-28 | No price positivity check; a negative buy price manufactured buying power | `price_ticks >= 1` after normalising (`invalid_price`); fair value floored, configs guarded | design 5.5, 6.6 |
| D12 | 2026-08-28 | The admin dashboard was a protocol client with no admin messages | Admin protocol, an `admin` role, mutating commands through the order queue | protocol 10 |
| D13 | 2026-08-28 | A malformed frame had no defined response | `error`, distinct from `order_rejected`, non-closing, rate limited (`4008`) | protocol 9 |
| D14 | 2026-08-28 | `auth_ok` fields unspecified | Seven fields, including `protocol_version` and exactly two roles | protocol 2 |
| D15 | 2026-08-28 | No decision on how wire models are written | Pydantic v2 at the boundary, dataclasses inside, joined in the codec | build 2.1 |
| D16 | 2026-08-28 | A full sorted leaderboard pushed per fill | Reflects every fill, pushed every 250 ms as a full snapshot | protocol 10 |
| D17 | 2026-08-28 | The schema freeze was unenforced | `PROTOCOL_VERSION` and a golden corpus compared byte for byte in CI | build 2.1 |
| D18 | 2026-08-28 | `price_ticks * tick_size` rounds twice; round trip had no stated domain | Integer multiply then one rounded divide; `MAX_PRICE_TICKS = 2**48` | design 3.3 |
| D19 | 2026-11-19 | What moves to C++ | The matching engine only. Accounting stays Python beside the check-and-reserve invariant; everything else stays Python | design 4.5, build 5 |
| D20 | 2026-11-19 | Where the C++/Python boundary sits | In process: a pure C++ library and a nanobind module, called by the single consumer with the GIL held | design 4.5 |
| D21 | 2026-11-19 | Whether a Python engine survives | Yes, permanently: built first, then oracle and live fallback, selected by `engine = "py" \| "cpp"` | design 4.5 |
| D22 | 2026-11-19 | When the C++ engine may run live | The equivalence gate (shared suite, exact differential test, both under sanitizers) plus a 72 hour practice soak | design 4.5, operations 6 |
| D23 | 2026-11-19 | C++ toolchain | C++20, CMake presets, scikit-build-core, nanobind, GoogleTest, Google Benchmark, sanitizers, libFuzzer, in `packages/oxdaq-engine` | build 2.2 |
| D24 | 2026-11-19 | Build schedule | Engine track E1 and E2 alongside milestones 3 to 12; `book_update` coalescing in milestone 4 | build 4 |
| D25 | 2026-11-19 | Time priority on a float timestamp, hard to mirror exactly in C++ | An integer arrival sequence assigned at enqueue; the timestamp stays for the tape | design 2.3, 4.2 |
| D26 | 2026-11-19 | String ids inside the engine | Integer ids in both engines, mapped by the session manager | design 4.2, 4.5 |
| D27 | 2026-11-19 | Callback client: inverted control flow, no notebooks, no cancel before the ack | A synchronous `Exchange` on the Optibook model, over `oqts.aio` on a background thread | client 2, 3 |
| D28 | 2026-11-19 | Limit orders only, so taking liquidity meant submit then cancel | IOC orders; the remainder reported by an unprompted `cancel_ack` | design 4.1, protocol 3, 4 |
| D29 | 2026-11-19 | Orders survived disconnection, so a sleeping laptop traded blind | Orders belong to their connection and are swept through the queue when it closes | design 2.3, protocol 2, client 4 |
| D30 | 2026-11-19 | Nothing bounded one connection's order rate | Token bucket, default 25 a second, `rate_limited` without disconnecting; bots included | design 5.5 |
| D31 | 2026-11-19 | The old client promised public trades that no message carried | `trade_tick` for every match, anonymous, never coalesced | protocol 7 |
| D32 | 2026-11-19 | The admin chose the seed, and the public generator replays any known seed | The server generates every seed from a secure source, never derived, supplied or reused, revealed only in the tape after the session | design 6.7, protocol 10 |
| D33 | 2026-11-19 | No rule for bug exploitation, reporting or latency in a public-code competition | A fair-play section: exploits disqualify and the round is rescored from the tape, reports earn credit, latency is allowed | operations 7 |
| D34 | 2026-11-19 | The engine interface existed only as prose, so the shared suite had no names to target | Pinned: one `Engine` per session holding every book, `process(order) -> list[Fill]`, `cancel(id) -> int \| None`, `snapshot(instrument) -> Book`, with `Side`, `OrderType`, `Order`, `Fill`, `Resting`, `Book` in `oxdaq.engine` and `oxdaq_engine`. The IOC remainder is derived by the caller, not returned | design 4.5 |
| D35 | 2026-11-19 | Aggregated levels cannot show two engines with different queue order inside a level | `snapshot` lists every resting order in priority order; `book_update` aggregates outside the engine | design 4.5 |
| D36 | 2026-11-19 | Bad input from the session manager (duplicate resting id, price or volume below 1) had no defined outcome | Both engines raise `ValueError` and leave the book unchanged; cancelling a non-resting id returns `None` | design 4.5 |
| D37 | 2026-11-19 | `protocol.md` named the fill's position map `position`; the frozen schema says `positions` | `positions`, matching `state_snapshot`; the document was corrected, the wire did not change | protocol 6 |
| D38 | 2026-11-19 | "Price discovery" was the stated skill, but the market maker quoted around the true fair value, so reading its mid revealed the price and studying the bots beat studying the market | The target is trading a realistic multi-instrument market where edges come from information and modelling: market making under adverse selection, relative value and interpreting news, with signal research done offline on published tapes. Rounds run as a curriculum. Linked instruments, the news calendar and a risk penalty are specified before they are built | design 1, operations 1.2 |
| D39 | 2026-11-19 | Scoring on cash alone counted short-sale proceeds as profit and long inventory as loss, so the best end-of-round move was to sell to the limit at the bell | Open positions valued at the final fair value, rounded once to a tick and revealed in the tape after the round; cash P&L stays on the wire and the live leaderboard as an indicator | operations 1, protocol 8 |
| D40 | 2026-11-19 | Deterministic bots that knew fair value made one exploit the dominant strategy | No bot sees exact fair value: an informed trader gets a noisy signal, the market maker a noisy estimate. Bot parameters are distributions, drawn per round from the seed and written to the tape; the dry run covers their extremes | design 7 |
| D41 | 2026-11-22 | The engine's time-priority field and the wire envelope's message counter were both called `seq`, so `Order.seq` read as the message's number | The engine field is `arrival_seq` (`Order`, `Resting`, the bid and ask keys, the shared suite). The wire `seq` is frozen and unchanged; the engine had not been written, so nothing else moved | design 4.2, 4.5 |
| D42 | 2026-12-10 | `Order` left `eq` at its default, so two distinct orders with equal fields compared equal and an order was unhashable, though the engine treats each order as an entity | `Order` is `@dataclass(slots=True, eq=False)`: `==` is identity. Book removal is unaffected, since `SortedList.remove` narrows by the unique `(price, arrival_seq)` key before comparing | design 4.2 |
| D43 | 2026-12-17 | D38 aimed at realism but called speed something to suppress, while OXDAQ exists to give students HFT-style trading they cannot get with a retail account | The target is HFT thinking without the hardware: an open sandbox where profit is the goal and no strategy dominates. Engine behaviour stays fixed; variety comes from instruments, markets, edges and round parameters | design 1.1 |
| D44 | 2026-12-17 | Under D40 the market maker still quoted around a noisy estimate of fair value, so the book's mid carried fair value and price discovery was mostly given | Market makers are blind. Fair value reaches the book only through informed traders' orders; everything derived from it is listed (signals, news, linked instruments, the scoring mark). D39 scoring is unchanged | design 6.1, 7.2 |
| D45 | 2026-12-17 | A 1 second tick put every bot on a one-second grid that participants could trade on, and annualised parameters moved little in a short round | Fair value changes only at Poisson-timed events drawn from the seed: frequent background steps using the exact GBM or OU transition, and rare information events. Reading fair value consumes no randomness, so rounds replay exactly | design 6.3, 6.5 |
| D46 | 2026-12-17 | An aggregated, coalesced `book_update` hides queue position and whether a level shrank by cancel or by trade, the core of HFT market data | An order-by-order feed with anonymous public ids, per-instrument sequence and snapshot-and-resume recovery replaces `book_update` in protocol v3. The client rebuilds the book and reports queue position; raw events are available | design 2.5, client 2, build 4 |
| D47 | 2026-12-17 | Cancel and resubmit always lost queue position, unlike real venues | `Engine.replace` with the real-exchange rule: a volume cut keeps priority, a price change or volume increase re-enters with a new arrival sequence and may match. `process` and `replace` return `ProcessResult` (fills and cancelled volume), superseding D34's caller-derived IOC remainder | design 4.5, 4.6 |
| D48 | 2026-12-17 | Nothing stopped a team trading with itself, printing trades and, with fees, farming rebates | Self-trade prevention, cancel newest, per team across its connections | design 4.7, invariant 16 |
| D49 | 2026-12-17 | A market maker could not be sure of resting, and so of paying no taker fee | Post-only orders, checked in the order loop against `Engine.best_price`; the engine itself keeps only limit and IOC | design 2.3, 4.1, 4.5 |
| D50 | 2026-12-17 | Nothing could shift which strategy pays best between rounds without changing matching | Optional maker-taker fees per round, off by default: integer units per lot, rebate strictly below the fee, worst-case taker fee reserved with the order | design 5.4, 5.8, operations 2 |
| D51 | 2026-12-17 | Over the internet, latency rewards network as well as algorithm, and the 25 a second rate limit would bind fast strategies | Phase 1 runs in continuous time with no latency equalisation, and says plainly that a round also tests each team's network. Judging the algorithm alone waits for hosted strategies (Phase 2), then latency tiers. Per-connection padding (gameable, jitter survives) and seeded batch windows (the fallback) were considered. The rate limit only guards the server, its default set by load test | design 1.1, 1.2, 5.5, operations 7, build 5 |
| D52 | 2026-12-17 | Realism could grow without limit and overload participants | Not built: auctions, trading halts and circuit breakers, message-to-trade ratios | design 1.1 |
| D53 | 2026-12-17 | The client hid what a real trading system handles: `insert_order` blocked for a round trip so orders were never visibly in flight, separate poll queues lost the order between a fill and the market around it, and a background thread changed the cache mid-decision | The `while ex.round_active()` loop stays, with one ordered event stream: `poll(timeout=)` applies everything received, in order, and returns it, and the view moves only then. Orders are non-blocking (`send_order`, `send_replace`, `send_cancel`) and return an `Order` with `status` and `is_open`. Blocking order calls, `poll_new_*` and `wait_for_update` go. Each match's private fill is sent before its public trade. Amends D27 | client 2, 3, design 2.5 |

D1 to D10 resolved problems in the first draft of the spec; D11 to D18
were found while writing the milestone 1 schema; D19 to D31 came from
the November 2026 replanning that added the C++ engine and redesigned
the client; D32 and D33 from a review of what the public spec reveals;
D34 to D37 from implementing protocol v2 and the shared engine suite;
D38 to D40 from a review of what the rounds actually reward; D41 from
reading the protocol against the engine design; D42 from writing the
reference engine; D43 to D53 from setting the final target, an HFT
venue (December 2026).
