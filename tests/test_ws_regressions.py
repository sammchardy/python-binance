import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest
import websockets

from binance.enums import FuturesType
from binance.exceptions import BinanceAPIException, BinanceWebsocketUnableToConnect
from binance.ws.depthcache import (
    DepthCache,
    DepthCacheManager,
    OptionsDepthCacheManager,
)
from binance.ws.streams import BinanceSocketManager
from binance.ws.websocket_api import WebsocketAPI


def _socket_manager(time_unit=None):
    client = MagicMock(tld="com", testnet=False, demo=False, https_proxy=None)
    client.TIME_UNIT = time_unit
    return BinanceSocketManager(client)


def _url(socket):
    return f"{socket._url}{socket._prefix}{socket._path}"


# -- BinanceSocketManager --


@pytest.mark.asyncio
async def test_usd_m_and_coin_m_sockets_are_separate():
    bsm = _socket_manager()
    usd_m = bsm.futures_ticker_socket()
    coin_m = bsm.futures_coin_ticker_socket()
    assert usd_m is not coin_m
    assert "fstream" in usd_m._url
    assert "dstream" in coin_m._url

    usd_m = bsm.all_mark_price_socket(futures_type=FuturesType.USD_M)
    coin_m = bsm.all_mark_price_socket(futures_type=FuturesType.COIN_M)
    assert usd_m is not coin_m


@pytest.mark.asyncio
async def test_closed_socket_is_forgotten_when_time_unit_is_set():
    bsm = _socket_manager(time_unit="MICROSECOND")
    socket = bsm.trade_socket("BTCUSDT")
    await socket.close()
    assert bsm._conns == {}
    assert bsm.trade_socket("BTCUSDT") is not socket


@pytest.mark.asyncio
async def test_time_unit_in_urls():
    bsm = _socket_manager(time_unit="MICROSECOND")
    assert _url(bsm.trade_socket("BTCUSDT")).endswith(
        "/ws/btcusdt@trade?timeUnit=MICROSECOND"
    )
    # there is already a query string, a second "?" becomes part of the stream name
    assert _url(bsm.multiplex_socket(["btcusdt@trade", "ethusdt@trade"])).endswith(
        "/stream?streams=btcusdt@trade/ethusdt@trade&timeUnit=MICROSECOND"
    )


# -- WebsocketAPI --


@pytest.mark.asyncio
async def test_ws_api_keeps_working_after_an_error_without_a_request():
    async def handler(connection):
        async for raw in connection:
            request = json.loads(raw)
            if request["method"] == "fail":
                # sent when e.g. the api key becomes invalid
                await connection.send(
                    json.dumps({
                        "id": None,
                        "status": 401,
                        "error": {"code": -2015, "msg": "Invalid API-key"},
                    })
                )
            await connection.send(
                json.dumps({"id": request["id"], "status": 200, "result": {"ok": 1}})
            )

    async with websockets.serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        api = WebsocketAPI(url=f"ws://127.0.0.1:{port}")
        api.TIMEOUT = 1
        try:
            for request_id, method in enumerate(["ping", "fail", "ping"]):
                payload = {"id": str(request_id), "method": method}
                assert await api.request(str(request_id), payload) == {"ok": 1}
        finally:
            await api.close()


@pytest.mark.asyncio
async def test_ws_api_reconnects_when_the_read_loop_has_died():
    async def handler(connection):
        async for raw in connection:
            request = json.loads(raw)
            if request["method"] == "garbage":
                await connection.send("not json")
            else:
                await connection.send(
                    json.dumps({"id": request["id"], "status": 200, "result": {}})
                )

    async with websockets.serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        api = WebsocketAPI(url=f"ws://127.0.0.1:{port}")
        api.TIMEOUT = 1
        try:
            assert await api.request("1", {"id": "1", "method": "ping"}) == {}
            with pytest.raises(Exception, match="timed out"):
                await api.request("2", {"id": "2", "method": "garbage"})
            assert await api.request("3", {"id": "3", "method": "ping"}) == {}
        finally:
            await api.close()


@pytest.mark.asyncio
async def test_ws_api_still_raises_for_the_failed_request():
    api = WebsocketAPI(url="ws://test")
    future = asyncio.get_running_loop().create_future()
    api._responses["1"] = future
    message = {"id": "1", "status": 400, "error": {"code": -1, "msg": "bad"}}
    assert api._handle_message(json.dumps(message)) is None
    with pytest.raises(BinanceAPIException):
        future.result()
    # a second response for a finished request must not raise InvalidStateError
    assert api._handle_message(json.dumps(message)) is None


# -- depth cache --


