"""Drive any engine that implements design 4.5, in plain integers and tuples.

The shared suite never touches an engine's own classes directly. It goes
through :class:`Driver`, which builds each ``Order`` from the engine's
module and reads every ``Fill``, ``Resting`` and ``Book`` back into the
tuples below by attribute name. So the same tests run against the Python
reference engine now and the C++ module in R8, and compare them exactly.

The driver plays the session manager's part and nothing more: it assigns
each order an increasing arrival sequence (design 2.3), and a fresh one
to every replace, which the engine uses only if the order loses priority
(design 4.6).

**Spec 3.1 transition (R1b).** Until the reference engine is reopened for
D47 to D49, its ``process`` returns a plain list of fills. The driver
accepts either that or a ``ProcessResult``, recording ``None`` as the
cancelled volume for a list. The tests that need spec 3.1 are marked
``r1b`` (``test_spec31.py``). Once ``uv run pytest tests/engine -m r1b``
passes, the list branch in :meth:`Driver.process` and the marker go.
"""

from __future__ import annotations

import importlib
from typing import NamedTuple

# name -> (module, engine class). design 4.5.
ENGINES: dict[str, tuple[str, str]] = {
    "py": ("oxdaq.engine", "ReferenceEngine"),
    "cpp": ("oxdaq_engine", "Engine"),
}
_TYPES = ("Side", "OrderType", "Order")
# design 4.5 as amended by D47 to D49 (spec 3.1): checked by test_spec31.py.
SPEC31_NAMES = ("ProcessResult",)
SPEC31_METHODS = ("replace", "best_price")


class F(NamedTuple):
    """A fill, as the suite compares it. design 4.5 ``Fill``."""

    maker: int
    taker: int
    instrument: int
    price: int
    volume: int


class R(NamedTuple):
    """A resting order, as the suite compares it. design 4.5 ``Resting``."""

    order_id: int
    team: int
    price: int
    remaining: int
    arrival_seq: int


class B(NamedTuple):
    """One instrument's book, each side best first. design 4.5 ``Book``."""

    bids: tuple[R, ...]
    asks: tuple[R, ...]


class Outcome(NamedTuple):
    """What ``process`` or ``replace`` did, as the suite compares it.

    ``cancelled`` is the volume cancelled instead of resting (an IOC or
    self-trade remainder), or ``None`` from an engine that predates
    ``ProcessResult`` (D47).
    """

    fills: tuple[F, ...]
    cancelled: int | None


def spec31_missing(module, engine) -> list[str]:
    """Names design 4.5 (spec 3.1) requires that the engine lacks."""
    return [n for n in SPEC31_NAMES if not hasattr(module, n)] + [
        f"{type(engine).__name__}.{m}" for m in SPEC31_METHODS if not hasattr(engine, m)
    ]


class EngineMissingError(Exception):
    """The engine, or a name design 4.5 requires of it, does not exist yet."""


def load(name: str):
    """Import an engine's module and check it has every name design 4.5 pins.

    Raises:
        EngineMissingError: with a message saying exactly what to write. Any
            other import failure (a bug inside the engine) propagates with
            its traceback, because that is the useful thing to see.
    """
    module_name, cls_name = ENGINES[name]
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name not in (module_name, module_name.split(".")[0]):
            raise
        if name == "cpp":
            raise EngineMissingError(
                "the C++ engine arrives in R8 (E1): oxdaq_engine is not built"
            ) from None
        raise EngineMissingError(
            f"no engine yet: write {module_name} (design 4.5), exporting "
            f"{', '.join((*_TYPES, cls_name))}"
        ) from None
    missing = [n for n in (*_TYPES, cls_name) if not hasattr(module, n)]
    if missing:
        if name == "cpp":
            raise EngineMissingError(
                f"the C++ engine arrives in R8 (E1): oxdaq_engine has no "
                f"{', '.join(missing)} yet"
            )
        raise EngineMissingError(
            "no engine yet: write "
            + ", ".join(f"{module_name}.{n}" for n in missing)
            + " (design 4.5)"
        )
    return module, getattr(module, cls_name)


