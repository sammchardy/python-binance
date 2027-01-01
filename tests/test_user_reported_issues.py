"""Regression tests for issues reported by users. None of them need network access."""

import asyncio
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs

import pytest
import requests_mock
import websockets
from aioresponses import aioresponses

from binance import AsyncClient, Client, ThreadedWebsocketManager
from binance.enums import HistoricalKlinesType
from binance.exceptions import ReadLoopClosed
from binance.helpers import convert_ts_str, format_number
from binance.ws.depthcache import (
    FuturesDepthCacheManager,
    ThreadedDepthCacheManager,
)
from binance.ws.reconnecting_websocket import ReconnectingWebsocket
from binance.ws.streams import BinanceSocketManager
from binance.ws.threaded_stream import ThreadedApiManager

DAY = 24 * 60 * 60 * 1000


@pytest.fixture
def ws_server():
    """Local websocket server, sends one message per connection and then stays quiet"""
    ready, state = threading.Event(), {}

    async def handler(connection):
        await connection.send('{"e": "hello"}')
        await connection.wait_closed()

    async def serve():
        state["stop"] = asyncio.Event()
        state["loop"] = asyncio.get_running_loop()
        async with websockets.serve(handler, "127.0.0.1", 0) as server:
            port = next(iter(server.sockets)).getsockname()[1]
            state["url"] = f"ws://127.0.0.1:{port}/"
            ready.set()
            await state["stop"].wait()

    thread = threading.Thread(target=lambda: asyncio.run(serve()), daemon=True)
    thread.start()
    assert ready.wait(5)
    yield state["url"]
    state["loop"].call_soon_threadsafe(state["stop"].set)
    thread.join(5)


@pytest.fixture
def offline_client():
    """Let managers create their client without calling Binance"""

    async def create(loop=None, **params):
        params.pop("https_proxy", None)
        return AsyncClient(loop=loop, **params)

    with patch.object(AsyncClient, "create", side_effect=create):
        yield


def wait_until(condition, timeout=5):
    end = time.time() + timeout
    while not condition():
        assert time.time() < end, "timed out"
        time.sleep(0.02)


# -- Threaded managers --


def test_managers_do_not_share_an_event_loop(offline_client, ws_server):
    """#1354, #1409, #1575: 'This event loop is already running'"""
    messages = [[], []]
    twms = [ThreadedWebsocketManager(), ThreadedWebsocketManager()]
    with patch.object(BinanceSocketManager, "STREAM_URL", ws_server):
        for twm, received in zip(twms, messages):
            twm.start()
            twm.start_kline_socket(callback=received.append, symbol="BNBBTC")
        # the main thread can still use its own loop
        loop = asyncio.new_event_loop()
        assert loop.run_until_complete(asyncio.sleep(0, "ok")) == "ok"
        loop.close()
        wait_until(lambda: all(messages))
    for twm in twms:
        twm.stop()
        twm.join(10)
        assert not twm.is_alive()


def test_socket_started_from_another_thread(offline_client, ws_server):
    """#1543: no messages when the socket is started from another thread"""
    received = []
    twm = ThreadedWebsocketManager()
    with patch.object(BinanceSocketManager, "STREAM_URL", ws_server):
        twm.start()
        thread = threading.Thread(
            target=twm.start_kline_socket, args=(received.append, "BNBBTC")
        )
        thread.start()
        thread.join()
        wait_until(lambda: received)
    twm.stop()
    twm.join(10)
    assert not twm.is_alive()


def test_connection_failure_reaches_callback_and_manager_stops(offline_client):
    """#1571, #1083: failed connections were silent and stop() never finished"""
    received = []
    twm = ThreadedWebsocketManager()
    with patch.object(BinanceSocketManager, "STREAM_URL", "ws://127.0.0.1:1/"):
        twm.start()
        twm.start_kline_socket(callback=received.append, symbol="BNBBTC")
        wait_until(lambda: received)
    assert received[0]["e"] == "error"
    assert received[0]["m"]
    twm.stop()
    twm.join(5)
    assert not twm.is_alive()


