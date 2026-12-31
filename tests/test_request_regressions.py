from base64 import b64decode
from unittest.mock import AsyncMock, MagicMock

import pytest
import requests_mock
from Crypto.PublicKey import ECC, RSA
from Crypto.Signature import eddsa
from aioresponses import aioresponses

from binance.async_client import AsyncClient
from binance.client import Client
from binance.exceptions import BinanceAPIException


@pytest.fixture
def client():
    return Client("api_key", "api_secret", ping=False)


async def _with_async_client(func, **kwargs):
    client = AsyncClient("api_key", "api_secret", **kwargs)
    try:
        return await func(client)
    finally:
        await client.close_connection()


# -- request parameters --


def test_recv_window_from_caller_is_used(client):
    with requests_mock.mock() as m:
        m.get("https://api.binance.com/api/v3/account", json={})
        client.get_account(recvWindow=3000)
        client.get_account()
    assert m.request_history[0].qs["recvwindow"] == ["3000"]
    assert m.request_history[1].qs["recvwindow"] == ["10000"]


@pytest.mark.asyncio
async def test_async_get_all_tickers_with_symbol():
    ticker = {"symbol": "BTCUSDT", "price": "1.0"}

    async def run(client):
        with aioresponses() as m:
            m.get(
                "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT",
                payload=ticker,
            )
            return await client.get_all_tickers(symbol="BTCUSDT")

    assert await _with_async_client(run) == [ticker]


@pytest.mark.asyncio
async def test_async_margin_manual_liquidation_uses_post():
    async def run(client):
        client._request = AsyncMock(return_value={})
        await client.margin_manual_liquidation(type="MARGIN")
        return client._request.call_args[0]

    method, uri = (await _with_async_client(run))[:2]
    assert (method, uri) == (
        "post",
        "https://api.binance.com/sapi/v1/margin/manual-liquidation",
    )


@pytest.mark.asyncio
async def test_async_spot_delist_schedule_url():
    async def run(client):
        client._request = AsyncMock(return_value=[])
        await client.get_spot_delist_schedule()
        return client._request.call_args[0][1]

    assert (
        await _with_async_client(run)
        == "https://api.binance.com/sapi/v1/spot/delist-schedule"
    )


@pytest.mark.asyncio
async def test_async_error_with_non_json_body_shows_the_body():
    async def run(client):
        with aioresponses() as m:
            m.get(
                "https://api.binance.com/api/v3/ping",
                status=502,
                body="<html>Bad Gateway</html>",
            )
            with pytest.raises(BinanceAPIException) as exc:
                await client.ping()
            return exc.value.message

    assert "<html>Bad Gateway</html>" in await _with_async_client(run)


@pytest.mark.asyncio
async def test_async_close_connection_closes_every_websocket_api():
    client = AsyncClient("api_key", "api_secret")
    connections = [client.ws_api, client.ws_future, client.ws_future_coin]
    for connection in connections:
        connection.close = AsyncMock()
    await client.close_connection()
    for connection in connections:
        connection.close.assert_awaited_once()


# -- private keys --


def _pem(key, **kwargs):
    if kwargs:
        kwargs = {
            "use_pkcs8": True,
            "protection": "PBKDF2WithHMAC-SHA512AndAES256-CBC",
            "prot_params": {"iteration_count": 1000},
            **kwargs,
        }
    return key.export_key(format="PEM", **kwargs)


def test_ed25519_key_with_windows_line_endings():
    key = ECC.generate(curve="ed25519")
    pem = _pem(key).replace("\n", "\r\n") + "\r\n"
    client = Client("api_key", private_key=pem, ping=False)
    assert not client._is_rsa
    assert client.PRIVATE_KEY == key


def test_ed25519_key_with_passphrase():
    key = ECC.generate(curve="ed25519")
    pem = _pem(key, passphrase="secret")
    client = Client("api_key", private_key=pem, private_key_pass="secret", ping=False)
    assert not client._is_rsa
    assert client.PRIVATE_KEY == key


@pytest.mark.parametrize("passphrase", [None, "secret"])
def test_rsa_key(passphrase):
    key = RSA.generate(2048)
    pem = key.export_key(passphrase=passphrase, pkcs=8).decode()
    client = Client("api_key", private_key=pem, private_key_pass=passphrase, ping=False)
    assert client._is_rsa
    assert client.PRIVATE_KEY == key


