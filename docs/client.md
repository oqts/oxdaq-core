# The Python client

Spec 3.1, 2026-12-17. `oqts-client`, the library participants write
strategies with.

A strategy is a plain script or notebook: connect, then loop, reading
state and placing orders when you choose. No callbacks to override, no
asyncio or WebSocket in sight. Members who have used Optiver's Optibook
will recognise the model.

## 1. Install and run

```bash
pip install oqts-client
export OQTS_TOKEN=<team_token>
python my_strategy.py
```

## 2. The `Exchange` object

One rule to learn: **each pass of your loop, poll, then decide.** The
exchange keeps sending; your program catches up with `poll` when it is
ready, and nothing you read changes in between.

```python
from oqts import Exchange, Fill, News

ex = Exchange(host="oxdaq.oqts.org")   # token from $OQTS_TOKEN, or token=
ex.connect()                           # authenticates; returns once your view is loaded

while ex.round_active():
    for event in ex.poll(timeout=0.5): # apply everything new, in order, and return it
        match event:                   # optional: react to particular events
            case Fill():
                print("filled", event.volume, "at", event.price)
            case News():
                ...
    book = ex.get_book("ABC")          # then decide once, on the up-to-date view
    ...
    order = ex.send_order("ABC", price=99.5, volume=5, side="bid")   # returns at once
```

### 2.1 Moving forward: `poll`

`ex.poll(timeout=0.5)` applies every message received since the last
call to your view, in arrival order, and returns them as a list of
events.

| Inbox when you call it | What happens |
| --- | --- |
| Messages waiting | Returns at once with all of them |
| Empty | Waits until something arrives, then returns at once |
| Empty for the whole `timeout` | Returns an empty list |

- **Your view moves only at `poll`.** Between two calls, the book,
  positions, cash and the status of every order are frozen and agree
  with each other, so a decision never sees the market change under it.
- **One pass per poll, not per event.** If thirty events arrive while
  your code is deciding, the next `poll` returns all thirty and your
  loop decides once. Busy markets cannot make a strategy fall behind or
  flood the exchange.
- **`timeout` is only the longest wait when nothing has arrived**: a
  heartbeat, so a quiet market still runs your loop (to pull stale
  quotes, say). `timeout=None` waits for as long as it takes; `timeout=0`
  never waits and spins a CPU core, which is what real systems do on a
  dedicated core and what a laptop should not.
- The end of the round is an event, so `poll` returns then and
  `round_active()` turns false.

### 2.2 Reading the view

Local reads, never a network call:

```python
ex.round_active()             # bool
ex.time_remaining()           # seconds, or None on the practice exchange
ex.get_instruments()          # dict[str, Instrument]: tick_size, lot_size, position_limit
ex.get_book(iid)              # Book, rebuilt from the feed: .bids, .asks best first;
                              #   .best_bid, .best_ask, .mid, .spread
ex.queue_ahead(order)         # volume ahead of your order at its price
ex.get_positions()            # dict[str, int], every instrument present
ex.get_cash()                 # float, authoritative as of the last fill
ex.get_pnl()                  # float, indicative (below)
ex.get_open_orders(iid=None)  # list[Order] whose is_open is True
ex.connected()                # bool
```

The book is rebuilt from the order-by-order feed ([`design.md`](design.md)
2.5), with sequence gaps recovered automatically.

`get_pnl()` is indicative: the change in cash plus open positions at
each instrument's last trade price. The competition values open
positions at the true fair value, revealed only after the round
([`operations.md`](operations.md) 1), so it is your best live estimate
of the score, not the score.

### 2.3 Orders: `send_*`

Every order call hands the request to the client's network thread and
returns at once. The exchange's answer arrives like everything else,
and you see it at a later `poll`.

```python
order = ex.send_order(iid, price=99.5, volume=5, side="bid",
                      order_type="limit")      # or "ioc", "post_only"
ex.send_replace(order, price=99.6, volume=5)  # keeps priority only on a size cut (design 4.6)
ex.send_cancel(order)
ex.send_cancel_all(iid=None)                  # every open order

order.status      # "pending" | "resting" | "filled" | "cancelled" | "rejected"
order.is_open     # True while pending or resting
order.price, order.volume, order.remaining, order.side, order.instrument_id
```