def test_stop_from_callback(offline_client, ws_server):
    """Stopping from a callback used to block the loop for 5 seconds"""
    stopped = []
    twm = ThreadedWebsocketManager()

    def callback(msg):
        start = time.time()
        twm.stop()
        stopped.append(time.time() - start)

    with patch.object(BinanceSocketManager, "STREAM_URL", ws_server):
        twm.start()
        twm.start_kline_socket(callback=callback, symbol="BNBBTC")
        twm.join(8)
    assert not twm.is_alive()
    assert stopped[0] < 1
    assert twm._client and twm._client.session.closed


def test_account_sockets_have_a_name(offline_client):
    """#964: account sockets returned None and could not be stopped"""
    twm = ThreadedWebsocketManager()

    async def listener(socket, path, callback):
        pass

    with patch.object(twm, "start_listener", listener):
        twm.start()
        names = [
            twm.start_user_socket(print),
            twm.start_margin_socket(print),
            twm.start_futures_user_socket(print),
            twm.start_isolated_margin_socket(print, "BNBBTC"),
            twm.start_isolated_margin_socket(print, "ETHBTC"),
        ]
        twm._socket_running.clear()
        twm.stop()
        twm.join(5)
    assert all(names)
    assert len(set(names)) == len(names)


class ClosedSocket:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def recv(self):
        raise ReadLoopClosed("closed")


@pytest.mark.asyncio
async def test_listener_ends_when_socket_gave_up():
    """#917: after the last reconnect the callback was called in an endless loop"""
    manager = ThreadedApiManager()
    manager._socket_running["path"] = True
    received = []
    await asyncio.wait_for(
        manager.start_listener(ClosedSocket(), "path", received.append), 2
    )
    assert [msg["type"] for msg in received] == ["ReadLoopClosed"]
    assert not manager._socket_running


@pytest.mark.asyncio
async def test_callback_error_does_not_end_the_stream():
    manager = ThreadedApiManager()
    manager._socket_running["path"] = True
    received = []

    class Socket(ClosedSocket):
        async def recv(self):
            return {"e": "value"}

    def callback(msg):
        received.append(msg)
        if len(received) == 2:
            manager.stop_socket("path")
        raise ValueError("bug in user code")

    await asyncio.wait_for(manager.start_listener(Socket(), "path", callback), 2)
    assert len(received) == 2


def test_sockets_with_the_same_path_get_their_own_name():
    manager = ThreadedApiManager()
    usd, coin = object(), object()
    assert manager._register_socket("!ticker@arr", usd) == "!ticker@arr"
    assert manager._register_socket("!ticker@arr", usd) == "!ticker@arr"
    assert manager._register_socket("!ticker@arr", coin) == "!ticker@arr#2"
    manager.stop_socket("!ticker@arr#2")
    assert manager._socket_running == {"!ticker@arr": True, "!ticker@arr#2": False}


def test_depth_cache_raises_when_client_fails():
    async def create(**params):
        raise ConnectionError("no network")

    dcm = ThreadedDepthCacheManager()
    with patch.object(AsyncClient, "create", side_effect=create):
        dcm.start()
        with pytest.raises(RuntimeError, match="failed to initialize"):
            dcm.start_depth_cache(print, "BNBBTC")
    dcm.join(5)
    assert not dcm.is_alive()


# -- Sockets --


@pytest.mark.asyncio
async def test_socket_closes_without_waiting_for_a_message(ws_server):
    """#1584: closing a quiet socket took up to 10 seconds"""
    socket = ReconnectingWebsocket(url=ws_server, path="test")
    async with socket:
        assert await socket.recv() == {"e": "hello"}
        await asyncio.sleep(0.05)
        start = time.time()
    assert time.time() - start < 2
    assert socket._handle_read_loop is None
    assert socket._queue.empty()


@pytest.mark.asyncio
async def test_socket_closes_while_reconnecting(ws_server):
    socket = ReconnectingWebsocket(url=ws_server, path="test")
    with patch.object(socket, "_get_reconnect_wait", return_value=30):
        await socket.connect()
        await socket.recv()
        socket._reconnect()
        assert socket.ws
        await socket.ws.close()
        await asyncio.sleep(0.2)
        await asyncio.wait_for(socket.close(), 2)