@pytest.mark.parametrize(
    "request_method,connection",
    [
        ("_ws_futures_api_request", "ws_future"),
        ("_ws_futures_coin_api_request", "ws_future_coin"),
    ],
)
@pytest.mark.asyncio
async def test_futures_ws_api_signature_is_plain_base64(request_method, connection):
    key = ECC.generate(curve="ed25519")

    async def run(client):
        getattr(client, connection).request = AsyncMock()
        await getattr(client, request_method)(
            "order.place", True, {"symbol": "BTCUSDT", "side": "BUY"}
        )
        return getattr(client, connection).request.call_args[0][1]["params"]

    params = await _with_async_client(run, private_key=_pem(key))
    signature = b64decode(params.pop("signature"), validate=True)
    payload = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    # raises ValueError if the signature doesn't match
    eddsa.new(key.public_key(), "rfc8032").verify(payload.encode(), signature)


# -- historical klines --

MINUTE = 60 * 1000


class FakeKlines:
    """Serves klines like Binance: open time in [startTime, endTime], at most limit."""

    def __init__(self, open_times, step=MINUTE):
        self.klines = [[t, "1", "1", "1", "1", "1", t + step - 1] for t in open_times]
        self.calls = 0

    def __call__(self, limit, startTime=None, endTime=None, **_):
        self.calls += 1
        rows = [
            k
            for k in self.klines
            if (startTime is None or k[0] >= startTime)
            and (endTime is None or k[0] <= endTime)
        ]
        return rows[:limit]


async def _historical(klines, is_async, generator, *args, **kwargs):
    name = "get_historical_klines" + ("_generator" if generator else "")
    if not is_async:
        client = Client("api_key", "api_secret", ping=False)
        client.get_klines = MagicMock(side_effect=klines)
        return list(getattr(client, name)(*args, **kwargs))

    async def run(client):
        client.get_klines = AsyncMock(side_effect=klines)
        result = await getattr(client, name)(*args, **kwargs)
        return [k async for k in result] if generator else result

    return await _with_async_client(run)


every_variant = [
    pytest.mark.parametrize("is_async", [False, True], ids=["sync", "async"]),
    pytest.mark.parametrize("generator", [False, True], ids=["list", "generator"]),
    pytest.mark.asyncio,
]


def variants(func):
    for mark in every_variant:
        func = mark(func)
    return func


@variants
async def test_historical_klines_includes_end_on_page_boundary(is_async, generator):
    klines = FakeKlines([i * MINUTE for i in range(1, 2000)])
    end = 1001 * MINUTE  # the 1001st kline, so the first one of the second page
    result = await _historical(
        klines, is_async, generator, "BTCUSDT", "1m", 1 * MINUTE, end
    )
    assert [k[0] for k in result] == [i * MINUTE for i in range(1, 1002)]


@variants
async def test_historical_klines_monthly_full_page(is_async, generator):
    days = 24 * 60 * MINUTE
    klines = FakeKlines([31 * days, 59 * days, 90 * days, 120 * days], 28 * days)
    result = await _historical(
        klines, is_async, generator, "BTCUSDT", "1M", 1, limit=2
    )
    opens = [k[0] for k in result]
    # limit is the total for the list version and the page size for the generator
    assert opens == [31 * days, 59 * days] + (
        [90 * days, 120 * days] if generator else []
    )


@pytest.mark.parametrize("is_async", [False, True], ids=["sync", "async"])
@pytest.mark.asyncio
async def test_historical_klines_stops_once_limit_is_reached(is_async):
    klines = FakeKlines([i * MINUTE for i in range(1, 100)])
    result = await _historical(klines, is_async, False, "BTCUSDT", "1m", limit=5)
    assert len(result) == 5
    assert klines.calls == 1


@pytest.mark.asyncio
async def test_async_historical_klines_generator_accepts_limit_none():
    klines = FakeKlines([i * MINUTE for i in range(1, 10)])
    result = await _historical(klines, True, True, "BTCUSDT", "1m", limit=None)
    assert len(result) == 9
