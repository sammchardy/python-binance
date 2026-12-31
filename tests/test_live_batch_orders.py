"""Batch orders and recovery, against Binance demo trading and public streams"""

import asyncio

import pytest

from binance.exceptions import BinanceAPIException
from binance.ws.depthcache import DepthCacheManager
from binance.ws.streams import BinanceSocketManager

SYMBOL = "LTCUSDT"
COIN_SYMBOL = "BTCUSD_PERP"


def _orders(client, coin=False):
    """Two orders far below the market, so that they do not fill"""
    if coin:
        ticker = client.futures_coin_symbol_ticker(symbol=COIN_SYMBOL)[0]
        price, quantity, symbol = round(float(ticker["price"]) * 0.8), 1, COIN_SYMBOL
    else:
        ticker = client.futures_symbol_ticker(symbol=SYMBOL)
        price, quantity, symbol = round(float(ticker["price"]) * 0.8, 1), 1, SYMBOL
    return [
        {
            "symbol": symbol,
            "side": "BUY",
            "type": "LIMIT",
            "timeInForce": "GTC",
            "quantity": quantity,
            "price": str(price),
            "reduceOnly": False,
        }
        for _ in range(2)
    ]


@pytest.mark.parametrize("coin", [False, True])
def test_batch_orders_round_trip(demoClient, coin):
    prefix = "futures_coin_" if coin else "futures_"
    place = getattr(demoClient, prefix + "place_batch_order")
    cancel = getattr(demoClient, prefix + "cancel_orders")
    orders = _orders(demoClient, coin)
    symbol = orders[0]["symbol"]
    sent = [dict(order) for order in orders]

    first = place(batchOrders=orders, recvWindow=6000)
    assert all("orderId" in order for order in first), first
    assert orders == sent
    # the same list can be sent again, every order gets its own id
    second = place(batchOrders=orders)
    assert all("orderId" in order for order in second), second

    for param, field, placed in (
        ("orderIdList", "orderId", first),
        ("origClientOrderIdList", "clientOrderId", second),
    ):
        ids = [order[field] for order in placed]
        canceled = cancel(symbol=symbol, **{param: ids})
        assert [order.get("status") for order in canceled] == ["CANCELED"] * 2


@pytest.mark.asyncio
@pytest.mark.parametrize("coin", [False, True])
async def test_batch_orders_round_trip_async(demoClientAsync, demoClient, coin):
    prefix = "futures_coin_" if coin else "futures_"
    orders = _orders(demoClient, coin)
    placed = await getattr(demoClientAsync, prefix + "place_batch_order")(
        batchOrders=orders, recvWindow=6000
    )
    assert all("orderId" in order for order in placed), placed
    canceled = await getattr(demoClientAsync, prefix + "cancel_orders")(
        symbol=orders[0]["symbol"], orderIdList=[order["orderId"] for order in placed]
    )
    assert [order.get("status") for order in canceled] == ["CANCELED"] * 2


def test_recv_window_of_the_caller_is_sent(demoClient):
    assert demoClient.get_account(recvWindow=5000)
    # Binance accepts at most 60000
    with pytest.raises(BinanceAPIException) as e:
        demoClient.get_account(recvWindow=60001)
    assert e.value.code == -1131


@pytest.mark.asyncio
async def test_get_all_tickers_with_symbol(demoClientAsync):
    tickers = await demoClientAsync.get_all_tickers(symbol="BTCUSDT")
    assert [ticker["symbol"] for ticker in tickers] == ["BTCUSDT"]


def test_monthly_klines_over_several_pages(liveClient):
    klines = liveClient.get_historical_klines(
        "BTCUSDT", "1M", "1 Jan 2024", "1 Dec 2024", limit=3
    )
    assert len(klines) == 3
    paged = list(
        liveClient.get_historical_klines_generator(
            "BTCUSDT", "1M", "1 Jan 2024", "1 Dec 2024", limit=3
        )
    )
    assert len(paged) == 12
    opened = [kline[0] for kline in paged]
    assert opened == sorted(set(opened))


def test_kline_at_the_end_of_a_page_boundary(liveClient):
    start, hour = 1704067200000, 3600000
    for pages in (1, 2):
        end = start + pages * 5 * hour
        klines = list(
            liveClient.get_historical_klines_generator(
                "BTCUSDT", "1h", start, end, limit=5
            )
        )
        assert klines[-1][0] == end


@pytest.mark.asyncio
async def test_ws_api_survives_an_error_without_id(demoClientAsync):
    assert await demoClientAsync.ws_ping() is not None
    ws_api = demoClientAsync.ws_api
    await ws_api.ws.send('{"id": null, "method": "ping"')
    await asyncio.sleep(2)
    assert await asyncio.wait_for(demoClientAsync.ws_ping(), 15) is not None


@pytest.mark.asyncio
async def test_all_market_sockets_are_separate(liveClientAsync):
    bm = BinanceSocketManager(liveClientAsync)
    async with bm.futures_ticker_socket() as usd_m, bm.futures_coin_ticker_socket() as coin_m:
        usd_msg = await asyncio.wait_for(usd_m.recv(), 20)
        coin_msg = await asyncio.wait_for(coin_m.recv(), 20)
    usd_symbols = {ticker["s"] for ticker in usd_msg["data"]}
    coin_symbols = {ticker["s"] for ticker in coin_msg["data"]}
    assert any(symbol.endswith("USDT") for symbol in usd_symbols)
    assert coin_symbols and all("USD_" in symbol for symbol in coin_symbols)


@pytest.mark.asyncio
async def test_time_unit_with_multiplex_and_reopened_sockets(liveClientAsync):
    liveClientAsync.TIME_UNIT = "MICROSECOND"
    bm = BinanceSocketManager(liveClientAsync)
    async with bm.multiplex_socket(["btcusdt@trade", "ethusdt@trade"]) as socket:
        msg = await asyncio.wait_for(socket.recv(), 20)
    assert len(str(msg["data"]["E"])) == 16
    for _ in range(2):
        async with bm.trade_socket("BTCUSDT") as socket:
            msg = await asyncio.wait_for(socket.recv(), 20)
        assert len(str(msg["E"])) == 16


@pytest.mark.asyncio
async def test_depth_cache_matches_order_book(liveClientAsync):
    requests = []
    get_order_book = liveClientAsync.get_order_book

    async def counted(**params):
        requests.append(params)
        return await get_order_book(**params)

    liveClientAsync.get_order_book = counted
    async with DepthCacheManager(
        liveClientAsync, symbol="BTCUSDT", limit=1000, ws_interval=100
    ) as manager:
        states = {}
        for _ in range(100):
            cache = await manager.recv()
            states[manager._last_update_id] = (cache.get_bids()[:10], cache.get_asks()[:10])
            assert states[manager._last_update_id][0][0][0] < states[manager._last_update_id][1][0][0]
            if len(states) == 50:
                book_task = asyncio.ensure_future(get_order_book(symbol="BTCUSDT", limit=10))
        book = await book_task
    # one snapshot at the start, updates are sequential after that
    assert len(requests) <= 2
    before = max(i for i in states if i <= book["lastUpdateId"])
    after = min((i for i in states if i >= book["lastUpdateId"]), default=before)
    best = float(book["bids"][0][0])
    spread = [states[before][0][0][0], states[after][0][0][0]]
    assert min(spread) * 0.9995 <= best <= max(spread) * 1.0005