@pytest.mark.parametrize(
    "limit, depth",
    [(5, 5), (10, 10), (15, 20), (20, 20), (50, 20), (None, 10)],
)
@pytest.mark.asyncio
async def test_futures_depth_cache_limit(limit, depth):
    """#1210, #1237, #1257: limit was ignored"""
    client = AsyncClient()
    try:
        dcm = FuturesDepthCacheManager(client, "BTCUSDT", limit=limit)
        assert dcm._get_socket()._path == f"btcusdt@depth{depth}"
    finally:
        await client.close_connection()


@pytest.mark.asyncio
async def test_depth_cache_recv_raises_when_socket_gave_up():
    client = AsyncClient()
    try:
        dcm = FuturesDepthCacheManager(client, "BTCUSDT")
        dcm._socket = ClosedSocket()
        with pytest.raises(ReadLoopClosed):
            await asyncio.wait_for(dcm.recv(), 2)
    finally:
        await client.close_connection()


# -- Request params --


@pytest.mark.parametrize(
    "value, expected",
    [
        (0.00001, "0.00001"),
        (Decimal("1E-8"), "0.00000001"),
        (Decimal("1E+3"), "1000"),
        (1e22, "10000000000000000000000"),
        (0.1, "0.1"),
        (1.0, "1.0"),
        (Decimal("1.10"), "1.10"),
        ("1e-05", "1e-05"),
        (True, "True"),
    ],
)
def test_format_number(value, expected):
    assert format_number(value) == expected


def test_small_quantity_is_not_sent_in_scientific_notation():
    """#1173, #1213: Illegal characters found in parameter"""
    client = Client("key", "secret", ping=False)
    with requests_mock.mock() as m:
        m.post(re.compile("order"), json={})
        client.create_order(symbol="BNBBTC", quantity=0.00001, price=Decimal("1E-7"))
        sent = parse_qs(m.last_request.text)
    assert sent["quantity"] == ["0.00001"]
    assert sent["price"] == ["0.0000001"]


def test_ws_params_accept_decimals():
    """#1575: Object of type Decimal is not JSON serializable"""
    client = Client("key", "secret", ping=False)
    signed = []
    params = client._sign_ws_params(
        {"quantity": Decimal("0.5"), "price": 0.00001, "limit": 5},
        lambda data: signed.append(dict(data)) or "sig",
    )
    assert (params["quantity"], params["price"], params["limit"]) == (
        "0.5",
        "0.00001",
        5,
    )
    assert signed[0]["price"] == "0.00001"
    client.ws_api.json_dumps(params)


@pytest.mark.parametrize("name", ["activationPrice", "activatePrice"])
def test_trailing_stop_activation_price(name):
    """#1658: the algo order endpoint only knows activatePrice"""
    client = Client("key", "secret", ping=False)
    order = {
        "symbol": "BTCUSDT",
        "side": "SELL",
        "type": "TRAILING_STOP_MARKET",
        "quantity": 1,
        name: 90000,
    }
    with requests_mock.mock() as m:
        m.post("https://fapi.binance.com/fapi/v1/algoOrder", json={})
        client.futures_create_order(**order)
        sent = parse_qs(m.last_request.text)
    assert sent["activatePrice"] == ["90000"]
    assert "activationPrice" not in sent


# -- Klines --


def test_convert_ts_str_accepts_datetime():
    """#1557"""
    expected = 1512129600000
    assert convert_ts_str(datetime(2017, 12, 1, 12)) == expected  # noqa: DTZ001
    offset = timezone(timedelta(hours=2))
    assert convert_ts_str(datetime(2017, 12, 1, 14, tzinfo=offset)) == expected
    assert convert_ts_str("1 Dec 2017 12:00 UTC") == expected


def test_futures_historical_klines_without_start():
    """#1333"""
    client = Client("key", "secret", ping=False)
    with patch.object(client, "futures_klines", return_value=[[1]]) as klines:
        assert client.futures_historical_klines("BTCUSDT", "1m", limit=5) == [[1]]
    assert klines.call_args[1]["startTime"] is None


