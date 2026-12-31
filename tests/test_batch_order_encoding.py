"""Signed requests, checked as they arrive on the wire.

A local server decodes the request the way Binance does: the signature is verified
over the raw payload, then the payload is url-decoded once and the list parameter
parsed as JSON.
"""

import hashlib
import hmac
import json
import threading
from base64 import b64decode
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, unquote

import pytest
from Crypto.PublicKey import ECC
from Crypto.Signature import eddsa

from binance.async_client import AsyncClient
from binance.client import Client

SECRET = "api_secret"


@pytest.fixture
def server():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def _handle(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length).decode()
            query = self.path.partition("?")[2]
            received.append(query + body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"[]")

        do_GET = do_PUT = do_POST = do_DELETE = _handle

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    httpd.received = received
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def _point_at(client, server):
    base = f"http://127.0.0.1:{server.server_port}"
    client.FUTURES_URL = f"{base}/fapi"
    client.FUTURES_COIN_URL = f"{base}/dapi"
    client.OPTIONS_URL = f"{base}/eapi"
    client.API_URL = f"{base}/api"


async def _send(is_async, server, method, client_kwargs=None, **params):
    client_kwargs = client_kwargs or {"api_secret": SECRET}
    if is_async:
        client = AsyncClient("api_key", **client_kwargs)
        _point_at(client, server)
        try:
            await getattr(client, method)(**params)
        finally:
            await client.close_connection()
    else:
        client = Client("api_key", ping=False, **client_kwargs)
        _point_at(client, server)
        getattr(client, method)(**params)
    return server.received[-1]


def _decode(raw):
    payload, _, signature = raw.rpartition("&signature=")
    expected = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    assert signature == expected
    pairs = parse_qsl(payload, strict_parsing=True)
    decoded = dict(pairs)
    assert len(pairs) == len(decoded), "a parameter was sent twice"
    return decoded


def _order(**extra):
    return {
        "symbol": "BTCUSDT",
        "side": "BUY",
        "type": "LIMIT",
        "price": "10001",
        "quantity": "1",
        **extra,
    }


is_async = pytest.mark.parametrize("is_async", [False, True], ids=["sync", "async"])
place_method = pytest.mark.parametrize(
    "method", ["futures_place_batch_order", "futures_coin_place_batch_order"]
)


@is_async
@place_method
@pytest.mark.asyncio
async def test_place_batch_order(server, method, is_async):
    order = _order(newClientOrderId="my-id")
    raw = await _send(is_async, server, method, batchOrders=[order])
    assert json.loads(_decode(raw)["batchOrders"]) == [order]


@is_async
@place_method
@pytest.mark.asyncio
async def test_place_batch_order_with_other_params_and_booleans(
    server, method, is_async
):
    order = _order(newClientOrderId="it's-mine", reduceOnly=True)
    raw = await _send(
        is_async, server, method, recvWindow=5000, batchOrders=[order]
    )
    # Binance refuses a JSON boolean with -1102
    assert json.loads(_decode(raw)["batchOrders"]) == [{**order, "reduceOnly": "true"}]


@is_async
@place_method
@pytest.mark.asyncio
async def test_place_batch_order_does_not_modify_the_orders(server, method, is_async):
    # writing the generated id into the caller's order made a second call with the
    # same list fail with a duplicate client order id
    order = _order()
    await _send(is_async, server, method, batchOrders=[order])
    assert order == _order()


@is_async
@pytest.mark.parametrize("argument", ["orders", "batchOrders"])
@pytest.mark.asyncio
async def test_options_place_batch_order(server, is_async, argument):
    raw = await _send(
        is_async, server, "options_place_batch_order", **{argument: [_order()]}
    )
    decoded = _decode(raw)
    assert "batchOrders" not in decoded
    (sent,) = json.loads(decoded["orders"])
    assert sent.pop("clientOrderId").startswith("x-")
    assert sent == _order()


@is_async
@pytest.mark.parametrize(
    "method", ["futures_cancel_orders", "futures_coin_cancel_orders"]
)
@pytest.mark.parametrize(
    "name,value,ids",
    [
        ("orderidlist", [1, 2], [1, 2]),
        ("origclientorderidlist", ["a", "b"], ["a", "b"]),
        ("orderIdList", [1, 2], [1, 2]),
        ("origClientOrderIdList", ["a", "b"], ["a", "b"]),
        ("orderIdList", "[1, 2]", [1, 2]),
        ("orderIdList", "%5B1%2C2%5D", [1, 2]),
    ],
)
@pytest.mark.asyncio
async def test_cancel_orders(server, is_async, method, name, value, ids):
    raw = await _send(is_async, server, method, symbol="BTCUSDT", **{name: value})
    assert json.loads(_decode(raw)[name.lower()]) == ids


@is_async
@place_method
@pytest.mark.asyncio
async def test_place_batch_order_with_private_key(server, method, is_async):
    key = ECC.generate(curve="ed25519")
    client_kwargs = {"private_key": key.export_key(format="PEM")}
    order = _order(newClientOrderId="my-id")
    raw = await _send(is_async, server, method, client_kwargs, batchOrders=[order])
    assert json.loads(dict(parse_qsl(raw))["batchOrders"]) == [order]


def test_small_numbers_are_not_sent_in_scientific_notation():
    orders = [
        {"quantity": 0.00001, "price": Decimal("0.0000001"), "stopPrice": 1.5},
    ]
    sent = json.loads(unquote(Client._encode_json_param(orders)))
    assert sent == [{"quantity": "0.00001", "price": "0.0000001", "stopPrice": "1.5"}]


# values that are changed by url encoding, and one that must stay a plus sign
@is_async
@pytest.mark.parametrize(
    "value",
    ["a:b/c", "a b", "a+b", "a&b=c", "\u00e9", "~.-_", "50%25", "a%20&side=SELL"],
)
@pytest.mark.parametrize(
    "method,param",
    [
        ("create_order", "newClientOrderId"),  # POST
        ("get_order", "origClientOrderId"),  # GET
        ("cancel_order", "origClientOrderId"),  # DELETE
    ],
)
@pytest.mark.asyncio
async def test_special_characters_are_signed_as_sent(
    server, is_async, method, param, value
):
    raw = await _send(is_async, server, method, symbol="BTCUSDT", **{param: value})
    assert _decode(raw)[param] == value


@is_async
@pytest.mark.asyncio
async def test_special_characters_are_signed_as_sent_with_private_key(
    server, is_async
):
    key = ECC.generate(curve="ed25519")
    raw = await _send(
        is_async,
        server,
        "create_order",
        {"private_key": key.export_key(format="PEM")},
        symbol="BTCUSDT",
        newClientOrderId="a:b c",
    )
    payload, _, signature = raw.rpartition("&signature=")
    verifier = eddsa.new(key.public_key(), "rfc8032")
    verifier.verify(payload.encode(), b64decode(unquote(signature)))
    assert dict(parse_qsl(payload))["newClientOrderId"] == "a:b c"