@pytest.mark.asyncio
async def test_ws_api_requests_during_a_reconnect():
    """They wait for the read loop instead of opening a connection nobody reads"""
    connections = []

    async def handler(connection):
        connections.append(connection)
        async for raw in connection:
            request = json.loads(raw)
            await connection.send(
                json.dumps({"id": request["id"], "status": 200, "result": {"ok": 1}})
            )

    async with websockets.serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        api = WebsocketAPI(url=f"ws://127.0.0.1:{port}")
        api.TIMEOUT = 2
        api._get_reconnect_wait = lambda attempts: 0.5
        await api.request("0", {"id": "0", "method": "ping"})
        await connections[0].close()
        results = []
        for delay in (0, 0.01, 0.1, 0.3, 0.3):
            await asyncio.sleep(delay)
            request_id = str(len(results) + 1)
            results.append(
                asyncio.ensure_future(
                    api.request(request_id, {"id": request_id, "method": "ping"})
                )
            )
        assert await asyncio.gather(*results) == [{"ok": 1}] * 5
        assert len(connections) == 2
        await api.close()


@pytest.mark.asyncio
async def test_ws_api_request_fails_when_the_reconnect_takes_too_long():
    async def handler(connection):
        async for raw in connection:
            request = json.loads(raw)
            await connection.send(json.dumps({"id": request["id"], "status": 200}))

    async with websockets.serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        api = WebsocketAPI(url=f"ws://127.0.0.1:{port}")
        api._get_reconnect_wait = lambda attempts: 1
        await api.request("1", {"id": "1", "method": "ping"})
        await api.ws.close()
        api.TIMEOUT = 0.2
        with pytest.raises(BinanceWebsocketUnableToConnect, match="did not reconnect"):
            await api.request("2", {"id": "2", "method": "ping"})
        # closing during a reconnect used to hang
        await asyncio.wait_for(api.close(), 5)


def _update(first, last, bids=(), asks=()):
    return {
        "e": "depthUpdate",
        "E": last,
        "U": first,
        "u": last,
        "b": list(bids),
        "a": list(asks),
    }


def _depth_manager(*snapshots):
    client = MagicMock()
    client.get_order_book = AsyncMock(
        side_effect=[
            {"lastUpdateId": update_id, "bids": bids, "asks": []}
            for update_id, bids in snapshots
        ]
    )
    return DepthCacheManager(client, "BTCUSDT", bm=MagicMock()), client


@pytest.mark.asyncio
async def test_depth_cache_event_overlapping_the_snapshot():
    manager, client = _depth_manager((100, [["10", "1"]]))
    await manager._init_cache()
    cache = await manager._depth_event(_update(98, 102, [["11", "2"]]))
    assert client.get_order_book.await_count == 1, "the snapshot was fetched again"
    assert cache.get_bids() == [[11.0, 2.0], [10.0, 1.0]]


@pytest.mark.asyncio
async def test_depth_cache_gap_does_not_apply_an_event_older_than_the_new_snapshot():
    manager, client = _depth_manager((100, [["10", "1"]]), (300, [["20", "5"]]))
    await manager._init_cache()
    # 101-199 were missed, and by the time the new snapshot arrives it is at 300
    cache = await manager._depth_event(_update(200, 210, [["20", "1"], ["15", "9"]]))
    assert client.get_order_book.await_count == 2
    assert cache.get_bids() == [[20.0, 5.0]]
    assert manager._last_update_id == 300


@pytest.mark.asyncio
async def test_depth_cache_waits_for_a_snapshot_that_covers_the_gap():
    manager, _ = _depth_manager(
        (100, [["10", "1"]]), (150, [["12", "1"]]), (205, [["20", "5"]])
    )
    await manager._init_cache()
    assert await manager._depth_event(_update(200, 204, [["15", "9"]])) is None
    cache = await manager._depth_event(_update(205, 210, [["21", "1"]]))
    assert cache.get_bids() == [[21.0, 1.0], [20.0, 5.0]]


@pytest.mark.asyncio
async def test_options_depth_cache_drops_levels_that_left_the_book():
    manager = OptionsDepthCacheManager(MagicMock(), "BTC-1-C", bm=MagicMock())
    await manager._init_cache()
    await manager._depth_event({"E": 1, "b": [["10", "1"]], "a": [["11", "1"]]})
    cache = await manager._depth_event({"E": 2, "b": [["8", "1"]], "a": [["9", "1"]]})
    assert cache.get_bids() == [[8.0, 1.0]]
    assert cache.get_asks() == [[9.0, 1.0]]


@pytest.mark.parametrize("zero", ["0", "0.000", "0.00000000"])
def test_depth_cache_removes_empty_levels(zero):
    cache = DepthCache("BTCUSDT")
    for add in (cache.add_bid, cache.add_ask):
        add(["10", "1"])
        add(["10", zero])
        add(["11", zero])
    assert cache.get_bids() == []
    assert cache.get_asks() == []
