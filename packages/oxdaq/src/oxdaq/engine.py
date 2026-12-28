"""The OXDAQ Engine

The reference matching engine. Integers only. The C++ engine exports the same names.

There are four types that come in pairs:
    1. A live object inside the engine (Order, OrderBook)
    2. A frozen copy of the live objects that gets handed out publicly (Resting, Book)

So the mapping of live version (internal) -> frozen version (public) is:
    Order -> Resting
    _OrderBook -> Book
"""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Protocol

from sortedcontainers import SortedKeyList


# Vocabulary (Side, OrderType)
class Side(IntEnum):
    BID = 0
    ASK = 1


class OrderType(IntEnum):
    LIMIT = 0
    IOC = 1


# Input (Order)
@dataclass(slots=True, eq=False)
class Order:
    """One order. Comes in through `process`. `remaining_volume` falls as it fills.

    Is created outside the engine by the session manager, but once processed it
    never leaves.
    """

    order_id: int  # integer id -> the session manager maps to protocol strings
    team_id: int
    instrument_id: int
    side: Side  # BID (0) | ASK (1)
    order_type: OrderType  # LIMIT (0) | IOC (1)
    price_ticks: int
    volume: int
    remaining_volume: int
    arrival_seq: int  # arrival sequence -> enforces time priority


# Outputs (Fill, Resting, Book, ProcessResult)
@dataclass(slots=True, frozen=True)
class Fill:
    """A record of one match, returned by `process`."""

    maker_order_id: int
    taker_order_id: int
    instrument_id: int
    price_ticks: int
    volume: int


@dataclass(slots=True, frozen=True)
class Resting:
    """The five public fields of one resting `Order`, at the moment of the snapshot.

    Can leave the engine as it is an immutable frozen snapshot.
    """

    order_id: int
    team_id: int
    price_ticks: int
    remaining_volume: int
    arrival_seq: int


@dataclass(slots=True, frozen=True)
class Book:
    """One instrument's `Resting`s, (both bids and asks), sorted best first.

    Can leave the engine as it is an immutable frozen snapshot.
    """

    bids: list[Resting]
    asks: list[Resting]


@dataclass(slots=True, frozen=True)
class ProcessResult:
    """Result of an order being processed - gives all of the fills.

    `cancelled_volume` contains how much of the order was not filled, and did not stay
    in the book.
    """

    fills: list[Fill]
    cancelled_volume: int


# Internals (_OrderBook)


def _bid_key(o: Order) -> tuple[int, int]:
    """Best bid first: highest price, then earliest arrival.

    `SortedList` sorts ascending, so negating the price sorts it descending.
    """
    return (-o.price_ticks, o.arrival_seq)


def _ask_key(o: Order) -> tuple[int, int]:
    """Best ask first: lowest price, then earliest arrival."""
    return (o.price_ticks, o.arrival_seq)


def _resting(order: Order) -> Resting:
    """Converts a live `Order` to static `Resting` for snapshot."""

    return Resting(
        order_id=order.order_id,
        team_id=order.team_id,
        price_ticks=order.price_ticks,
        remaining_volume=order.remaining_volume,
        arrival_seq=order.arrival_seq,
    )


def _crosses(order: Order, best: Order) -> bool:
    """True if `order` would trade against `best`."""
    if order.side == Side.BID:
        return order.price_ticks >= best.price_ticks
    return order.price_ticks <= best.price_ticks


@dataclass(slots=True)
class _OrderBook:
    """One instrument's two `SortedList`s of `Order`s.

    Does not leave the engine as it is the live mutable version of `Book`.

    Private: only `ReferenceEngine` uses it.
    """

    bids: SortedKeyList[Order, tuple[int, int]] = field(
        default_factory=lambda: SortedKeyList(key=_bid_key)
    )
    asks: SortedKeyList[Order, tuple[int, int]] = field(
        default_factory=lambda: SortedKeyList(key=_ask_key)
    )

    def get_side(
        self, side: Side, opposite: bool = False
    ) -> SortedKeyList[Order, tuple[int, int]]:
        own = self.bids if side == Side.BID else self.asks
        opp = self.asks if side == Side.BID else self.bids
        if opposite:
            return opp
        else:
            return own


