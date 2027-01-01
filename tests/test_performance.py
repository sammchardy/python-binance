"""Offline tests for behaviour that keeps the hot paths cheap."""

import json
import logging
from collections import UserDict
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
import requests

from binance import helpers
from binance.client import Client
from binance.exceptions import BinanceRequestException
from binance.ws.depthcache import DepthCache, DepthCacheManager
from binance.ws.reconnecting_websocket import ReconnectingWebsocket
from binance.ws.websocket_api import WebsocketAPI


class NeverFormatted(UserDict):
    """A message that fails the test if it is turned into text"""

    def __repr__(self):
        raise AssertionError("message was formatted although debug logging is off")

    __str__ = __format__ = __repr__  # type: ignore[assignment]


def _response(body: bytes) -> requests.Response:
    response = requests.Response()
    response.status_code = 200
    response._content = body
    return response


def _snapshot():
    return {
        "lastUpdateId": 10,
        "bids": [["100.0", "1.0"], ["99.0", "2.0"]],
        "asks": [["101.0", "3.0"], ["102.0", "4.0"]],
    }


def _depth_manager(snapshot):
    client = MagicMock()
    client.get_order_book = AsyncMock(return_value=snapshot)
    return DepthCacheManager(client, "BTCUSDT", loop=MagicMock(), bm=MagicMock())


@pytest.fixture
def ws_logging_off():
    logger = logging.getLogger("binance.ws")
    level = logger.level
    logger.setLevel(logging.INFO)
    yield
    logger.setLevel(level)


@pytest.mark.asyncio
async def test_depth_event_not_formatted_when_debug_off(ws_logging_off):
    manager = _depth_manager(_snapshot())
    await manager._init_cache()
    msg = NeverFormatted(e="depthUpdate", E=5, U=11, u=11, b=[["98.0", "7.0"]], a=[])
    manager._socket = Mock(recv=AsyncMock(return_value=msg))

    cache = await manager.recv()

    assert [98.0, 7.0] in cache.get_bids()


def test_ws_api_message_not_formatted_when_debug_off(ws_logging_off):
    api = WebsocketAPI(url="wss://test.url")
    api._responses["1"] = Mock(done=Mock(return_value=False))
    msg = NeverFormatted(id="1", status=200, result={})
    with patch.object(api, "json_loads", return_value=msg):
        assert api._handle_message("{}") is None
    api._responses["1"].set_result.assert_called_once_with(msg)


@pytest.mark.asyncio
async def test_messages_still_logged_when_debug_on(caplog):
    manager = _depth_manager(_snapshot())
    await manager._init_cache()
    msg = {"e": "depthUpdate", "E": 5, "U": 11, "u": 11, "b": [], "a": []}
    with caplog.at_level(logging.DEBUG, logger="binance.ws"):
        await manager._depth_event(msg)
    assert f"Received depth event: {msg}" in caplog.text


@pytest.mark.asyncio
async def test_snapshot_applied_once():
    manager = _depth_manager(_snapshot())
    with patch.object(
        DepthCache, "add_bid", autospec=True, side_effect=DepthCache.add_bid
    ) as add_bid:
        await manager._init_cache()

    assert add_bid.call_count == 2
    cache = manager.get_depth_cache()
    assert cache is not None
    assert cache.get_bids() == [[100.0, 1.0], [99.0, 2.0]]
    assert cache.get_asks() == [[101.0, 3.0], [102.0, 4.0]]
    assert cache.update_time == 10


@pytest.mark.asyncio
async def test_recv_keeps_order_of_queued_messages():
    ws = ReconnectingWebsocket(url="wss://test.url")
    ws._handle_read_loop = Mock()
    for i in range(1, 4):
        await ws._queue.put({"n": i})
    assert [(await ws.recv())["n"] for _ in range(3)] == [1, 2, 3]


@pytest.mark.parametrize("use_orjson", [True, False])
def test_rest_response_same_with_and_without_orjson(use_orjson):
    if use_orjson:
        pytest.importorskip("orjson")
    data = {"id": 9223372036854775807, "price": 0.1, "name": "币安", "none": None}
    with patch.object(helpers, "orjson", helpers.orjson if use_orjson else None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        assert Client._handle_response(_response(body)) == data
        assert Client._handle_response(_response(b"")) == {}
        # not valid JSON for orjson, but accepted by the standard library
        assert Client._handle_response(_response(b"[Infinity]")) == [float("inf")]
        with pytest.raises(BinanceRequestException, match="Invalid Response: SUCCESS"):
            Client._handle_response(_response(b"SUCCESS"))
