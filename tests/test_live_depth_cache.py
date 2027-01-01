"""The sorted depth cache against the full order book of Binance"""

import asyncio

import pytest

from binance.ws.depthcache import DepthCache, DepthCacheManager


@pytest.mark.asyncio
async def test_live_book_is_sorted_and_complete(liveClientAsync):
    async with DepthCacheManager(
        liveClientAsync, symbol="BTCUSDT", limit=5000, ws_interval=100
    ) as manager:
        for _ in range(50):
            cache = await asyncio.wait_for(manager.recv(), 30)
            bids, asks = cache.get_bids(), cache.get_asks()
            assert bids == DepthCache.sort_depth(dict(cache._bids), reverse=True)
            assert asks == DepthCache.sort_depth(dict(cache._asks))
            assert cache.get_bids(limit=5) == bids[:5]
            assert cache.get_asks(limit=5) == asks[:5]
            assert bids[0][0] < asks[0][0]
