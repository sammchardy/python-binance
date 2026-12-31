import json
import re
from urllib.parse import parse_qs, urlencode

import requests_mock
import pytest
from aioresponses import aioresponses

from binance import Client, AsyncClient

client = Client(api_key="api_key", api_secret="api_secret", ping=False)


def test_spot_id():
    with requests_mock.mock() as m:
        m.post("https://api.binance.com/api/v3/order", json={}, status_code=200)
        client.create_order(symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1)
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        assert url_dict["symbol"] == "LTCUSDT"
        assert url_dict["side"] == "BUY"
        assert url_dict["type"] == "MARKET"
        assert url_dict["quantity"] == "0.1"
        assert url_dict["newClientOrderId"].startswith("x-TKT5PX2F")


def test_spot_limit_id():
    with requests_mock.mock() as m:
        m.post("https://api.binance.com/api/v3/order", json={}, status_code=200)
        client.order_limit_buy(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        assert url_dict["newClientOrderId"].startswith("x-TKT5PX2F")


def test_spot_market_id():
    with requests_mock.mock() as m:
        m.post("https://api.binance.com/api/v3/order", json={}, status_code=200)
        client.order_market_buy(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        assert url_dict["newClientOrderId"].startswith("x-TKT5PX2F")


def test_spot_cancel_replace_id():
    with requests_mock.mock() as m:
        m.post(
            "https://api.binance.com/api/v3/order/cancelReplace",
            json={},
            status_code=200,
        )
        client.cancel_replace_order(
            cancelOrderId="orderId",
            symbol="LTCUSDT",
            side="BUY",
            type="MARKET",
            quantity=0.1,
        )
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        assert url_dict["newClientOrderId"].startswith("x-TKT5PX2F")


def test_spot_oco_order_id():
    with requests_mock.mock() as m:
        m.post("https://api.binance.com/api/v3/orderList/oco", json={}, status_code=200)
        client.create_oco_order(
            symbol="LTCUSDT", side="BUY", aboveType="MARKET", quantity=0.1
        )
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        assert url_dict["listClientOrderId"].startswith("x-TKT5PX2F")


def test_swap_id():
    with requests_mock.mock() as m:
        m.post("https://fapi.binance.com/fapi/v1/order", json={}, status_code=200)
        client.futures_create_order(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        # why lowercase? check this later
        assert url_dict["symbol"] == "LTCUSDT"
        assert url_dict["side"] == "BUY"
        assert url_dict["type"] == "MARKET"
        assert url_dict["quantity"] == "0.1"
        assert url_dict["newClientOrderId"].startswith("x-cvBPrNm9")


def _batch_params(orders):
    # Neither leading nor trailing parameters belong in the JSON array.
    return {
        "version": 1,
        "batchOrders": orders,
        "recvWindow": 5000,
        "requests_params": {"timeout": 5},
    }


def _check_batch_body(body, orders):
    if isinstance(body, list):
        body = urlencode(body)
    params = parse_qs(body, strict_parsing=True)
    assert len(params["batchOrders"]) == 1
    decoded = json.loads(params["batchOrders"][0])
    assert decoded == orders
    assert decoded[0]["newClientOrderId"].startswith("x-cvBPrNm9")
    assert decoded[1]["newClientOrderId"] == "custom:42"
    assert len(params["recvWindow"]) == 1
    assert "requests_params" not in params
    assert "version" not in params


def test_swap_batch_id():
    with requests_mock.mock() as m:
        m.post("https://fapi.binance.com/fapi/v1/batchOrders", json={}, status_code=200)
        order = {"symbol": "LTCUSDT", "side": "BUY", "type": "MARKET", "quantity": 0.1}
        orders = [order, dict(order, newClientOrderId="custom:42")]
        client.futures_place_batch_order(**_batch_params(orders))
        text = m.last_request.text
        _check_batch_body(text, orders)


def test_coin_id():
    with requests_mock.mock() as m:
        m.post("https://dapi.binance.com/dapi/v1/order", json={}, status_code=200)
        client.futures_coin_create_order(
            symbol="LTCUSD_PERP", side="BUY", type="MARKET", quantity=0.1
        )
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        # why lowercase? check this later
        assert url_dict["symbol"] == "LTCUSD_PERP"
        assert url_dict["side"] == "BUY"
        assert url_dict["type"] == "MARKET"
        assert url_dict["quantity"] == "0.1"
        assert url_dict["newClientOrderId"].startswith("x-cvBPrNm9")


def test_coin_batch_id():
    with requests_mock.mock() as m:
        m.post("https://dapi.binance.com/dapi/v1/batchOrders", json={}, status_code=200)
        order = {
            "symbol": "BTCUSD_PERP",
            "side": "BUY",
            "type": "MARKET",
            "quantity": 0.1,
        }
        orders = [order, dict(order, newClientOrderId="custom:42")]
        client.futures_coin_place_batch_order(**_batch_params(orders))
        text = m.last_request.text
        _check_batch_body(text, orders)


def test_papi_um_id():
    with requests_mock.mock() as m:
        m.post("https://papi.binance.com/papi/v1/um/order", json={}, status_code=200)
        client.papi_create_um_order(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        # why lowercase? check this later
        assert url_dict["symbol"] == "LTCUSDT"
        assert url_dict["side"] == "BUY"
        assert url_dict["type"] == "MARKET"
        assert url_dict["quantity"] == "0.1"
        assert url_dict["newClientOrderId"].startswith("x-cvBPrNm9")


def test_papi_cm_id():
    with requests_mock.mock() as m:
        m.post("https://papi.binance.com/papi/v1/cm/order", json={}, status_code=200)
        client.papi_create_cm_order(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        url_dict = dict(pair.split("=") for pair in m.last_request.text.split("&"))
        # why lowercase? check this later
        assert url_dict["symbol"] == "LTCUSDT"
        assert url_dict["side"] == "BUY"
        assert url_dict["type"] == "MARKET"
        assert url_dict["quantity"] == "0.1"
        assert url_dict["newClientOrderId"].startswith("x-cvBPrNm9")


@pytest.mark.asyncio()
async def test_spot_id_async():
    clientAsync = AsyncClient(
        api_key="api_key", api_secret="api_secret"
    )  # reuse client later
    with aioresponses() as m:

        def handler(url, **kwargs):
            client_order_id = kwargs["data"][0][1]
            assert client_order_id.startswith("x-TKT5PX2F")

        m.post(
            "https://api.binance.com/api/v3/order",
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.create_order(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        await clientAsync.close_connection()


@pytest.mark.asyncio()
async def test_spot_cancel_replace_id_async():
    clientAsync = AsyncClient(
        api_key="api_key", api_secret="api_secret"
    )  # reuse client later
    with aioresponses() as m:

        def handler(url, **kwargs):
            client_order_id = kwargs["data"][0][1]
            assert client_order_id.startswith("x-TKT5PX2F")

        m.post(
            "https://api.binance.com/api/v3/order/cancelReplace",
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.cancel_replace_order(
            orderId="id", symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        await clientAsync.close_connection()


@pytest.mark.asyncio()
async def test_swap_id_async():
    clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")
    with aioresponses() as m:

        def handler(url, **kwargs):
            assert "x-cvBPrNm9" in kwargs["data"][0][1]

        url_pattern = re.compile(r"https://fapi\.binance\.com/fapi/v1/order")
        m.post(
            url_pattern,
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.futures_create_order(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        await clientAsync.close_connection()

@pytest.mark.asyncio()
async def test_swap_trigger_id_async():
    clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")
    with aioresponses() as m:

        def handler(url, **kwargs):
            assert "x-cvBPrNm9" in kwargs["data"][1][1]

        url_pattern = re.compile(r"https://fapi\.binance\.com/fapi/v1/algoOrder")
        m.post(
            url_pattern,
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.futures_create_order(
            symbol="LTCUSDT", side="BUY", type="STOP_MARKET", quantity=0.1
        )
        await clientAsync.close_connection()

@pytest.mark.asyncio()
async def test_swap_trigger_endpoint_id_async():
    clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")
    with aioresponses() as m:

        def handler(url, **kwargs):
            # print(kwargs["data"])
            assert "x-cvBPrNm9" in kwargs["data"][1][1]

        url_pattern = re.compile(r"https://fapi\.binance\.com/fapi/v1/algoOrder")
        m.post(
            url_pattern,
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.futures_create_algo_order(
            symbol="LTCUSDT", side="BUY", type="STOP_MARKET", quantity=0.1
        )
        await clientAsync.close_connection()

@pytest.mark.asyncio()
async def test_papi_um_id_async():
    clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")
    with aioresponses() as m:

        def handler(url, **kwargs):
            client_order_id = kwargs["data"][0][1]
            assert client_order_id.startswith("x-cvBPrNm9")

        m.post(
            "https://papi.binance.com/papi/v1/um/order",
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.papi_create_um_order(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        await clientAsync.close_connection()


@pytest.mark.asyncio()
async def test_papi_cm_id_async():
    clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")
    with aioresponses() as m:

        def handler(url, **kwargs):
            client_order_id = kwargs["data"][0][1]
            assert client_order_id.startswith("x-cvBPrNm9")

        m.post(
            "https://papi.binance.com/papi/v1/cm/order",
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.papi_create_cm_order(
            symbol="LTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        await clientAsync.close_connection()


@pytest.mark.asyncio()
async def test_coin_id_async():
    clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")
    with aioresponses() as m:

        def handler(url, **kwargs):
            client_order_id = kwargs["data"][0][1]
            assert client_order_id.startswith("x-cvBPrNm9")

        m.post(
            "https://dapi.binance.com/dapi/v1/order",
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.futures_coin_create_order(
            symbol="LTCUSD_PERP", side="BUY", type="MARKET", quantity=0.1
        )
        await clientAsync.close_connection()


@pytest.mark.asyncio()
async def test_spot_oco_id():
    clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")
    with aioresponses() as m:

        def handler(url, **kwargs):
            client_order_id = kwargs["data"][0][1]
            assert client_order_id.startswith("x-TKT5PX2F")

        m.post(
            "https://api.binance.com/api/v3/orderList/oco",
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        await clientAsync.create_oco_order(
            symbol="BTCUSDT", side="BUY", type="MARKET", quantity=0.1
        )
        await clientAsync.close_connection()


@pytest.mark.asyncio()
async def test_swap_batch_id_async():
    with aioresponses() as m:
        clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")

        def handler(url, **kwargs):
            _check_batch_body(kwargs["data"], orders)

        m.post(
            "https://fapi.binance.com/fapi/v1/batchOrders",
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        order = {"symbol": "LTCUSDT", "side": "BUY", "type": "MARKET", "quantity": 0.1}
        orders = [order, dict(order, newClientOrderId="custom:42")]
        await clientAsync.futures_place_batch_order(**_batch_params(orders))
        await clientAsync.close_connection()


@pytest.mark.asyncio()
async def test_coin_batch_id_async():
    with aioresponses() as m:
        clientAsync = AsyncClient(api_key="api_key", api_secret="api_secret")

        def handler(url, **kwargs):
            _check_batch_body(kwargs["data"], orders)

        m.post(
            "https://dapi.binance.com/dapi/v1/batchOrders",
            payload={"id": 1},
            status=200,
            callback=handler,
        )
        order = {
            "symbol": "LTCUSD_PERP",
            "side": "BUY",
            "type": "MARKET",
            "quantity": 0.1,
        }
        orders = [order, dict(order, newClientOrderId="custom:42")]
        await clientAsync.futures_coin_place_batch_order(**_batch_params(orders))
        await clientAsync.close_connection()