class Driver:
    """One fresh engine, driven the way the session manager will drive it."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.module, engine_cls = load(name)
        self.engine = engine_cls()
        self.arrival_seq_of: dict[int, int] = {}
        self.cancelled_of: dict[int, int | None] = {}
        self.instruments_seen: set[int] = set()
        self.last_offered_seq: int | None = None
        self._arrival_seq = 0

    def __repr__(self) -> str:
        return f"Driver({self.name!r})"

    def submit(
        self,
        order_id: int,
        side: str,
        price: int,
        volume: int,
        *,
        order_type: str = "limit",
        team: int | None = None,
        instrument: int = 0,
    ) -> list[F]:
        """Process one order and return its fills. ``side`` is "bid" or "ask".

        Each order is its own team unless ``team`` is given.

        The volume cancelled instead of resting is in ``cancelled_of[order_id]``.
        """
        return list(
            self.process(
                order_id,
                side,
                price,
                volume,
                order_type=order_type,
                team=team,
                instrument=instrument,
            ).fills
        )

    def process(
        self,
        order_id: int,
        side: str,
        price: int,
        volume: int,
        *,
        order_type: str = "limit",
        team: int | None = None,
        instrument: int = 0,
    ) -> Outcome:
        """Process one order and return its fills and cancelled volume.

        ``team`` defaults to the order's own id, so orders only meet their
        own team (self-trade prevention, design 4.7) when a test says so.
        """
        team = order_id if team is None else team
        self._arrival_seq += 1
        self.arrival_seq_of[order_id] = self._arrival_seq
        m = self.module
        self.instruments_seen.add(instrument)
        order = m.Order(
            order_id=order_id,
            team_id=team,
            instrument_id=instrument,
            side=m.Side.BID if side == "bid" else m.Side.ASK,
            order_type=m.OrderType.LIMIT if order_type == "limit" else m.OrderType.IOC,
            price_ticks=price,
            volume=volume,
            remaining_volume=volume,
            arrival_seq=self._arrival_seq,
        )
        outcome = _outcome(self.engine.process(order))
        self.cancelled_of[order_id] = outcome.cancelled
        return outcome

    def replace(self, order_id: int, price: int, volume: int) -> Outcome | None:
        """Replace a resting order (design 4.6); ``None`` if it is not resting.

        A fresh arrival sequence is always offered; the engine uses it only
        if the order loses priority, so ``arrival_seq_of`` is updated only then.
        """
        self._arrival_seq += 1
        offered = self._arrival_seq
        raw = self.engine.replace(order_id, price, volume, offered)
        if raw is None:
            return None
        outcome = _outcome(raw)
        if any(
            r.order_id == order_id and r.arrival_seq == offered
            for b in self._all_books()
            for r in (*b.bids, *b.asks)
        ):
            self.arrival_seq_of[order_id] = offered
        self.last_offered_seq = offered
        return outcome

    def best_price(self, side: str, instrument: int = 0) -> int | None:
        m = self.module
        return self.engine.best_price(
            instrument, m.Side.BID if side == "bid" else m.Side.ASK
        )

    def cancel(self, order_id: int) -> int | None:
        return self.engine.cancel(order_id)

    def _all_books(self) -> list[B]:
        return [self.book(i) for i in self.instruments_seen]

    def book(self, instrument: int = 0) -> B:
        snap = self.engine.snapshot(instrument)
        return B(_side(snap.bids), _side(snap.asks))


def _fill(f) -> F:
    return F(
        f.maker_order_id, f.taker_order_id, f.instrument_id, f.price_ticks, f.volume
    )


def _outcome(raw) -> Outcome:
    """A ``ProcessResult``, or (before R1b) a bare list of fills."""
    if isinstance(raw, list):  # pre-D47 engine; goes after R1b
        return Outcome(tuple(_fill(f) for f in raw), None)
    return Outcome(tuple(_fill(f) for f in raw.fills), raw.cancelled_volume)


def _side(orders) -> tuple[R, ...]:
    return tuple(
        R(o.order_id, o.team_id, o.price_ticks, o.remaining_volume, o.arrival_seq)
        for o in orders
    )
