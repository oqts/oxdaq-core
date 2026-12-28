"""The engine as spec 3.1 amends it: R1b. design 4.5 to 4.7, D47 to D49.

Every test here is marked ``r1b``. Run them with::

    uv run pytest tests/engine -m r1b

A ladder, like ``test_book.py``, in the order the engine is easiest to amend:

0. ``test_the_engine_has_the_spec31_interface``  the new names exist. While it
   fails, the rest of this file skips
1. ``TestProcessResult``  ``process`` says what it cancelled instead of resting
2. ``TestBestPrice``      the best resting price on one side, or ``None``
3. ``TestSelfTrade``      a team never trades with itself: cancel newest (4.7)
4. ``TestReplace``        a size cut keeps priority; anything else re-enters (4.6)
5. ``test_streams.py``, the ``r1b`` stream test: every step of random streams
   with replaces and shared teams

``F`` is a fill ``(maker, taker, instrument, price, volume)``; ``R`` a resting
order ``(order_id, team, price, remaining, arrival_seq)``.
"""

import pytest

from tests.engine.driver import Driver, F, Outcome, R, spec31_missing

pytestmark = pytest.mark.r1b


def ids(side) -> list[int]:
    return [r.order_id for r in side]


def test_the_engine_has_the_spec31_interface(engine: Driver) -> None:
    missing = spec31_missing(engine.module, engine.engine)
    if missing:
        pytest.fail(
            "spec 3.1 (D47 to D49): write " + ", ".join(missing) + " (design 4.5)",
            pytrace=False,
        )


class TestProcessResult:
    """design 4.5: ``process`` returns ``ProcessResult(fills, cancelled_volume)``."""

    def test_process_returns_a_process_result(self, engine: Driver) -> None:
        m = engine.module
        raw = engine.engine.process(
            m.Order(
                order_id=1,
                team_id=1,
                instrument_id=0,
                side=m.Side.BID,
                order_type=m.OrderType.LIMIT,
                price_ticks=100,
                volume=5,
                remaining_volume=5,
                arrival_seq=1,
            )
        )
        assert isinstance(raw, m.ProcessResult)
        assert list(raw.fills) == []
        assert raw.cancelled_volume == 0

    def test_a_resting_limit_order_cancels_nothing(self, engine: Driver) -> None:
        assert engine.process(1, "bid", 100, 5) == Outcome((), 0)

    def test_a_limit_remainder_rests_and_cancels_nothing(self, engine: Driver) -> None:
        engine.submit(1, "ask", 100, 3)
        assert engine.process(2, "bid", 100, 10) == Outcome((F(1, 2, 0, 100, 3),), 0)

    def test_an_ioc_that_crosses_nothing_cancels_all_of_it(
        self, engine: Driver
    ) -> None:
        assert engine.process(1, "bid", 100, 5, order_type="ioc") == Outcome((), 5)

    def test_an_ioc_remainder_is_reported_as_cancelled(self, engine: Driver) -> None:
        engine.submit(1, "ask", 100, 3)
        assert engine.process(2, "bid", 100, 10, order_type="ioc") == Outcome(
            (F(1, 2, 0, 100, 3),), 7
        )

    def test_a_fully_filled_ioc_cancels_nothing(self, engine: Driver) -> None:
        engine.submit(1, "ask", 100, 5)
        assert engine.process(2, "bid", 100, 5, order_type="ioc") == Outcome(
            (F(1, 2, 0, 100, 5),), 0
        )


class TestBestPrice:
    """design 4.5: ``best_price(instrument_id, side)``, for the post-only check."""

    def test_an_empty_book_has_no_best_price(self, engine: Driver) -> None:
        assert engine.best_price("bid") is None
        assert engine.best_price("ask") is None

    def test_an_instrument_never_traded_has_no_best_price(self, engine: Driver) -> None:
        engine.submit(1, "bid", 100, 5, instrument=0)
        assert engine.best_price("bid", instrument=9) is None

    def test_the_best_bid_is_the_highest(self, engine: Driver) -> None:
        for oid, price in [(1, 99), (2, 101), (3, 100)]:
            engine.submit(oid, "bid", price, 1)
        assert engine.best_price("bid") == 101
        assert engine.best_price("ask") is None

    def test_the_best_ask_is_the_lowest(self, engine: Driver) -> None:
        for oid, price in [(1, 103), (2, 101), (3, 102)]:
            engine.submit(oid, "ask", price, 1)
        assert engine.best_price("ask") == 101

    def test_it_follows_cancels_and_fills(self, engine: Driver) -> None:
        engine.submit(1, "ask", 100, 2)
        engine.submit(2, "ask", 101, 2)
        engine.submit(3, "ask", 102, 2)
        engine.cancel(1)
        assert engine.best_price("ask") == 101
        engine.submit(4, "bid", 101, 2)
        assert engine.best_price("ask") == 102

    def test_it_is_per_instrument(self, engine: Driver) -> None:
        engine.submit(1, "bid", 100, 1, instrument=0)
        engine.submit(2, "bid", 200, 1, instrument=1)
        assert engine.best_price("bid", instrument=0) == 100
        assert engine.best_price("bid", instrument=1) == 200

    def test_it_changes_nothing(self, engine: Driver) -> None:
        engine.submit(1, "bid", 100, 5)
        before = engine.book()
        engine.best_price("bid")
        assert engine.book() == before


