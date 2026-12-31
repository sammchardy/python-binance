from binance.ws.depthcache import DepthCache, DepthCacheManager
from decimal import Decimal
import pytest
from unittest.mock import AsyncMock, MagicMock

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


@pytest.mark.asyncio
@pytest.mark.parametrize("first_update_id", [98, 101])
async def test_depth_cache_accepts_update_covering_next_id(first_update_id):
    """An update can overlap the REST snapshot rather than start at its next ID."""
    client = MagicMock()
    client.get_order_book = AsyncMock(
        return_value={
            "lastUpdateId": 100,
            "bids": [["1.0", "3"], ["0.9", "4"]],
            "asks": [["1.1", "5"]],
        }
    )
    socket = AsyncMock()
    socket.recv.side_effect = [
        {"U": first_update_id, "u": 102, "b": [["1.0", "6"]], "a": [], "E": 1},
        {"U": 101, "u": 102, "b": [["1.0", "9"]], "a": [], "E": 2},
        {"U": 103, "u": 104, "b": [], "a": [["1.1", "7"]], "E": 3},
    ]
    bm = MagicMock()
    bm.depth_socket.return_value = socket

    async with DepthCacheManager(client, TEST_SYMBOL, bm=bm) as manager:
        cache = await manager.recv()
        assert cache.get_bids() == [[1.0, 6.0], [0.9, 4.0]]
        assert cache.get_asks() == [[1.1, 5.0]]
        assert cache.update_time == 1
        client.get_order_book.assert_awaited_once()

        # Ignore the stale duplicate and apply the next sequential event.
        cache = await manager.recv()
        assert cache.get_bids() == [[1.0, 6.0], [0.9, 4.0]]
        assert cache.get_asks() == [[1.1, 7.0]]
        assert cache.update_time == 3
        client.get_order_book.assert_awaited_once()


@pytest.mark.asyncio
async def test_depth_cache_resyncs_when_update_starts_after_next_id():
    client = MagicMock()
    client.get_order_book = AsyncMock(
        side_effect=[
            {"lastUpdateId": 100, "bids": [["1.0", "3"]], "asks": []},
            {"lastUpdateId": 104, "bids": [["0.9", "4"]], "asks": []},
        ]
    )
    socket = AsyncMock()
    socket.recv.return_value = {
        "U": 105,
        "u": 106,
        "b": [["1.0", "6"]],
        "a": [],
        "E": 1,
    }
    bm = MagicMock()
    bm.depth_socket.return_value = socket

    async with DepthCacheManager(client, TEST_SYMBOL, bm=bm) as manager:
        cache = await manager.recv()
        assert cache.get_bids() == [[1.0, 6.0], [0.9, 4.0]]
        assert client.get_order_book.await_count == 2
