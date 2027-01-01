import copy
import pickle
import random
import threading
from binance.ws.depthcache import DepthCache
from decimal import Decimal
import pytest

TEST_SYMBOL = "BNBBTC"


@pytest.fixture
def fresh_cache():
    return DepthCache(TEST_SYMBOL, Decimal)


def test_add_bids(fresh_cache):
    """Verify basic functionality for adding a bid to the cache"""
    high_bid = [0.111, 489]
    mid_bid = [0.018, 300]
    low_bid = [0.001, 100]
    for bid in [high_bid, low_bid, mid_bid]:
        fresh_cache.add_bid(bid)

    bids = fresh_cache.get_bids()

    assert len(bids) == 3

    assert bids == sorted(bids, reverse=True)

    assert isinstance(bids[0][0], Decimal)
    assert isinstance(bids[0][1], Decimal)


def test_add_asks(fresh_cache):
    """Verify basic functionality for adding an ask to the cache"""
    high_ask = [0.111, 489]
    mid_ask = [0.018, 300]
    low_ask = [0.001, 100]

    for ask in [high_ask, low_ask, mid_ask]:
        fresh_cache.add_ask(ask)

    asks = fresh_cache.get_asks()

    # Three asks should be in the cache
    assert len(asks) == 3

    # Lowest ask price should be first (ascending order)
    assert asks == sorted(asks)

    assert isinstance(asks[0][0], Decimal)
    assert isinstance(asks[0][1], Decimal)


@pytest.mark.parametrize("conv_type", [float, Decimal])
def test_order_matches_full_sort_after_random_updates(conv_type):
    """Reading between updates must give the same book as sorting it from scratch"""
    rng = random.Random(1)
    cache = DepthCache(TEST_SYMBOL, conv_type)
    expected = {"bids": {}, "asks": {}}
    for step in range(300):
        # a few big batches take the path that sorts everything
        for _ in range(1500 if step % 100 == 0 else rng.randrange(20)):
            price = f"{rng.randrange(1, 3000) / 100:.8f}"
            quantity = rng.choice(["0.00000000", f"{rng.randrange(1, 99)}.00000000"])
            side = rng.choice(["bids", "asks"])
            getattr(cache, f"add_{side[:-1]}")([price, quantity])
            expected[side].pop(price, None)
            if quantity != "0.00000000":
                expected[side][price] = quantity
        bids = DepthCache.sort_depth(expected["bids"], True, conv_type)
        asks = DepthCache.sort_depth(expected["asks"], False, conv_type)
        assert cache.get_bids(limit=5) == bids[:5]
        assert cache.get_asks(limit=5) == asks[:5]
        assert cache.get_bids() == bids
        assert cache.get_asks() == asks


def test_limit(fresh_cache):
    for price in ("1.0", "3.0", "2.0"):
        fresh_cache.add_bid([price, "1.0"])
        fresh_cache.add_ask([price, "1.0"])
    assert [level[0] for level in fresh_cache.get_bids(limit=2)] == [3, 2]
    assert [level[0] for level in fresh_cache.get_asks(limit=2)] == [1, 2]
    assert len(fresh_cache.get_bids(limit=10)) == 3
    assert fresh_cache.get_bids(limit=0) == []


def test_changing_returned_levels_does_not_change_cache(fresh_cache):
    fresh_cache.add_bid(["1.0", "1.0"])
    bids = fresh_cache.get_bids()
    bids[0][0] = 5
    bids.clear()
    assert fresh_cache.get_bids() == [[1, 1]]


def test_side_replaced_by_list(fresh_cache):
    """Partial depth streams assign the received lists directly"""
    fresh_cache.add_bid(["9.0", "1.0"])
    fresh_cache.get_bids()
    fresh_cache._bids = [["1.0", "5.0"], ["2.0", "6.0"]]
    assert fresh_cache.get_bids() == [[2, 6], [1, 5]]
    assert fresh_cache.get_bids(limit=1) == [[2, 6]]


@pytest.mark.parametrize(
    "duplicate", [copy.deepcopy, lambda c: pickle.loads(pickle.dumps(c))]
)
def test_copies_are_independent(fresh_cache, duplicate):
    fresh_cache.add_bid(["1.0", "1.0"])
    fresh_cache.get_bids()
    other = duplicate(fresh_cache)
    other.add_bid(["2.0", "1.0"])
    assert other.get_bids() == [[2, 1], [1, 1]]
    assert fresh_cache.get_bids() == [[1, 1]]


def test_reading_while_another_thread_updates():
    cache = DepthCache(TEST_SYMBOL)
    done = threading.Event()

    def update():
        rng = random.Random(2)
        for _ in range(20000):
            price = f"{rng.randrange(1, 500)}.0"
            cache.add_bid([price, rng.choice(["0.00000000", "1.0"])])
        done.set()

    thread = threading.Thread(target=update)
    thread.start()
    while not done.is_set():
        prices = [level[0] for level in cache.get_bids()]
        assert prices == sorted(set(prices), reverse=True)
    thread.join()
    assert cache.get_bids() == DepthCache.sort_depth(cache._bids, reverse=True)


def test_unread_book_does_not_collect_changes_forever():
    cache = DepthCache(TEST_SYMBOL)
    for price in range(1, 5000):
        cache.add_bid([f"{price}.0", "1.0"])
        cache.add_bid([f"{price}.0", "0.00000000"])
    cache.add_bid(["7.0", "1.0"])
    assert cache._bids._changed is None
    assert cache.get_bids() == [[7.0, 1.0]]


def test_reads_after_many_and_few_changes(fresh_cache):
    """A read sorts everything or only moves the changes, with the same result"""
    model = {}
    for changes in (3, 600, 2, 0, 501, 500, 1):
        for i in range(changes):
            price, quantity = str(1000 + i % 550), str((i + changes) % 3 or "0.00000000")
            fresh_cache.add_ask([price, quantity])
            model[price] = quantity
            if quantity == "0.00000000":
                del model[price]
        expected = sorted([Decimal(p), Decimal(q)] for p, q in model.items())
        assert fresh_cache.get_asks() == expected