class TestSelfTrade:
    """design 4.7: matching stops at the team's own resting order; the
    incoming remainder is cancelled (cancel newest). Fills before it stand."""

    def test_an_order_that_would_only_trade_with_its_own_team_is_cancelled(
        self, engine: Driver
    ) -> None:
        engine.submit(1, "ask", 100, 5, team=7)
        before = engine.book()
        assert engine.process(2, "bid", 100, 5, team=7) == Outcome((), 5)
        assert engine.book() == before

    def test_the_own_resting_order_is_untouched(self, engine: Driver) -> None:
        engine.submit(1, "ask", 100, 5, team=7)
        engine.submit(2, "bid", 101, 3, team=7)
        assert engine.book().asks == (R(1, 7, 100, 5, engine.arrival_seq_of[1]),)

    def test_a_limit_remainder_does_not_rest_after_a_self_trade_stop(
        self, engine: Driver
    ) -> None:
        engine.submit(1, "ask", 100, 5, team=7)
        engine.submit(2, "bid", 100, 8, team=7)
        assert ids(engine.book().bids) == []

    def test_fills_ahead_of_the_own_order_stand(self, engine: Driver) -> None:
        engine.submit(1, "ask", 100, 2, team=3)
        engine.submit(2, "ask", 100, 2, team=7)
        engine.submit(3, "ask", 100, 2, team=3)
        assert engine.process(4, "bid", 100, 6, team=7) == Outcome(
            (F(1, 4, 0, 100, 2),), 4
        )
        assert ids(engine.book().asks) == [2, 3]

    def test_matching_stops_at_the_own_order_even_if_better_liquidity_follows(
        self, engine: Driver
    ) -> None:
        """Other teams' orders behind the own order are not reached."""
        engine.submit(1, "ask", 100, 2, team=3)
        engine.submit(2, "ask", 101, 2, team=7)
        engine.submit(3, "ask", 102, 2, team=3)
        assert engine.process(4, "bid", 102, 6, team=7) == Outcome(
            (F(1, 4, 0, 100, 2),), 4
        )
        assert ids(engine.book().asks) == [2, 3]
        assert ids(engine.book().bids) == []

    def test_an_ioc_stopped_by_its_own_team_cancels_its_remainder(
        self, engine: Driver
    ) -> None:
        engine.submit(1, "bid", 100, 2, team=3)
        engine.submit(2, "bid", 100, 5, team=9)
        assert engine.process(3, "ask", 100, 6, order_type="ioc", team=9) == Outcome(
            (F(1, 3, 0, 100, 2),), 4
        )

    def test_an_own_order_that_does_not_cross_is_no_obstacle(
        self, engine: Driver
    ) -> None:
        engine.submit(1, "ask", 101, 5, team=7)
        assert engine.process(2, "bid", 100, 5, team=7) == Outcome((), 0)
        assert ids(engine.book().bids) == [2]

    def test_other_teams_still_trade_with_the_own_order(self, engine: Driver) -> None:
        engine.submit(1, "ask", 100, 5, team=7)
        assert engine.submit(2, "bid", 100, 5, team=8) == [F(1, 2, 0, 100, 5)]

    def test_self_trade_prevention_is_per_instrument(self, engine: Driver) -> None:
        engine.submit(1, "ask", 100, 5, team=7, instrument=0)
        assert engine.process(2, "bid", 100, 5, team=7, instrument=1) == Outcome((), 0)


