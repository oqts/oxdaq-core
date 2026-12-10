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


# Outputs (Fill, Resting, Book)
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


# Internals (_OrderBook)


def _bid_key(o: Order) -> tuple[int, int]:
    """Best bid first: highest price, then earliest arrival.

    `SortedList` sorts ascending, so negating the price sorts it descending.
    """
    return (-o.price_ticks, o.arrival_seq)


def _ask_key(o: Order) -> tuple[int, int]:
    """Best ask first: lowest price, then earliest arrival."""
    return (o.price_ticks, o.arrival_seq)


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


# The engine (Engine)
class Engine(Protocol):
    def process(self, order: Order) -> list[Fill]: ...
    def cancel(self, order_id: int) -> int | None: ...
    def snapshot(self, instrument_id: int) -> Book: ...


def _resting(order: Order) -> Resting:
    """Converts a live `Order` object to the static `Resting` that appears
    in the snapshot
    """

    return Resting(
        order_id=order.order_id,
        team_id=order.team_id,
        price_ticks=order.price_ticks,
        remaining_volume=order.remaining_volume,
        arrival_seq=order.arrival_seq,
    )


class ReferenceEngine:
    def __init__(self) -> None:
        self.books: dict[int, _OrderBook] = {}

    def process(self, order: Order) -> list[Fill]:
        book = self.books.get(order.instrument_id)
        if book is None:
            book = _OrderBook()
            self.books[order.instrument_id] = book

        book_side = book.bids if order.side == Side.BID else book.asks
        book_side.add(order)
        return []

    def cancel(self, order_id: int) -> int | None:
        raise NotImplementedError

    def snapshot(self, instrument_id: int) -> Book:
        book = self.books.get(instrument_id)
        if book is None:
            return Book([], [])

        return Book(
            [_resting(o) for o in book.bids],
            [_resting(o) for o in book.asks],
        )