| Status | Means |
| --- | --- |
| `pending` | Sent; no answer seen yet |
| `resting` | In the book, possibly partly filled |
| `filled` | Fully filled |
| `cancelled` | Removed: by you, an IOC remainder, self-trade prevention, a post-only that would cross, or a disconnect |
| `rejected` | Refused by validation; `order.reason` says why |

**An order you have just sent is `pending` until the next `poll`.**
Code that sends an order and checks at once whether it filled will see
`pending`. That is the real lesson of trading: orders are in flight,
and a fill can cross your cancel on the wire. A replace or cancel sent
while the order is still `pending` waits for its answer.

Arguments after the instrument are keyword-only, so an order reads as
what it does. `side` takes `"bid"`/`"ask"` or `Side`; `order_type` takes
a string or `OrderType`.

### 2.4 Events

`poll` returns one typed object per thing that happened, in arrival
order. Every event has `.time` (server time) and, where it applies,
`.instrument_id`. Your view already includes an event by the time you
see it.

```python
# The public book: the order-by-order feed, anonymous
BookAdd(instrument_id, seq, public_id, side, price, volume)
BookCancel(instrument_id, seq, public_id, volume)       # all of it, or part on a size cut
BookReplace(instrument_id, seq, old_public_id, public_id, price, volume)
Trade(instrument_id, seq, public_id, price, volume, aggressor_side)  # a resting order hit

# Your orders: private, each carrying your Order
Accepted(order)                     # pending -> resting
Rejected(order, reason)             # pending -> rejected
Replaced(order, kept_priority)
Fill(order, price, volume, remaining, liquidity, fee)   # liquidity: "maker" | "taker"
Cancelled(order, volume, reason)    # "requested" | "ioc" | "self_trade" | "post_only" | "disconnect"

# The session
News(headline, ...)
RoundStarted(...), RoundEnded(...)
Disconnected(), Reconnected()
```

**Your fill comes before the public trade.** For each match the server
sends the private `Fill` to both counterparties before the public
`Trade`, so you always learn of your own fill before the book shows it
(design 2.5).

Most strategies match on a few event types and ignore the rest. Anyone
writing their own feed handler, as real firms do, uses the `Book*`
events directly.

### 2.5 Works in Jupyter

Every call is synchronous: in a notebook, send an order in one cell and
`ex.poll()` in the next to see its answer.

## 3. Inside the client

```
 exchange ──► network thread: receives every message the moment it arrives
                 │ appends, in arrival order
                 ▼
               inbox
                 │ poll(): everything moves across, in order
                 ▼
 your thread ──► your view (books, positions, cash, order statuses) + the events
```

The connection runs on a **background thread** with its own asyncio
loop: `oqts.aio`, an async client with the same operations as `async`
methods. It owns the socket and never touches your view: it appends
every inbound message to the inbox. `poll`, on your thread, applies the
inbox to the view in order and returns the events, so the view has one
writer and needs no lock. `send_*` hands the request to the network
thread with `asyncio.run_coroutine_threadsafe` and returns without
waiting for the result. A slow strategy cannot stall the connection,
and Jupyter's own event loop is never asked to run a second one.

**The inbox is never trimmed:** dropping a feed event would corrupt the
book. A strategy that stops polling for a long time is warned, and its
next `poll` applies the whole backlog.

Authoritative state still wins: every fill and snapshot carries cash and
positions, and the view is overwritten from them as they are applied.

Server-side bots use `oqts.aio` directly.

## 4. Disconnection

When a connection closes, the server cancels every order that connection
submitted ([`protocol.md`](protocol.md) 2). The client reconnects with
exponential backoff, re-authenticates and rebuilds its view from the
`state_snapshot`. `poll` then returns `Disconnected`, a `Cancelled` with
reason `"disconnect"` for each order you had open, and `Reconnected`.
Positions and cash are not lost. A strategy requotes when it sees
`Reconnected`.