class TestReplace:
    """design 4.6: a size cut at the same price keeps priority; a price change
    or size increase re-enters with the new arrival sequence and may match."""

    @pytest.fixture
    def queue(self, engine: Driver) -> Driver:
        """Three bids at 100 (ids 1, 2, 3, in that priority) and an ask at 103."""
        for oid in (1, 2, 3):
            engine.submit(oid, "bid", 100, 5)
        engine.submit(9, "ask", 103, 5, team=99)
        return engine

    def test_a_size_cut_keeps_priority(self, queue: Driver) -> None:
        seq = queue.arrival_seq_of[1]
        assert queue.replace(1, 100, 2) == Outcome((), 0)
        assert queue.book().bids[0] == R(1, 1, 100, 2, seq)

    def test_a_size_increase_goes_to_the_back(self, queue: Driver) -> None:
        assert queue.replace(1, 100, 8) == Outcome((), 0)
        bids = queue.book().bids
        assert ids(bids) == [2, 3, 1]
        assert bids[-1] == R(1, 1, 100, 8, queue.last_offered_seq)

    def test_a_price_change_takes_a_new_arrival_sequence(self, queue: Driver) -> None:
        queue.replace(2, 101, 5)
        bids = queue.book().bids
        assert bids[0] == R(2, 2, 101, 5, queue.last_offered_seq)
        assert ids(bids) == [2, 1, 3]

    def test_a_worse_price_goes_behind_that_level(self, queue: Driver) -> None:
        queue.submit(4, "bid", 99, 5)
        queue.replace(1, 99, 5)
        assert ids(queue.book().bids) == [2, 3, 4, 1]

    def test_moving_away_and_back_loses_the_place(self, queue: Driver) -> None:
        queue.replace(1, 99, 5)
        queue.replace(1, 100, 5)
        assert ids(queue.book().bids) == [2, 3, 1]

    def test_no_change_is_a_no_op(self, queue: Driver) -> None:
        before = queue.book()
        assert queue.replace(1, 100, 5) == Outcome((), 0)
        assert queue.book() == before

    def test_a_replace_that_crosses_matches_at_the_resting_price(
        self, queue: Driver
    ) -> None:
        """The re-entered order is an incoming order: it may take liquidity."""
        assert queue.replace(3, 104, 7) == Outcome((F(9, 3, 0, 103, 5),), 0)
        book = queue.book()
        assert book.asks == ()
        assert book.bids[0] == R(3, 3, 104, 2, queue.last_offered_seq)

    def test_a_replace_that_fills_completely_leaves_the_book(
        self, queue: Driver
    ) -> None:
        assert queue.replace(3, 103, 5) == Outcome((F(9, 3, 0, 103, 5),), 0)
        assert ids(queue.book().bids) == [1, 2]
        assert queue.cancel(3) is None

    def test_a_replace_into_its_own_team_is_cancelled(self, engine: Driver) -> None:
        """Self-trade prevention applies to re-entries too (design 4.7)."""
        engine.submit(1, "ask", 101, 5, team=7)
        engine.submit(2, "bid", 99, 5, team=7)
        assert engine.replace(2, 101, 5) == Outcome((), 5)
        assert ids(engine.book().bids) == []
        assert ids(engine.book().asks) == [1]
        assert engine.cancel(2) is None

    def test_a_partly_filled_order_cut_further_keeps_priority(
        self, queue: Driver
    ) -> None:
        queue.submit(10, "ask", 100, 3, team=99)  # takes 3 from order 1
        assert queue.book().bids[0].remaining == 2
        queue.replace(1, 100, 1)
        assert queue.book().bids[0] == R(1, 1, 100, 1, queue.arrival_seq_of[1])

    def test_a_partly_filled_order_replaced_with_what_remains_is_a_no_op(
        self, queue: Driver
    ) -> None:
        queue.submit(10, "ask", 100, 3, team=99)  # leaves 2 of order 1's 5
        before = queue.book()
        assert queue.replace(1, 100, 2) == Outcome((), 0)
        assert queue.book() == before

    @pytest.mark.parametrize("volume", [4, 5, 6])
    def test_a_partly_filled_order_made_larger_goes_to_the_back(
        self, queue: Driver, volume: int
    ) -> None:
        """Larger than what remains is an increase, even if it is no larger than
        the order's original volume (design 4.5: ``volume`` is the new remaining)."""
        queue.submit(10, "ask", 100, 3, team=99)  # leaves 2 of order 1's 5
        assert queue.replace(1, 100, volume) == Outcome((), 0)
        bids = queue.book().bids
        assert ids(bids) == [2, 3, 1]
        assert bids[-1] == R(1, 1, 100, volume, queue.last_offered_seq)

    def test_replace_finds_an_order_on_any_instrument(self, engine: Driver) -> None:
        engine.submit(1, "ask", 200, 7, instrument=3)
        engine.replace(1, 200, 4)
        assert engine.book(3).asks[0].remaining == 4

    def test_the_order_keeps_its_id(self, queue: Driver) -> None:
        queue.replace(1, 102, 5)
        assert queue.book().bids[0].order_id == 1

    @pytest.mark.parametrize("gone", ["unknown", "filled", "cancelled", "ioc"])
    def test_replacing_an_order_that_is_not_resting_returns_none(
        self, engine: Driver, gone: str
    ) -> None:
        engine.submit(1, "ask", 100, 5, team=99)
        if gone == "filled":
            engine.submit(2, "bid", 100, 5)
        elif gone == "cancelled":
            engine.submit(2, "bid", 99, 5)
            engine.cancel(2)
        elif gone == "ioc":
            engine.submit(2, "bid", 100, 2, order_type="ioc")
        before = engine.book()
        assert engine.replace(2, 100, 3) is None
        assert engine.book() == before

    @pytest.mark.parametrize(("price", "volume"), [(100, 0), (100, -1), (0, 5)])
    def test_a_price_or_volume_below_one_is_refused(
        self, queue: Driver, price: int, volume: int
    ) -> None:
        """Replacing to zero is a cancel, sent as one by the order loop (4.6)."""
        before = queue.book()
        with pytest.raises(ValueError):
            queue.replace(1, price, volume)
        assert queue.book() == before
