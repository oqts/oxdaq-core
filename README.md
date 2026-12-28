# OXDAQ

**OXDAQ** is the Oxford Quantitative Trading Society's live trading simulator: a real-time exchange where members write Python trading algorithms and compete in live rounds against each other and an ecosystem of market-making, informed, trend-following and noise-trading bots.

This repository is the **open-source core**: the matching engine, the wire protocol, the `oqts-client` library participants build against, and the dashboards. Bot parameters and round configurations live in a private repository, and bot parameters are redrawn every round, so strategies win by reading the market rather than the bots.

> **Status: in build.** The wire protocol (version 2) and the Python reference matching engine are done. The C++ engine has its basic types; its order and fill types are next. See [build status](#build-status).

## How it works

A central exchange server with WebSocket clients. All matching, accounting and state live on the server; clients send orders and receive market data.

OXDAQ is built to give students **HFT-style trading without the hardware**: an order-by-order market data feed, a visible queue position, real-exchange order rules (replace, post-only, self-trade prevention), and optional maker-taker fees. (Latency is not equalised yet, so a round also tests your network; hosted strategies will fix that later.) Every instrument has a hidden fair value that is never broadcast and reaches the market only through informed traders, so prices are formed by the market itself. It is an open sandbox: market making, short-horizon signals, relative value and news all pay, and no single strategy dominates. Bot parameters are redrawn every round, open positions are scored at the true price revealed afterwards, and past rounds' trade tapes are published for offline signal research.

- **One queue, one consumer.** Every order goes through a single queue processed by one consumer, so the engine needs no locks and time priority is simply arrival order.
- **Integers inside.** Prices are integer ticks and cash is an integer count of 1/10000 of a unit, so scores are exact and reproducible from the trade tape.
- **Two matching engines.** A Python reference engine and a C++20 engine, loaded into the same process, held to exactly equal behaviour by a differential test. Either can run a round.

The full design is in [`docs/`](docs/README.md).

## Writing a strategy

Strategies are plain Python scripts or notebooks. Connect, then loop: read the book, place and cancel orders, check what happened since you last looked. If you have used Optiver's Optibook, this will feel familiar.

```bash
pip install oqts-client
export OQTS_TOKEN=<team_token>
python my_strategy.py
```

```python
from oqts import Exchange, Fill

ex = Exchange(host="oxdaq.oqts.org")
ex.connect()
bid = None

while ex.round_active():
    for event in ex.poll(timeout=0.5):            # everything new since last pass, in order
        if isinstance(event, Fill):
            print("filled", event.volume, "at", event.price)
    book = ex.get_book("ABC")                     # your view, up to date as of this poll
    if book.best_bid and (bid is None or not bid.is_open):
        bid = ex.send_order("ABC", price=book.best_bid.price, volume=5,
                            side="bid", order_type="post_only")   # returns at once
```

Two rules worth knowing before your first round:

- **Each pass, poll, then decide.** Your view of the exchange moves forward only when you call `poll`, so nothing changes under you while you decide. An order you have just sent is `pending` until a later `poll` shows the exchange's answer.
- **If your connection drops, your resting orders are cancelled.** Positions and cash stay. The client reconnects by itself; requote when it does.

The client is described in [`docs/client.md`](docs/client.md) and the wire protocol in [`docs/protocol.md`](docs/protocol.md).

## The practice exchange

A competition round lasts about twenty minutes, which is no way to develop a strategy. A practice exchange runs continuously, in a separate process from the competition exchange, so members can build and test whenever they like.

## Development

```bash
uv sync                  # create or refresh .venv from uv.lock
uv run pytest            # full suite
uv run ruff check .      # lint
uv run ruff format .     # format
```

Python is pinned to 3.13.

**Where the matching engine stands:**

```bash
uv run pytest tests/engine -q
```

This is the shared correctness suite, run against each engine ([`docs/design.md`](docs/design.md) 4.5). It passes on the Python engine; the C++ runs are skipped until that engine can be loaded from Python. The tests for spec 3.1 (replace, self-trade prevention, `best_price`) are marked `r1b`: `uv run pytest tests/engine -m r1b` shows where that amendment stands. A failing random stream is saved to `.oxdaq/failures/`; `uv run python -m tests.engine.replay <file> --shrink` cuts it down to the fewest orders that still fail.

**The C++ engine** lives in `packages/oxdaq-engine`. It builds with CMake presets (`dev`, `asan`, `release`) and is packaged into the workspace by scikit-build-core ([`docs/build.md`](docs/build.md) 2.2). It needs CMake 3.25+ and Ninja (`brew install cmake ninja`); clang-format, clang-tidy and clangd come with `brew install llvm`.

```bash
cd packages/oxdaq-engine
cmake --workflow --preset dev     # configure, build, run GoogleTest
cmake --workflow --preset asan    # the same under AddressSanitizer and UBSan
```

**The wire protocol is frozen.** `tests/golden/` pins every message byte for byte. A failure there means the wire shape changed, which requires a `PROTOCOL_VERSION` bump and a matching change to `docs/protocol.md`.

## Build status

- [x] 1. Message schema and codec (protocol v1)
- [x] 1b. Protocol v2: IOC orders, `trade_tick`, rate limit, cancel on disconnect (schema; the disconnect sweep is built in 4)
- [x] 2. Python reference matching engine
- [ ] 3. Session manager, accounting and validation
- [ ] 4. WebSocket gateway
- [ ] 5. Price process
- [ ] 6. `oqts-client` (`Exchange` and `oqts.aio`)
- [ ] 7. Bots
- [ ] 8. Trade tape
- [ ] 9. Student dashboard
- [ ] 10. Admin dashboard
- [ ] 11. Practice exchange
- [ ] 12. Integration test, 20+ connections

Alongside milestones 3 to 12, the C++ engine:

- [ ] E1. C++ engine, selectable, proved equal to the reference
- [ ] E2. C++ engine rewritten for latency, behind the same test

## Scope

Rounds score cash P&L plus open positions valued at the true fair value, revealed after the round ([`docs/operations.md`](docs/operations.md) 1). Phase 2 ideas, from live mark-to-market P&L and a regime-switching price process to a fully C++ exchange, are listed in [`docs/build.md`](docs/build.md).

## Contributing

See the org-wide [CONTRIBUTING guide](https://github.com/oqts/.github/blob/main/CONTRIBUTING.md). PRs into `main` need a code-owner review. Never commit secrets.

## Licence

[MIT](./LICENSE), Oxford Quantitative Trading Society.
