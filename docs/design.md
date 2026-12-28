# OXDAQ design

Spec 3.1, 2026-12-17. How the exchange works and why. The decisions
behind each choice are in [`decisions.md`](decisions.md).

## 1. Purpose

OXDAQ is the OQTS live trading simulator: a real-time exchange for
competition rounds and a strategy incubator.

- 20 to 80 concurrent participants per round.
- Participants write Python against a simple synchronous client
  ([`client.md`](client.md)), never touching asyncio or WebSockets.
- Anonymous bots trade alongside participants, indistinguishable from
  them on the wire.
- Live dashboards for participants (P&L, positions) and the admin
  (leaderboard, round control).
- A trade tape after every round, for scoring.
- A practice exchange that is always up.

### 1.1 What participants practise

**HFT thinking without the hardware.** OXDAQ is a small electronic
venue that behaves like a real one where it matters to a fast trader:
an order-by-order market data feed (2.5), price-time priority with the
real-exchange rules for replacing an order (4.6), self-trade prevention,
post-only orders and optional maker-taker fees. What a student with a
retail API account never gets (a full order-level feed, a visible queue
position, a venue where reacting first pays) is the point.

**For now a round also tests each team's network.** Time is continuous
and the exchange does nothing to equalise latency, so distance to the
server, wifi against a cable, and jitter all count alongside the
algorithm. Judging the algorithm alone needs strategies hosted on the
society's own machines (1.2).

**An open sandbox: be as profitable as possible, and no single strategy
dominates.** Each instrument has a hidden fair value that is never
broadcast and **reaches the book only through informed traders'
orders**. Market makers are blind to it (7.2), so the mid moves only as
far as informed flow forces it, and the price is formed by the market,
participants included. Several genuinely different edges are live at
once, and per-round knobs (fees 5.8, bot parameters 7.4) keep any one
of them from dominating:

| Edge | Comes from | Wins with |
| --- | --- | --- |
| Market making under adverse selection | Informed flow picking off stale quotes; the maker rebate when fees are on | Inventory control, quote skew, queue position, spotting toxic flow in the order-level feed |
| Short-horizon signals | Informed flow leaves footprints: book imbalance, trade flow, cancels, all visible order by order | Reading the feed |
| Relative value and lead-lag | Linked instruments: a basket and its constituents, a pair, an instrument whose value follows another's events after a lag (6.3) | Modelling the link, and reacting to it first |
| News to interpret | Announcements whose surprise moves fair value | Reading the number well and fast |

**The engine's behaviour is fixed.** Variety comes from instruments,
markets, edges and round parameters, not from changing how matching
works.

**Signal research is done offline**, the way quants do it: past trade
tapes are published as datasets ([`operations.md`](operations.md) 2),
members research them, and the next live round tests the ideas on data
nobody has seen.

**Keeping it about the market, not the bots.** Bot parameters are drawn
per round from distributions (7.4), the bots are an ecology of types
rather than a script (7.2), and scoring values open positions at the
true price (operations 1), so neither a bot's quirks nor an end-of-round
trick can decide a round.

Rounds run as a curriculum (operations 1.2). The curriculum is a layer
on top of the venue and is redesigned separately, once this design is
settled: what each round tests, and example strategies at several
levels of complexity.

### 1.2 To specify before it is built

Agreed in principle (D38, D43 to D52), each needing its own spec change:

- **Hosted strategies** (D51, Phase 2): every team's code in an
  identical sandbox on society compute, connected locally, so the
  network drops out and only the algorithm (and, on equal hardware, its
  speed) is judged. Latency tiers come after it. Considered and not
  taken for Phase 1: padding each connection to a common latency
  (gameable by answering the measurement late, and jitter survives it),
  and a logical clock that collects orders in short windows and shuffles
  each window with the seed before matching (fair for anyone within the
  window and needs no engine change, but the market moves in steps; the
  fallback if network differences turn out to matter).
- **Linked instruments** (6.3): how a basket's fair value and weights
  are configured and how participants learn the weights; the pair; the
  lead-lag link and its lag distribution. Before milestone 5, since it
  is price process.
- **The news calendar:** how consensus and actual reach participants.
  `news_event` carries only a headline, so either the numbers go in
  headline text (no protocol change) or structured fields arrive as
  protocol v3. Before milestone 7.
