"""User-reported issues, against Binance demo trading and public market data"""

import asyncio
import queue
import time
from datetime import datetime
from decimal import Decimal

import pytest

from binance.enums import HistoricalKlinesType
from binance.exceptions import BinanceAPIException
from binance.ws.depthcache import FuturesDepthCacheManager
from binance.ws.streams import BinanceSocketManager, ThreadedWebsocketManager

from .conftest import proxy

DAY = 24 * 60 * 60 * 1000


def _get_algo_order(client, algo_id):
    """A new order can take a second until it is readable"""
    for _ in range(10):
        try:
            return client.futures_get_algo_order(algoId=algo_id)
        except BinanceAPIException as e:
            if e.code != -2013:
                raise
            time.sleep(0.5)
    raise AssertionError(f"order {algo_id} can't be read")


def _trailing_stop(price):
    return {
        "symbol": "BTCUSDT",
        "side": "BUY",
        "type": "TRAILING_STOP_MARKET",
        "quantity": "0.002",
        "callbackRate": "1",
        "activationPrice": str(round(float(price) * 0.9)),
    }


@pytest.mark.parametrize("name", ["futures_create_order", "ws_futures_create_order"])
def test_trailing_stop_keeps_activation_price(demoClient, name):
    price = demoClient.futures_symbol_ticker(symbol="BTCUSDT")["price"]
    params = _trailing_stop(price)
    order = getattr(demoClient, name)(**params)
    try:
        placed = _get_algo_order(demoClient, order["algoId"])
        assert float(placed["activatePrice"]) == float(params["activationPrice"])
    finally:
        demoClient.futures_cancel_algo_order(algoId=order["algoId"])


@pytest.mark.parametrize("quantity", [0.00009, Decimal("0.00009"), Decimal("9E-5")])
def test_small_numbers_are_accepted(demoClient, quantity):
    price = float(demoClient.get_symbol_ticker(symbol="BTCUSDT")["price"])
    try:
        demoClient.create_test_order(
            symbol="BTCUSDT",
            side="BUY",
            type="LIMIT",
            timeInForce="GTC",
            price=round(price * 0.9),
            quantity=quantity,
        )
    except BinanceAPIException as e:
        # the order value can be below the minimum, depending on the price
        assert e.code == -1013 and "NOTIONAL" in e.message, e


def test_decimal_in_ws_api_request(demoClient):
    price = float(demoClient.futures_symbol_ticker(symbol="LTCUSDT")["price"])
    order = demoClient.ws_futures_create_order(
        symbol="LTCUSDT",
        side="BUY",
        type="LIMIT",
        timeInForce="GTC",
        quantity=Decimal(1),
        price=Decimal(str(round(price * 0.8, 1))),
    )
    canceled = demoClient.futures_cancel_order(symbol="LTCUSDT", orderId=order["orderId"])
    assert canceled["status"] == "CANCELED"


@pytest.mark.parametrize(
    "klines_type,symbol",
    [
        (HistoricalKlinesType.FUTURES_COIN, "BTCUSD_PERP"),
        (HistoricalKlinesType.FUTURES_COIN_MARK_PRICE, "BTCUSD_PERP"),
    ],
)
def test_historical_klines_over_200_days(liveClient, klines_type, symbol):
    klines = liveClient.get_historical_klines(
        symbol, "1d", datetime(2023, 1, 1), datetime(2024, 6, 30), klines_type=klines_type
    )
    opened = [kline[0] for kline in klines]
    assert opened == list(range(1672531200000, 1719705600000 + 1, DAY))


@pytest.mark.parametrize(
    "klines_type,symbol",
    [
        (HistoricalKlinesType.FUTURES_COIN_INDEX_PRICE, "BTCUSD"),
        (HistoricalKlinesType.FUTURES_INDEX_PRICE, "BTCUSDT"),
    ],
)
def test_historical_index_price_klines(liveClient, klines_type, symbol):
    klines = liveClient.get_historical_klines(
        symbol, "1d", datetime(2023, 1, 1), datetime(2024, 6, 30), klines_type=klines_type
    )
    opened = [kline[0] for kline in klines]
    # some days are missing in the data of the futures testnet
    assert len(opened) > 400
    assert opened == sorted(set(opened))
    assert opened[0] >= 1672531200000 and opened[-1] <= 1719705600000


def test_coin_historical_klines_from_before_the_listing(liveClient):
    klines = liveClient.get_historical_klines(
        "BTCUSD_PERP", "1h", 0, limit=5, klines_type=HistoricalKlinesType.FUTURES_COIN
    )
    opened = [kline[0] for kline in klines]
    assert len(opened) == 5 and opened[0] < 1598918400000
    assert [b - a for a, b in zip(opened, opened[1:])] == [3600000] * 4


@pytest.mark.asyncio
async def test_coin_historical_klines_over_200_days_async(liveClientAsync):
    klines = await liveClientAsync.get_historical_klines(
        "BTCUSD_PERP",
        "1d",
        "1 Jan 2023",
        "30 Jun 2024",
        klines_type=HistoricalKlinesType.FUTURES_COIN,
    )
    assert [kline[0] for kline in klines] == list(
        range(1672531200000, 1719705600000 + 1, DAY)
    )


def test_futures_klines_without_start(liveClient):
    assert len(liveClient.futures_historical_klines("BTCUSDT", "1h", limit=5)) == 5


@pytest.mark.asyncio
@pytest.mark.parametrize("limit,levels", [(5, 5), (10, 10), (20, 20), (500, 20)])
async def test_futures_depth_cache_limit(liveClientAsync, limit, levels):
    async with FuturesDepthCacheManager(
        liveClientAsync, symbol="BTCUSDT", limit=limit
    ) as manager:
        cache = await asyncio.wait_for(manager.recv(), 20)
    assert len(cache.get_bids()) == len(cache.get_asks()) == levels


@pytest.mark.asyncio
async def test_closing_a_quiet_socket_is_fast(demoClientAsync):
    # no message arrives on an account stream without activity
    async with BinanceSocketManager(demoClientAsync).futures_user_socket():
        await asyncio.sleep(1)
        start = time.monotonic()
    assert time.monotonic() - start < 3


def test_two_threaded_managers():
    """Each manager has its own event loop and delivers its own market"""
    received = [queue.Queue(), queue.Queue()]
    managers = [ThreadedWebsocketManager(https_proxy=proxy) for _ in received]
    try:
        for manager, symbol, messages in zip(managers, ("BTCUSDT", "ETHUSDT"), received):
            manager.start()
            manager.start_trade_socket(callback=messages.put, symbol=symbol)
        assert received[0].get(timeout=30)["s"] == "BTCUSDT"
        assert received[1].get(timeout=30)["s"] == "ETHUSDT"
    finally:
        for manager in managers:
            manager.stop()
    for manager in managers:
        manager.join(timeout=15)
        assert not manager.is_alive()


def test_threaded_account_socket_can_be_stopped():
    from .conftest import futures_api_key, futures_api_secret

    manager = ThreadedWebsocketManager(
        futures_api_key, futures_api_secret, https_proxy=proxy
    )
    manager._client_params["demo"] = True
    try:
        manager.start()
        name = manager.start_user_socket(callback=print)
        assert name
        time.sleep(3)
        manager.stop_socket(name)
        time.sleep(4)
        assert name not in manager._socket_running
    finally:
        manager.stop()
        manager.join(timeout=15)