# The engine (Engine)
class Engine(Protocol):
    def best_price(self, instrument_id: int, side: Side) -> int | None: ...
    def process(self, order: Order) -> ProcessResult: ...
    def cancel(self, order_id: int) -> int | None: ...
    def replace(
        self, order_id: int, price_ticks: int, volume: int, arrival_seq: int
    ) -> ProcessResult | None: ...
    def snapshot(self, instrument_id: int) -> Book: ...


class ReferenceEngine:
    def __init__(self) -> None:
        self._books: dict[int, _OrderBook] = {}
        self._resting_idx: dict[int, Order] = {}

    def best_price(self, instrument_id: int, side: Side) -> int | None:
        book = self._books.get(instrument_id)
        if book is None:
            return None
        book_side = book.get_side(side)
        if not book_side:
            return None
        return book_side[0].price_ticks

    def process(self, order: Order) -> ProcessResult:
        if order.order_id in self._resting_idx:
            raise ValueError(f"Order {order.order_id} is already resting.")
        if order.price_ticks < 1:
            raise ValueError(
                f"Order {order.order_id} at price {order.price_ticks} below 1."
            )
        if order.volume < 1:
            raise ValueError(f"Order {order.order_id} volume {order.volume} below 1.")

        book = self._books.get(order.instrument_id)
        if book is None:
            book = _OrderBook()
            self._books[order.instrument_id] = book

        own = book.get_side(order.side)
        opposite = book.get_side(order.side, opposite=True)

        fills: list[Fill] = []
        self_trade = False
        while (
            order.remaining_volume > 0
            and len(opposite) != 0
            and _crosses(order, opposite[0])
        ):
            best_opposite = opposite[0]
            if best_opposite.team_id == order.team_id:
                self_trade = True
                break
            volume_filled = min(best_opposite.remaining_volume, order.remaining_volume)
            fills.append(
                Fill(
                    maker_order_id=best_opposite.order_id,
                    taker_order_id=order.order_id,
                    instrument_id=order.instrument_id,
                    price_ticks=best_opposite.price_ticks,
                    volume=volume_filled,
                )
            )
            order.remaining_volume -= volume_filled
            best_opposite.remaining_volume -= volume_filled
            if best_opposite.remaining_volume == 0:
                opposite.pop(0)
                self._resting_idx.pop(best_opposite.order_id)

        if (
            order.order_type == OrderType.LIMIT
            and order.remaining_volume > 0
            and not self_trade
        ):
            own.add(order)
            self._resting_idx[order.order_id] = order
            cancelled_volume = 0
        else:
            cancelled_volume = order.remaining_volume

        return ProcessResult(fills=fills, cancelled_volume=cancelled_volume)

    def cancel(self, order_id: int) -> int | None:
        if order_id not in self._resting_idx:
            return None
        order = self._resting_idx[order_id]
        book = self._books[order.instrument_id]
        side = book.get_side(order.side)
        self._resting_idx.pop(order_id)
        side.remove(order)
        return order.remaining_volume

    def replace(
        self, order_id: int, price_ticks: int, volume: int, arrival_seq: int
    ) -> ProcessResult | None:
        if volume < 1:
            raise ValueError(f"Replace {order_id} volume {volume} below 1.")
        if price_ticks < 1:
            raise ValueError(f"Replace {order_id} at price {price_ticks} below 1.")

        if order_id not in self._resting_idx:
            return None
        order = self._resting_idx[order_id]

        if (volume <= order.remaining_volume) and (price_ticks == order.price_ticks):
            order.remaining_volume = volume
            return ProcessResult(fills=[], cancelled_volume=0)

        replace_order = Order(
            order_id=order_id,
            team_id=order.team_id,
            instrument_id=order.instrument_id,
            side=order.side,
            order_type=order.order_type,
            price_ticks=price_ticks,
            volume=volume,
            remaining_volume=volume,
            arrival_seq=arrival_seq,
        )
        self.cancel(order.order_id)
        return self.process(replace_order)

    def snapshot(self, instrument_id: int) -> Book:
        book = self._books.get(instrument_id)
        if book is None:
            return Book([], [])

        return Book(
            [_resting(o) for o in book.bids],
            [_resting(o) for o in book.asks],
        )