- **The bot parameter distributions** and how the dry run covers them
  (7.3, 7.4), with the bot runner contract. Before milestone 7.
- **A risk or leftover-inventory penalty** in the score: wanted or not
  (operations 1). Before milestone 8.
- **The live leaderboard** ranks by cash P&L, which is not the score
  (operations 1). Marking live positions to the last trade would change
  `admin_leaderboard` (protocol v3). Before milestone 10.

## 2. Architecture

### 2.1 Stack

Python 3.13, FastAPI and asyncio, WebSockets via Starlette. The matching
engine alone also exists in C++20, as the in-process extension module
`oxdaq_engine` (section 4.5). No database and no message broker: all
session state is in memory, and the trade tape is the only persistence.

### 2.2 Components

| Component | Responsibility |
| --- | --- |
| Matching engine | Price-time priority order book, one per instrument. Synchronous, no I/O. A Python reference and a C++ implementation behind one interface (4.5) |
| Session manager | Round lifecycle, instrument configs, accounting, validation, the order queue, the mapping between protocol string ids and engine integer ids |
| WebSocket gateway | One coroutine per connection. Authenticates, decodes, validates and reserves, enqueues, publishes the market data feed (2.5) |
| Price process | Hidden fair values that change only at events drawn from the seed (6.5). Feeds informed bots through in-process state only |
| Bot manager | Runs bot coroutines that connect over localhost with the participant protocol |
| Trade tape writer | Writes the round's export bundle at round end |
| `oqts-client` | PyPI package: the `Exchange` (a `poll` loop over one ordered event stream, non-blocking orders) over an async core, `oqts.aio` |
| Dashboards | One web app: student view and admin view, each a protocol client |

The matching engine is stateful (it holds every resting order) but free
of shared state and concurrency, which is the property that matters.

### 2.3 The order loop

**All order processing is serialised through one asyncio queue with
exactly one consumer.** No concurrency inside the engine, no locks, no
second consumer.

```python
async def order_loop():
    while session_active:
        msg, connection = await order_queue.get()
        match msg:
            case SubmitOrder():
                if would_cross_post_only(msg.order):    # 4.1, checked against the
                    cancel_unprocessed(msg.order)       # top of book; never reaches
                else:                                   # the engine
                    result = engine.process(msg.order)  # IOC or STP remainder cancelled here
                    apply_fills(result.fills)
                    await broadcast_fills_and_ticks(result.fills)
            case ReplaceOrder():
                result = engine.replace(...)            # 4.6
                apply_replace(result)
            case CancelOrder():
                cancelled = engine.cancel(msg.order_id)
                release_reservations(cancelled)
                await send_cancel_ack(connection, cancelled)
            case DisconnectSweep():
                for order_id in orders_of(msg.connection):
                    release_reservations(engine.cancel(order_id))
            case AdminCommand():
                apply_admin(msg)                     # start, end, cancel team orders
        await publish_feed_events(msg.instrument_ids)  # 2.5, never coalesced
```

Time priority is queue arrival order: each order gets an integer arrival
sequence at enqueue. A server timestamp is recorded alongside, for the
trade tape only. Client timestamps affect nothing.

When a connection closes, the gateway enqueues a **disconnect sweep**,
so cancelling that connection's orders takes its place in sequence like
any other cancel.

### 2.4 Validation happens in the gateway

Validation runs in the gateway coroutine, before enqueue, and the check
and the reservation it justifies are one synchronous step:

```python
# No await between the check and the reservation: under asyncio's
# cooperative scheduling this block is atomic.
if not passes_validation(order, state):
    return reject(order, reason)
state.reserve(order)          # reserved_cash or open_buy/sell_volume
order.arrival_seq = next_arrival_seq()
order_queue.put_nowait((order, connection))
```

If the check read state in the gateway but the reservation happened
later in the consumer, two orders could both pass against the same cash
before either was processed.

**Rule: any validation that reads mutable participant state takes its
reservation in the same synchronous step, with no `await` between them.**

Cancels are the mirror image: reservations are released **in the
consumer**, after the book removal succeeds, never on receipt. Reserving
early and releasing late both err on the safe side.

### 2.5 Market data: the order-by-order feed

