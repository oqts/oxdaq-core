"""The OXDAQ Engine

The reference matching engine. Integers only. The C++ engine exports the same names.
"""

from dataclasses import dataclass
from enum import IntEnum
from typing import Protocol


class Side(IntEnum):
    BID = 0
    ASK = 1


class OrderType(IntEnum):
    LIMIT = 0
    IOC = 1


@dataclass(slots=True, eq=False)
class Order:
    """The input to the engine, mutable"""

    order_id: int  # integer id -> the session manager maps to protocol strings
    team_id: int
    instrument_id: int
    side: Side  # BID (0) | ASK (1)
    order_type: OrderType  # LIMIT (0) | IOC (1)
    price_ticks: int
    volume: int
    remaining_volume: int
    arrival_seq: int  # arrival sequence -> enforces time priority


# Three output types
@dataclass(slots=True, frozen=True)
class Fill:
    maker_order_id: int
    taker_order_id: int
    instrument_id: int
    price_ticks: int
    volume: int


@dataclass(slots=True, frozen=True)
class Resting:
    order_id: int
    team_id: int
    price_ticks: int
    remaining_volume: int
    arrival_seq: int


@dataclass(slots=True, frozen=True)
class Book:
    bids: list[Resting]
    asks: list[Resting]


class Engine(Protocol):
    def process(self, order: Order) -> list[Fill]: ...
    def cancel(self, order_id: int) -> int | None: ...
    def snapshot(self, instrument_id: int) -> Book: ...


class ReferenceEngine:
    def process(self, order: Order) -> list[Fill]:
        raise NotImplementedError

    def cancel(self, order_id: int) -> int | None:
        raise NotImplementedError

    def snapshot(self, instrument_id: int) -> Book:
        raise NotImplementedError