class CoinKlines:
    """Behaves like the COIN-M endpoint for a symbol listed at `listed`"""

    def __init__(self, listed):
        self.listed = listed
        self.calls = 0

    def __call__(self, symbol, interval, limit, startTime, endTime):
        self.calls += 1
        assert endTime - startTime <= 200 * DAY, "Maximum time interval is 200 days"
        step = {"1m": 60 * 1000, "1h": DAY // 24, "1d": DAY}[interval]
        first = max(startTime, self.listed)
        opens = range(first + -first % step, endTime + 1, step)
        # the latest klines of the range are returned, not the earliest
        return [[ts] for ts in opens[-limit:]]


LISTED = 1609459200000 + 5 * DAY  # 6 Jan 2021


@pytest.mark.parametrize(
    "start, end, limit, first, count",
    [
        # the range from the issue, two hours of minutes
        (LISTED + 90 * DAY, LISTED + 90 * DAY + 7199999, None, LISTED + 90 * DAY, 120),
        # starts during a day
        (LISTED + DAY + 60000, LISTED + DAY + 179999, None, LISTED + DAY + 60000, 2),
        # more than one page
        (LISTED, LISTED + 2 * DAY - 1, None, LISTED, 2880),
        # starts long before the symbol was listed
        (0, LISTED + 3599999, None, LISTED, 60),
        # limit counts from the start
        (LISTED, None, 1500, LISTED, 1500),
        # ends before the symbol was listed
        (0, LISTED - 1, None, None, 0),
    ],
)
@pytest.mark.asyncio
async def test_coin_historical_klines(start, end, limit, first, count):
    """#1265: Maximum time interval is 200 days"""
    kind = HistoricalKlinesType.FUTURES_COIN
    expected = [first + i * 60000 for i in range(count)]
    args = ("BTCUSD_PERP", "1m", start, end, limit, kind)

    client = Client("key", "secret", ping=False)
    # the clients sleep after every third request
    with patch.object(client, "futures_coin_klines", CoinKlines(LISTED)):
        assert [k[0] for k in client.get_historical_klines(*args)] == expected
        if limit is None:
            klines = client.get_historical_klines_generator(*args)
            assert [k[0] for k in klines] == expected

    fake = CoinKlines(LISTED)

    async def futures_coin_klines(**params):
        return fake(**params)

    async_client = AsyncClient()
    try:
        with patch.object(async_client, "futures_coin_klines", futures_coin_klines):
            klines = await async_client.get_historical_klines(*args)
        assert [k[0] for k in klines] == expected
    finally:
        await async_client.close_connection()


@pytest.mark.parametrize(
    "kind, url",
    [
        (HistoricalKlinesType.FUTURES_INDEX_PRICE, "https://fapi.binance.com/fapi/v1/"),
        (HistoricalKlinesType.FUTURES_COIN_INDEX_PRICE, "https://dapi.binance.com/dapi/v1/"),
    ],
)
@pytest.mark.asyncio
async def test_index_price_klines_send_a_pair(kind, url):
    """Index price klines refuse a request with symbol instead of pair"""
    kline = [LISTED, "1", "1", "1", "1", "0", LISTED + 59999, "0", 1, "0", "0", "0"]
    args = ("BTCUSD", "1m", LISTED, LISTED + 59999, None, kind)

    client = Client("key", "secret", ping=False)
    with requests_mock.mock() as m:
        m.get(url + "indexPriceKlines", json=[kline])
        assert client.get_historical_klines(*args) == [kline]
        for request in m.request_history:
            assert request.qs["pair"] == ["btcusd"] and "symbol" not in request.qs

    async_client = AsyncClient()
    try:
        with aioresponses() as m:
            m.get(re.compile(re.escape(url)), payload=[kline], repeat=True)
            assert await async_client.get_historical_klines(*args) == [kline]
            for _, sent in m.requests:
                assert sent.query["pair"] == "BTCUSD" and "symbol" not in sent.query
    finally:
        await async_client.close_connection()