Market data is one feed, **order by order** (what exchanges call market
by order, level 3; Nasdaq's ITCH is the model). It replaces the
aggregated `book_update` snapshot from protocol v3 (build 4). Every
change to a book is an event, numbered per instrument:

| Event | Carries |
| --- | --- |
| Add | public order id, side, price, volume |
| Cancel | public order id, volume removed (all, or part on a size reduction) |
| Execute | resting public order id, volume, and the trade (the old `trade_tick`) |
| Replace | old public id, new public id, price, volume (a re-entry, 4.6) |

1. **Public ids are anonymous.** Each order gets a random public id,
   unrelated to the id its owner holds and to its team, so the feed
   identifies no team and no bot (invariant 8). Owners learn their own
   orders' public ids in their acks, so they can find themselves in the
   queue.
2. **Complete and sequenced.** Every event reaches every connection, in
   order, never coalesced or dropped (invariant 13). A gap in an
   instrument's sequence means a client missed something: it asks for a
   snapshot of that book at sequence `n` and applies events from `n + 1`.
3. **No connection is favoured.** Every connection is sent each event
   in the same publish pass, in the same order.
4. **Your fill comes before the public trade.** For each match the
   server sends the private fill to both counterparties before the
   public execute event, so a participant always learns of its own fill
   before the book shows it. Real venues, with separate order and
   market data connections, do not promise this; one connection lets
   OXDAQ promise it.
5. **The client rebuilds the book** (client 2): beginners call
   `get_book()` and never handle a feed event; `queue_ahead()` gives the
   volume ahead of an order; the events themselves come out of `poll`
   for anyone writing their own feed handler.

The feed's fan-out to every connection is the expected bottleneck at 80
participants, measured in milestones 4 and 12.

## 3. Numbers

### 3.1 Why integers

Binary floating point cannot represent 0.01. Float prices would mean
approximate comparisons in the book's sort key and cash drifting over
thousands of fills, in a competition decided by a cash figure.

### 3.2 Representation

| Quantity | Type | Meaning |
| --- | --- | --- |
| Price | `int` | Count of ticks, `price_ticks` |
| Cash, notional, P&L | `int` | Accounting units: 1/10000 of a currency unit |
| Volume, position | `int` | Units |

`TICK_SCALE = 10_000`. Every `tick_size` must be an exact multiple of
1/10000; config load rejects anything finer.

```python
tick_units  = round(tick_size * TICK_SCALE)   # 0.01 -> 100, exact
price_units = price_ticks * tick_units        # exact
notional    = price_units * volume            # exact
```

Python integers do not overflow. The C++ engine uses 64-bit integers;
`MAX_PRICE_TICKS` (3.3) keeps every product in range. In C++ a price is
`Ticks` and a volume is `Volume`: two distinct types, each wrapping one
64-bit integer, so passing one where the other belongs does not compile.
Each allows only the operations matching needs: both compare with their
own kind, and only `Volume` subtracts.

### 3.3 The wire boundary

Conversion happens only in the codec. No other module touches a float.

```python
to_wire   = (price_ticks * tick_units) / TICK_SCALE       # one rounding
from_wire = floor(price * TICK_SCALE / tick_units + 0.5)  # round half up
```

Each does its multiply in exact integers and leaves one correctly
rounded float operation. The obvious `price_ticks * tick_size` rounds
twice and serialises visibly wrong figures (1234 ticks at 0.07 becomes
`86.38000000000001`).

`from_wire(to_wire(t)) == t` holds exactly up to `2**50` (measured over
sixteen tick sizes). `MAX_PRICE_TICKS = 2**48` is enforced, and anything
above it is rejected as `invalid_price`.

Participants send and see ordinary decimals. Round half up is used, not
banker's rounding, because it is easy to state. The trade tape uses exact
decimal strings, so the score is reproducible byte for byte.

## 4. Matching engine

### 4.1 Algorithm

Price-time priority. Per instrument, bids sorted by price descending and
asks by price ascending, each then by arrival sequence. An incoming order
that crosses the spread matches against resting orders in priority order
until it is filled or nothing matchable remains.

Three order types:

- **Limit:** any unmatched remainder rests.
- **IOC** (immediate or cancel): matches identically; the remainder is
  cancelled at once and never enters the book.
- **Post-only:** rests, or is cancelled whole if it would cross. Checked
  in the order loop against the opposite best price before the engine is
  called (2.3), so the engine itself knows only limit and IOC. A
  post-only order never pays a taker fee (5.8).

Two rules apply to every match: **self-trade prevention** (4.7) and the
**replace rules** (4.6).

### 4.2 Data structures (reference engine)

```python
# an order is an entity, so == should mean the exact same order, not just an order with the same fields
@dataclass(slots=True, eq=False)
class Order:
    order_id: int             # integer ids; the session manager maps
    team_id: int              # them to and from protocol strings
    instrument_id: int
    side: Side                # BID | ASK
    order_type: OrderType     # LIMIT | IOC
    price_ticks: int
    volume: int
    remaining_volume: int
    arrival_seq: int          # arrival sequence: time priority

class OrderBook:
    # Exact integer keys: no epsilon comparison anywhere.
    #   bids: key = (-price_ticks, arrival_seq)
    #   asks: key = ( price_ticks, arrival_seq)
    bids: SortedList[Order]
    asks: SortedList[Order]
```

`sortedcontainers.SortedList` keeps itself ordered by its `key`.
Negating the bid price makes "highest first" fall out of an ascending
sort, so both sides share traversal code: index 0 is always the best.
`client_order_id` never enters the engine.

### 4.3 Fill price

Always the **resting** order's price. An aggressor with a better limit
gets price improvement; the maker's limit is honoured exactly.

### 4.4 Partial fills

One order may match several resting orders across several levels. Each
match produces a `fill` to both counterparties and an execute event on
the public feed (2.5). In every fill the resting order is the **maker**
and the incoming order the **taker**; `Fill` already names both, so the
liquidity flag on a fill and its fee (5.8) need nothing more from the
engine.

### 4.5 Two implementations

The engine is the one component written twice, behind one interface (a
`typing.Protocol` in Python). Both take and return integers only.
Sections 4.1 to 4.4 bind both identically.

```python
# oxdaq.engine, and the same names in the C++ module oxdaq_engine
class Side(IntEnum):      BID = 0; ASK = 1
class OrderType(IntEnum): LIMIT = 0; IOC = 1
Order                     # the fields of 4.2
Fill                      # maker_order_id, taker_order_id, instrument_id,
                          # price_ticks, volume
Resting                   # order_id, team_id, price_ticks, remaining_volume, arrival_seq
Book                      # bids, asks: list[Resting], each best first

ProcessResult             # fills: list[Fill], in match order
                          # cancelled_volume: int (IOC or STP remainder; 0 if none)

class Engine(Protocol):
    def process(self, order: Order) -> ProcessResult: ...
    def cancel(self, order_id: int) -> int | None: ...
    def replace(self, order_id: int, price_ticks: int, volume: int,
                arrival_seq: int) -> ProcessResult | None: ...
    def best_price(self, instrument_id: int, side: Side) -> int | None: ...
    def snapshot(self, instrument_id: int) -> Book: ...

ReferenceEngine()         # the Python engine: no arguments
```

- **One engine holds every instrument's book.** `cancel` takes only an
  id, so the engine keeps an id index. A book exists from its first
  order; the snapshot of an instrument never seen is empty.
- **`process`** returns the fills in match order and the volume it
  cancelled instead of resting: an IOC's remainder, or the remainder
  stopped by self-trade prevention (4.7). Whatever was neither filled
  nor cancelled rests. (Before D47 the caller derived the IOC remainder;
  self-trade prevention means a limit order's remainder can be
  cancelled too, so the engine now says.)
- **`replace`** applies the rules of 4.6 and returns `None` if the id is
  not resting. `volume` is the new remaining volume; `arrival_seq` is
  used only if the order loses priority.
- **`best_price`** is the best resting price on one side, or `None` if
  that side is empty: the post-only check (4.1) without copying a
  snapshot.
- **`cancel`** returns the remaining volume it removed, or `None` if the
  id is not resting (never seen, filled, cancelled, or an IOC). `None` is
  not an error.
- **`snapshot`** lists every resting order in priority order, so two
  engines with equal snapshots have equal queues, not just equal levels.
  Aggregated levels are built outside the engine. A snapshot is a
  value: later activity does not change it.
- **Bad input raises `ValueError`**: an `order_id` already resting, or
  `price_ticks` or `volume` below 1. The book is unchanged. Validation
  (5.5) means this never happens in a session; the check catches a
  session manager bug before it corrupts a book. The C++ core names these
  three cases in its own `RejectReason`; the binding raises them as
  `ValueError`. They are not the protocol's reject reasons, which belong
  to validation and never reach the engine.

- **Reference engine** (Python, 4.2). Built first; the rest of the
  system is built and run on it. Kept permanently as the test oracle and
  the live fallback.
- **C++ engine.** A pure C++20 library with no Python dependency, plus a
  thin nanobind module, `oxdaq_engine`, in `packages/oxdaq-engine`. A
  Python-free core can later sit behind a C++ order loop unchanged.

**In process.** The single consumer calls the engine directly. The GIL is
held for every engine call: the consumer is already the serialisation
point, and releasing it would only admit a second thread to the book.
No engine call blocks or does I/O. The C++ engine owns its resting
orders; fills and snapshots cross the boundary as value copies.

A separate engine process was rejected: if it crashed the book would be
lost while the session manager still held reservations against it, so
it isolates less than it seems, and it needs a second internal protocol.

**The equivalence gate.** The C++ engine may run a live round only when:

1. the shared correctness suite passes against both engines;
2. a differential test passes: random streams of submits, cancels and
   replaces across instruments and teams, through both engines, give exactly equal fills in
   the same order and exactly equal books (everything is integer, so
   equal means equal);
3. both pass again against an AddressSanitizer and
   UndefinedBehaviorSanitizer build.

**Selection** is configuration, `engine = "py" | "cpp"`, read at start.
Both engines always ship, so falling back needs no deploy.

### 4.6 Replacing an order

The real-exchange convention: **a change that only takes risk off keeps
the order's place; anything else is a cancel and a new order.**

| Change | Priority | Engine |
| --- | --- | --- |
| Volume down, price unchanged | Kept | Remaining volume reduced in place; `arrival_seq` unchanged |
| Price changed, or volume up | Lost | Removed and re-entered with the new `arrival_seq`; it may cross and match, as any incoming order does |
| Neither | Unchanged | No-op |

A replaced order keeps its owner's `order_id`; on the public feed a
re-entry gets a new public id (2.5). Replacing to zero volume is a
cancel and is refused as bad input; the order loop sends a cancel
instead.

### 4.7 Self-trade prevention

**A team never trades with itself.** When an incoming order reaches a
resting order of the same team, matching stops there and the incoming
order's remainder is cancelled (**cancel newest**). Fills against
other teams' orders ahead of it in priority stand. The rule applies per
team across all its connections, using `team_id` on each order, and to
re-entries by `replace` as well as new orders.

It stops a team printing trades with itself, which would move the last
price and, with fees on, collect rebates for nothing.

## 5. Accounting

### 5.1 Model

One cash pool per participant across all instruments.

### 5.2 State per participant

```python
@dataclass
class ParticipantState:
    team_id: str
    starting_cash: int                 # accounting units
    cash: int                          # realised; changes on fills only
    reserved_cash: int                 # committed by open buys
    positions: dict[str, int]          # net units per instrument
    open_buy_volume: dict[str, int]    # resting buy volume per instrument
    open_sell_volume: dict[str, int]   # resting sell volume per instrument
    open_orders: dict[str, Order]
```

### 5.3 Position limits

Two worst-case bounds, holding at all times:

```
positions[i] + open_buy_volume[i]   <=  +position_limit
positions[i] - open_sell_volume[i]  >=  -position_limit
```

A single net projection (`position + buys - sells`) is not a substitute:
long 10 with 10 open buys and 10 open sells nets to 10, but reaches 20 if
the buys fill first.

Two properties make this cheap:

1. A buy can only breach the long bound and a sell only the short bound,
   so each order is checked against one bound.
2. Both bounded quantities are **invariant under fills** (a buy fill of
   `f` adds `f` to the position and removes `f` from open buys). They
   move only on accept and on cancel. After any sequence of fills, each
   must equal its value before them: that is the test.

### 5.4 Buying power

For buys: `notional + max_taker_fee <= cash - reserved_cash`, where
`max_taker_fee` is the taker fee on the full volume (zero when fees are
off, or for post-only orders, which cannot take). Reserving the worst
case means fees can never take a team's cash below zero.

Short sale proceeds credit cash and so fund later purchases: real
cross-instrument leverage. **This is deliberate.** With both position
bounds binding, risk per instrument is capped for everyone however much
leverage is used, so the leaderboard stays comparable. Participant
documentation states it.

### 5.5 Validation

Runs in the gateway, pre-queue (2.4). Rejected orders never reach the
engine. On receipt:

1. Parse and schema-check (failures are `error`, [`protocol.md`](protocol.md) 9).
2. **Normalise:** round the price to the nearest tick (3.3).
3. **Validate** using the normalised price.
4. Reserve, assign the arrival sequence, enqueue.

Normalising first matters: validating the submitted price and then
rounding up would reserve more cash than was checked.

| Check | Passes when | Reason |
| --- | --- | --- |
| Rate | Within the connection's order-message budget | `rate_limited` |
| Session active | `session.state == RUNNING` | `round_not_active` |
| Instrument known | Configured for this session | `unknown_instrument` |
| Price | `1 <= price_ticks <= MAX_PRICE_TICKS`, after normalising | `invalid_price` |
| Volume | `volume >= lot_size` and `volume % lot_size == 0` | `invalid_volume` |
| Buying power (buys) | `notional + max_taker_fee <= cash - reserved_cash` (5.4) | `insufficient_buying_power` |
| Long bound (buys) | `position + open_buy_volume + volume <= limit` | `position_limit_breached` |
| Short bound (sells) | `position - open_sell_volume - volume >= -limit` | `position_limit_breached` |

**Rate limit.** Each connection has a token bucket for order messages
(submits, replaces and cancels together), refilled at
`max_order_msgs_per_s` from the round config with an equal burst. Over
budget, the message is refused with `rate_limited`; the connection stays
open. Bots have the same budget, since anything else would be a timing
tell. **It guards the server, nothing more:** the default is set at the
milestone 4 load test to bind only a client that is spamming, never a
fast strategy (D51). OXDAQ has no message-to-trade ratio.

**Replace** is validated like a new order on whatever it adds: a higher
buy price or a larger volume is checked and reserved for the difference
in the gateway, in one synchronous step (2.4). A reduction is released
in the consumer once the engine has applied it, like a cancel.

`lot_size` is enforced, not rounded: rounding a volume changes risk.
Phase 1 configs use `lot_size: 1`.

### 5.6 Accounting on events

| Event | Update |
| --- | --- |
| Buy accepted | `reserved_cash += notional`; `open_buy_volume[i] += volume` |
| Sell accepted | `open_sell_volume[i] += volume` |
| Buy fill | `cash -= fill_notional + fee`; `reserved_cash -= order_price_notional + reserved_fee`; `positions[i] += f`; `open_buy_volume[i] -= f` |
| Sell fill | `cash += fill_notional - fee`; `positions[i] -= f`; `open_sell_volume[i] -= f` |
| Replace | Reservations adjusted for the difference (5.5) |
| Cancel, IOC remainder, disconnect sweep | Release `reserved_cash` and `open_*_volume` for the remaining volume |
| Round end | Queue drained, all open orders cancelled, reservations released, state locked |

On a buy fill, `cash` falls by the **fill** price and `reserved_cash` by
the **order** price, so price improvement returns to buying power.
`fee` is the taker fee for `f` lots, or minus the maker rebate (5.8);
`reserved_fee` is the taker fee reserved for those `f` lots (5.4),
released whichever side of the fill the order was on.

### 5.7 The server is the source of truth

Every `fill` carries the participant's cash and full position map after
the fill. The client overwrites its cache from them, so it cannot drift.
Client-side estimates never feed validation.

### 5.8 Fees

**Off by default.** A round config may set a maker-taker schedule, a
knob for keeping any one strategy from dominating (1.1):

| Field | Meaning |
| --- | --- |
| `taker_fee` | Accounting units per lot, paid by the incoming order's team |
| `maker_rebate` | Accounting units per lot, paid to the resting order's team |

1. **Integers per lot**, never a percentage, so every total stays exact
   and the score is reproducible from the tape (invariant 4).
2. **Config load requires `0 <= maker_rebate < taker_fee`** when fees are
   on: two teams trading with each other then always lose money in
   total, so nobody can farm rebates. Self-trade prevention (4.7) covers
   a team trading with itself.
3. **Fees are cash.** They change `cash` on each fill, so cash P&L and
   the score (operations 1) include them with no special case.
4. Every fill reports its liquidity (`maker` or `taker`) and its fee
   (protocol v3).

## 6. Price process

### 6.1 Fair values

Each instrument has a hidden fair value. Nobody sees it: not the
participants, not the market makers. **It reaches the book only through
informed traders' orders** (7.2), so the market's price follows it only
as far as informed flow forces it to. Fair values are floats: they
never enter the book, the accounting or the wire. A bot converts its
estimate to integer ticks at the moment it trades.

Derived from fair value, and nothing else is:

1. informed traders' signals (7.2);
2. news: the surprise in an announcement (1.2);
3. linked instruments' values (6.3);
4. the scoring mark, the final fair value (operations 1).

### 6.2 Market factor

Correlation comes from one shared factor, so each instrument has one
loading instead of a correlation matrix:

```
dS_i = mu_i dt + sigma_i (rho_i dW_market + sqrt(1 - rho_i^2) dW_i)
```

`dW_market` is shared by every instrument in a step; `dW_i` is
idiosyncratic; `rho_i` is in [-1, 1].

### 6.3 Processes

A fair value moves in two ways, both at **events**, never on a clock:

- **Background steps:** frequent, small, at Poisson-timed instants
  (rate `step_rate`), so the value drifts in a way that looks continuous.
  Each step applies the base process's **exact** transition over the
  time since the last step, which exists in closed form for both:

| Process | Parameters | Use |
| --- | --- | --- |
| GBM | `mu, sigma, rho` | Standard equity |
| Ornstein-Uhlenbeck | `theta, mu_bar, sigma, rho` | Mean reverting. The practice exchange |

- **Information events:** rare, at Poisson-timed instants (rate
  `event_rate`), a jump with size drawn from `jump_sigma`, optionally
  correlated across instruments through the market factor. These are
  what informed traders learn about first (7.2), and what news reports.
  Scheduled jumps (`jump_times`, `jump_sizes`) remain for admin-planned
  shocks.

Because every interval is random, nobody can trade on a clock boundary.

**Linked instruments** (1.1) are planned but not yet specified (1.2): a
basket whose fair value is the weighted sum of its constituents', a
pair, and a lead-lag link, where one instrument's information events
reach another's value after a lag. A process that switches unannounced
between trending and mean-reverting regimes waits for Phase 2 (build 5).

### 6.4 Instrument configuration

```python
@dataclass
class InstrumentConfig:
    id: str
    process: Literal["GBM", "OU"]
    S0: float                  # starting fair value
    mu: float                  # drift, annualised
    sigma: float               # volatility, annualised
    rho: float                 # market factor loading
    tick_size: float           # exact multiple of 1/10000
    lot_size: int              # 1 in Phase 1
    position_limit: int        # both directions
    step_rate: float           # background steps per second
    event_rate: float          # information events per second
    jump_sigma: float          # information event size, fractional
    jump_times: list[float]    # scheduled jumps: seconds since start
    jump_sizes: list[float]    # scheduled jumps: fractional, 0.05 = +5%
    theta: float               # OU: reversion speed
    mu_bar: float              # OU: long-run mean
```

### 6.5 Time and secrecy

There is no fixed tick. The whole schedule of steps and events is drawn
from the session seed (6.7), and an asyncio task applies each one at its
time. Between events a fair value is constant, so **reading it consumes
no randomness**: however often or rarely bots look, the same seed gives
the same path, and a round replays exactly. (Sampling the process
afresh at every read would make the path depend on when bots happened
to look.) Parameters stay annualised: an interval of `t` seconds is
`t / (252 * 6.5 * 3600)` years.

Fair values reach informed bots through in-process shared state. **They are never
sent over the network, in any message, under any condition.** After the
session ends, each instrument's final fair value is written to the trade
tape for scoring (operations 1), as the seed is (6.7).

### 6.6 Staying positive

A fair value at or below zero makes bots quote prices the gateway
rejects, and the market maker silently stops. GBM cannot reach zero;
a jump `<= -1.0` can; OU can, since it is additive. OU matters
most because the practice exchange runs it for days.

1. Config load rejects any scheduled `jump_size <= -1.0`, and drawn
   jumps are floored above `-1.0`.
2. Config load rejects OU unless `mu_bar - 4 * sigma / sqrt(2 * theta) > 0`
   (four stationary standard deviations above zero).
3. At runtime every fair value is floored at one tick, and **a hit floor
   emits an `admin_event` at `warn`**: a silent floor would turn a config
   error into an unexplained flat market.

### 6.7 Seeds

The price process code is public and its generator (numpy's PCG64) is
deterministic, so **anyone who knows a session's seed can replay its
fair values**. The seed is therefore treated as a secret key.

1. **The server generates it**, at session start, from the operating
   system's secure random source (`secrets.randbits(64)`). One per
   competition round, and a fresh one at every practice reset.
2. **Never derived** from anything guessable: not the round id, the
   date, a counter or a previous seed. **Never supplied by an admin**:
   `admin_start_round` has no seed field.
3. **Never reused.**
4. **Never sent during the session**, to anyone, admin connections
   included. It is written to the trade tape at session end, so a round
   can be replayed and audited; a finished round's seed protects nothing.
5. Every random stream in the session (each instrument's steps and
   events, the market factor, each bot) is a child of that one seed via
   `numpy.random.SeedSequence.spawn`, so one seed replays everything and
   no stream can be predicted from another.

Tests and offline replays construct the process with an explicit seed
directly; that path is never reachable from the protocol.

## 7. Bots

### 7.1 Architecture

Bots are server-side coroutines using `oqts.aio` over localhost, with the
same protocol, rate limit and team-id namespace as participants. Bot ids
are assigned randomly each session.

**Anonymity.** No flag, field, id pattern or timing characteristic in
any outbound message identifies a bot. The bot-to-id mapping is written
to an admin-only file that is never published
([`operations.md`](operations.md) 2).

### 7.2 Types

| Type | Behaviour |
| --- | --- |
| Market maker | **Blind:** no view of fair value at all. Quotes from the order flow it sees and its inventory, widens after toxic fills, shrinks and skews as inventory grows |
| Informed trader | Learns about information events, with noise and a delay drawn per bot, and trades when the book disagrees with what it knows. Quoting too tight a spread loses money to it. **The only path from fair value to the book** |
| Trend follower | Trades in the direction of the market price's momentum over a lookback window |
| Noise trader | Random limit orders near the book, randomly cancelled |

No bot sees the exact fair value, and only informed traders see it at
all. Every bot's noise is drawn from a child
stream of the session seed (6.7), so a round replays exactly.

Implementations and parameter distributions live in the private
`oxdaq-ops`; the runner harness and config loading live here. The
interface between them is agreed before either side is written.

### 7.3 Dry run

Before any live round, all configured bots trade for at least 5 minutes
with no humans, at several parameter draws including the extremes of
each distribution (7.4). Check: a two-sided market within 30 seconds;
spread in the expected range; no bot at its position limit within 2
minutes; trade volume above the configured minimum. Re-tune on any
failure. **Never run a live round with untested bot configurations.**

### 7.4 Parameters drawn per round

A round config gives each bot parameter a distribution, not a value:
noise levels, requote timing, how many informed traders there are. The
server draws a parameter set at session start from a child stream of
the seed, and writes the draw to the tape with the seed. A strategy has
to work across the whole range, so tuning to one setting does not pay.

## 8. Invariants

Breaking any of these is a correctness bug.

1. **One queue, one consumer** (2.3).
2. **Check and reserve are atomic**, no `await` between them (2.4).
3. **Server order only:** priority is the arrival sequence (2.3).
4. **Integers inside, decimals at the boundary** (3).
5. **Fill at the resting order's price** (4.3).
6. **Position bounds bind on both sides** and are invariant under fills (5.3).
7. **Fair value never crosses the network**, admin messages included (6.5).
8. **Bots are indistinguishable from participants** (7.1).
9. **The server is the source of truth** for cash and positions (5.7).
10. **Rejected orders never reach the engine** (5.5).
11. **The two engines are equivalent:** exactly equal fills and books (4.5).
12. **Orders belong to their connection** and are swept, through the
    queue, when it closes ([`protocol.md`](protocol.md) 2).
13. **The market data feed is complete:** no event is coalesced or
    dropped (2.5).
14. **Seeds are secret until the session ends:** generated by the
    server from a secure source, never derived, supplied or reused (6.7).
15. **In memory only.** The trade tape is the only persistence.
16. **A team never trades with itself** (4.7).
