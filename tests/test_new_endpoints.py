"""Tests for endpoints added from the 2026 Binance changelogs.

Spot / futures endpoints are exercised against the demo trading environment.
SAPI / PAPI / EAPI endpoints have no demo environment, so only the request
method and URL are verified against a mocked transport.
"""

import re

import pytest
import requests_mock
from aioresponses import aioresponses

from binance.async_client import AsyncClient
from binance.client import Client
from binance.exceptions import BinanceRequestException

SYMBOL = "BTCUSDT"

# (client method, http method, url)
MOCKED_ENDPOINTS = [
    # portfolio margin
    (
        "papi_v1_get_cm_order_asyn",
        "GET",
        "https://papi.binance.com/papi/v1/cm/order/asyn",
    ),
    (
        "papi_v1_get_cm_order_asyn_id",
        "GET",
        "https://papi.binance.com/papi/v1/cm/order/asyn/id",
    ),
    (
        "papi_v1_get_cm_trade_asyn",
        "GET",
        "https://papi.binance.com/papi/v1/cm/trade/asyn",
    ),
    (
        "papi_v1_get_cm_trade_asyn_id",
        "GET",
        "https://papi.binance.com/papi/v1/cm/trade/asyn/id",
    ),
    (
        "papi_v1_get_cm_income_asyn",
        "GET",
        "https://papi.binance.com/papi/v1/cm/income/asyn",
    ),
    (
        "papi_v1_get_cm_income_asyn_id",
        "GET",
        "https://papi.binance.com/papi/v1/cm/income/asyn/id",
    ),
    (
        "papi_v1_post_um_algo_order",
        "POST",
        "https://papi.binance.com/papi/v1/um/algo/order",
    ),
    (
        "papi_v1_delete_um_algo_order",
        "DELETE",
        "https://papi.binance.com/papi/v1/um/algo/order",
    ),
    (
        "papi_v1_delete_um_algo_all_open_orders",
        "DELETE",
        "https://papi.binance.com/papi/v1/um/algo/allOpenOrders",
    ),
    (
        "papi_v1_get_um_algo_algo_order",
        "GET",
        "https://papi.binance.com/papi/v1/um/algo/algoOrder",
    ),
    (
        "papi_v1_get_um_algo_open_algo_orders",
        "GET",
        "https://papi.binance.com/papi/v1/um/algo/openAlgoOrders",
    ),
    (
        "papi_v1_get_um_algo_all_algo_orders",
        "GET",
        "https://papi.binance.com/papi/v1/um/algo/allAlgoOrders",
    ),
    (
        "papi_v1_post_um_stock_contract",
        "POST",
        "https://papi.binance.com/papi/v1/um/stock/contract",
    ),
    (
        "papi_change_cm_position_side_dual",
        "POST",
        "https://papi.binance.com/papi/v1/cm/positionSide/dual",
    ),
    # portfolio margin pro
    (
        "margin_v1_post_portfolio_asset_collection",
        "POST",
        "https://api.binance.com/sapi/v1/portfolio/asset-collection",
    ),
    (
        "margin_v1_post_portfolio_margin_call_level",
        "POST",
        "https://api.binance.com/sapi/v1/portfolio/margin-call-level",
    ),
    (
        "margin_v1_get_portfolio_margin_call_level",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/margin-call-level",
    ),
    (
        "margin_v1_delete_portfolio_margin_call_level",
        "DELETE",
        "https://api.binance.com/sapi/v1/portfolio/margin-call-level",
    ),
    (
        "margin_v1_post_portfolio_delta_mode",
        "POST",
        "https://api.binance.com/sapi/v1/portfolio/delta-mode",
    ),
    (
        "margin_v1_get_portfolio_delta_mode",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/delta-mode",
    ),
    # options
    (
        "options_v1_post_stock_contract",
        "POST",
        "https://eapi.binance.com/eapi/v1/stock/contract",
    ),
    ("options_v1_get_commission", "GET", "https://eapi.binance.com/eapi/v1/commission"),
    ("options_bill", "GET", "https://eapi.binance.com/eapi/v1/bill"),
    # margin
    (
        "margin_v2_post_margin_listen_key",
        "POST",
        "https://api.binance.com/sapi/v2/margin/listen-key",
    ),
    (
        "margin_v2_put_margin_listen_key",
        "PUT",
        "https://api.binance.com/sapi/v2/margin/listen-key",
    ),
    (
        "margin_v2_delete_margin_listen_key",
        "DELETE",
        "https://api.binance.com/sapi/v2/margin/listen-key",
    ),
    (
        "margin_v1_get_margin_oto_open_order_list",
        "GET",
        "https://api.binance.com/sapi/v1/margin/oto/openOrderList",
    ),
    (
        "margin_v1_post_margin_order_oto",
        "POST",
        "https://api.binance.com/sapi/v1/margin/order/oto",
    ),
    (
        "margin_v1_post_margin_order_otoco",
        "POST",
        "https://api.binance.com/sapi/v1/margin/order/otoco",
    ),
    (
        "margin_v1_get_margin_liquidation_loan",
        "GET",
        "https://api.binance.com/sapi/v1/margin/liquidation-loan",
    ),
    (
        "margin_v1_post_margin_liquidation_loan_repay",
        "POST",
        "https://api.binance.com/sapi/v1/margin/liquidation-loan/repay",
    ),
    (
        "margin_v1_get_margin_liquidation_loan_repay_history",
        "GET",
        "https://api.binance.com/sapi/v1/margin/liquidation-loan/repay-history",
    ),
    (
        "margin_v1_post_margin_exit_special_key_mode",
        "POST",
        "https://api.binance.com/sapi/v1/margin/exit-special-key-mode",
    ),
    # wallet
    (
        "margin_v1_get_localentity_country_list",
        "GET",
        "https://api.binance.com/sapi/v1/localentity/country/list",
    ),
    (
        "margin_v1_get_localentity_region_list",
        "GET",
        "https://api.binance.com/sapi/v1/localentity/region/list",
    ),
    (
        "margin_v1_get_spot_asset_tags",
        "GET",
        "https://api.binance.com/sapi/v1/spot/asset/tags",
    ),
    (
        "margin_v1_post_asset_dust_convert_query_convertible_assets",
        "POST",
        "https://api.binance.com/sapi/v1/asset/dust-convert/query-convertible-assets",
    ),
    # simple earn
    (
        "margin_v1_get_earn_arena_activities",
        "GET",
        "https://api.binance.com/sapi/v1/earn/arena/activities",
    ),
    ("margin_v1_get_bfusd_quota", "GET", "https://api.binance.com/sapi/v1/bfusd/quota"),
    # algo
    (
        "margin_v1_post_algo_spot_new_order_vp",
        "POST",
        "https://api.binance.com/sapi/v1/algo/spot/newOrderVp",
    ),
    (
        "margin_v1_delete_algo_futures_order",
        "DELETE",
        "https://api.binance.com/sapi/v1/algo/futures/order",
    ),
    # sub account
    (
        "margin_v1_post_sub_account_futures_move_position",
        "POST",
        "https://api.binance.com/sapi/v1/sub-account/futures/move-position",
    ),
    (
        "margin_v1_get_sub_account_futures_move_position",
        "GET",
        "https://api.binance.com/sapi/v1/sub-account/futures/move-position",
    ),
    (
        "margin_v1_post_sub_account_sub_account_api",
        "POST",
        "https://api.binance.com/sapi/v1/sub-account/subAccountApi",
    ),
    (
        "margin_v1_get_sub_account_sub_account_api",
        "GET",
        "https://api.binance.com/sapi/v1/sub-account/subAccountApi",
    ),
    (
        "margin_v1_delete_sub_account_sub_account_api",
        "DELETE",
        "https://api.binance.com/sapi/v1/sub-account/subAccountApi",
    ),
    (
        "margin_v1_post_sub_account_sub_account_api_permission",
        "POST",
        "https://api.binance.com/sapi/v1/sub-account/subAccountApiPermission",
    ),
    (
        "margin_v2_post_sub_account_sub_account_api",
        "POST",
        "https://api.binance.com/sapi/v2/sub-account/subAccountApi",
    ),
]


@pytest.mark.parametrize("name,http_method,url", MOCKED_ENDPOINTS)
def test_new_endpoint_request(name, http_method, url):
    client = Client("api_key", "api_secret", ping=False)
    with requests_mock.mock() as m:
        m.register_uri(http_method, url, json={}, status_code=200)
        getattr(client, name)()
    assert m.call_count == 1
    assert m.last_request.method == http_method
    assert "signature=" in (m.last_request.url + (m.last_request.text or ""))


@pytest.mark.asyncio
@pytest.mark.parametrize("name,http_method,url", MOCKED_ENDPOINTS)
async def test_new_endpoint_request_async(name, http_method, url):
    client = AsyncClient("api_key", "api_secret")
    try:
        with aioresponses() as m:
            m.add(
                re.compile(re.escape(url) + r"(\?.*)?$"), method=http_method, payload={}
            )
            await getattr(client, name)()
        assert len(m.requests) == 1
        ((method, _),) = m.requests.keys()
        assert method == http_method
    finally:
        await client.close_connection()


DELIST_ENDPOINTS = [
    (
        "get_margin_delist_schedule",
        "https://api.binance.com/sapi/v1/margin/delist-schedule",
    ),
    (
        "get_spot_delist_schedule",
        "https://api.binance.com/sapi/v1/spot/delist-schedule",
    ),
]


@pytest.mark.parametrize("name,url", DELIST_ENDPOINTS)
def test_delist_schedule_url(name, url):
    client = Client("api_key", "api_secret", ping=False)
    with requests_mock.mock() as m:
        m.get(requests_mock.ANY, json=[])
        getattr(client, name)()
    assert m.last_request.url.split("?")[0] == url


@pytest.mark.asyncio
@pytest.mark.parametrize("name,url", DELIST_ENDPOINTS)
async def test_delist_schedule_url_async(name, url):
    client = AsyncClient("api_key", "api_secret")
    try:
        with aioresponses() as m:
            m.get(re.compile(".*"), payload=[])
            await getattr(client, name)()
        ((_, requested),) = m.requests.keys()
        assert str(requested).split("?")[0] == url
    finally:
        await client.close_connection()


def _opo_params(price):
    return {
        "symbol": SYMBOL,
        "workingType": "LIMIT",
        "workingSide": "BUY",
        "workingPrice": str(round(price * 0.9, 2)),
        "workingQuantity": "0.001",
        "workingTimeInForce": "GTC",
        "pendingType": "LIMIT",
        "pendingSide": "SELL",
        "pendingPrice": str(round(price * 1.1, 2)),
        "pendingTimeInForce": "GTC",
    }


def _opoco_params(price):
    return {
        "symbol": SYMBOL,
        "workingType": "LIMIT",
        "workingSide": "BUY",
        "workingPrice": str(round(price * 0.9, 2)),
        "workingQuantity": "0.001",
        "workingTimeInForce": "GTC",
        "pendingSide": "SELL",
        "pendingAboveType": "LIMIT_MAKER",
        "pendingAbovePrice": str(round(price * 1.1, 2)),
        "pendingBelowType": "STOP_LOSS_LIMIT",
        "pendingBelowStopPrice": str(round(price * 0.88, 2)),
        "pendingBelowPrice": str(round(price * 0.87, 2)),
        "pendingBelowTimeInForce": "GTC",
    }


def _limit_order_params(price):
    return {
        "symbol": SYMBOL,
        "side": "BUY",
        "type": "LIMIT",
        "timeInForce": "GTC",
        "quantity": "0.002",
        "price": str(round(price * 0.9, 2)),
    }


# ---------------------------------------------------------------- demo: sync


def test_execution_rules(demoClient):
    rules = demoClient.v3_get_execution_rules(symbol=SYMBOL)
    assert rules["symbolRules"][0]["symbol"] == SYMBOL
    assert demoClient.ws_get_execution_rules(symbol=SYMBOL)["symbolRules"]


def test_reference_price(demoClient):
    assert demoClient.v3_get_reference_price(symbol=SYMBOL)["symbol"] == SYMBOL
    assert demoClient.ws_get_reference_price(symbol=SYMBOL)["symbol"] == SYMBOL
    calc = demoClient.v3_get_reference_price_calculation(symbol=SYMBOL)
    assert "calculationType" in calc
    assert "calculationType" in demoClient.ws_get_reference_price_calculation(
        symbol=SYMBOL
    )


def test_historical_block_trades(demoClient):
    assert isinstance(
        demoClient.v3_get_historical_block_trades(symbol=SYMBOL, fromId=0), list
    )
    assert isinstance(
        demoClient.ws_get_historical_block_trades(symbol=SYMBOL, fromId=0), list
    )


def test_my_filters(demoClient):
    assert "symbolFilters" in demoClient.v3_get_my_filters(symbol=SYMBOL)
    assert "symbolFilters" in demoClient.ws_get_my_filters(symbol=SYMBOL)


def test_all_order_lists(demoClient):
    assert isinstance(demoClient.ws_get_all_order_lists(limit=1), list)


def test_order_amend_keep_priority(demoClient):
    price = float(demoClient.get_symbol_ticker(symbol=SYMBOL)["price"])
    order = demoClient.create_order(**_limit_order_params(price))
    try:
        amended = demoClient.v3_put_order_amend_keep_priority(
            symbol=SYMBOL, orderId=order["orderId"], newQty="0.001"
        )
        assert float(amended["amendedOrder"]["qty"]) == pytest.approx(0.001)
        amended = demoClient.ws_order_amend_keep_priority(
            symbol=SYMBOL, orderId=order["orderId"], newQty="0.0005"
        )
        assert float(amended["amendedOrder"]["qty"]) == pytest.approx(0.0005)
        amendments = demoClient.v3_get_order_amendments(
            symbol=SYMBOL, orderId=order["orderId"]
        )
        assert len(amendments) == 2
        assert (
            len(
                demoClient.ws_get_order_amendments(
                    symbol=SYMBOL, orderId=order["orderId"]
                )
            )
            == 2
        )
    finally:
        demoClient.cancel_order(symbol=SYMBOL, orderId=order["orderId"])


@pytest.mark.parametrize(
    "method,build",
    [
        ("v3_post_order_list_opo", _opo_params),
        ("ws_create_opo_order", _opo_params),
        ("v3_post_order_list_opoco", _opoco_params),
        ("ws_create_opoco_order", _opoco_params),
    ],
)
def test_opo_order_lists(demoClient, method, build):
    price = float(demoClient.get_symbol_ticker(symbol=SYMBOL)["price"])
    order_list = getattr(demoClient, method)(**build(price))
    try:
        assert order_list["listOrderStatus"] == "EXECUTING"
    finally:
        demoClient.v3_delete_order_list(
            symbol=SYMBOL, orderListId=order_list["orderListId"]
        )


def test_futures_trading_schedule(demoClient):
    assert "marketSchedules" in demoClient.futures_v1_get_trading_schedule()


# --------------------------------------------------------------- demo: async


@pytest.mark.asyncio
async def test_execution_rules_async(demoClientAsync):
    rules = await demoClientAsync.v3_get_execution_rules(symbol=SYMBOL)
    assert rules["symbolRules"][0]["symbol"] == SYMBOL
    assert (await demoClientAsync.ws_get_execution_rules(symbol=SYMBOL))["symbolRules"]


@pytest.mark.asyncio
async def test_reference_price_async(demoClientAsync):
    c = demoClientAsync
    assert (await c.v3_get_reference_price(symbol=SYMBOL))["symbol"] == SYMBOL
    assert (await c.ws_get_reference_price(symbol=SYMBOL))["symbol"] == SYMBOL
    assert "calculationType" in await c.v3_get_reference_price_calculation(
        symbol=SYMBOL
    )
    assert "calculationType" in await c.ws_get_reference_price_calculation(
        symbol=SYMBOL
    )


@pytest.mark.asyncio
async def test_historical_block_trades_async(demoClientAsync):
    c = demoClientAsync
    assert isinstance(
        await c.v3_get_historical_block_trades(symbol=SYMBOL, fromId=0), list
    )
    assert isinstance(
        await c.ws_get_historical_block_trades(symbol=SYMBOL, fromId=0), list
    )


@pytest.mark.asyncio
async def test_my_filters_async(demoClientAsync):
    assert "symbolFilters" in await demoClientAsync.v3_get_my_filters(symbol=SYMBOL)
    assert "symbolFilters" in await demoClientAsync.ws_get_my_filters(symbol=SYMBOL)


@pytest.mark.asyncio
async def test_all_order_lists_async(demoClientAsync):
    assert isinstance(await demoClientAsync.ws_get_all_order_lists(limit=1), list)


@pytest.mark.asyncio
async def test_order_amend_keep_priority_async(demoClientAsync):
    c = demoClientAsync
    price = float((await c.get_symbol_ticker(symbol=SYMBOL))["price"])
    order = await c.create_order(**_limit_order_params(price))
    try:
        amended = await c.v3_put_order_amend_keep_priority(
            symbol=SYMBOL, orderId=order["orderId"], newQty="0.001"
        )
        assert float(amended["amendedOrder"]["qty"]) == pytest.approx(0.001)
        amended = await c.ws_order_amend_keep_priority(
            symbol=SYMBOL, orderId=order["orderId"], newQty="0.0005"
        )
        assert float(amended["amendedOrder"]["qty"]) == pytest.approx(0.0005)
        assert (
            len(
                await c.v3_get_order_amendments(symbol=SYMBOL, orderId=order["orderId"])
            )
            == 2
        )
        assert (
            len(
                await c.ws_get_order_amendments(symbol=SYMBOL, orderId=order["orderId"])
            )
            == 2
        )
    finally:
        await c.cancel_order(symbol=SYMBOL, orderId=order["orderId"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method,build",
    [
        ("v3_post_order_list_opo", _opo_params),
        ("ws_create_opo_order", _opo_params),
        ("v3_post_order_list_opoco", _opoco_params),
        ("ws_create_opoco_order", _opoco_params),
    ],
)
async def test_opo_order_lists_async(demoClientAsync, method, build):
    c = demoClientAsync
    price = float((await c.get_symbol_ticker(symbol=SYMBOL))["price"])
    order_list = await getattr(c, method)(**build(price))
    try:
        assert order_list["listOrderStatus"] == "EXECUTING"
    finally:
        await c.v3_delete_order_list(
            symbol=SYMBOL, orderListId=order_list["orderListId"]
        )


@pytest.mark.asyncio
async def test_futures_trading_schedule_async(demoClientAsync):
    assert "marketSchedules" in await demoClientAsync.futures_v1_get_trading_schedule()


@pytest.mark.asyncio
async def test_futures_coin_countdown_cancel_all_async(demoClientAsync):
    res = await demoClientAsync.futures_coin_countdown_cancel_all(
        symbol="BTCUSD_PERP", countdownTime=0
    )
    assert res["symbol"] == "BTCUSD_PERP"


@pytest.mark.asyncio
async def test_reference_price_socket(demoClientAsync):
    import asyncio

    from binance.ws.streams import BinanceSocketManager

    bm = BinanceSocketManager(demoClientAsync)
    async with bm.reference_price_socket(SYMBOL) as stream:
        msg = await asyncio.wait_for(stream.recv(), timeout=15)
    assert msg["e"] == "referencePrice"
    assert msg["s"] == SYMBOL


def test_new_stream_paths():
    from binance.ws.streams import BinanceSocketManager

    client = AsyncClient("api_key", "api_secret")
    bm = BinanceSocketManager(client)
    assert bm.block_trade_socket(SYMBOL)._path == "btcusdt@blockTrade"
    assert bm.reference_price_socket(SYMBOL)._path == "btcusdt@referencePrice"


# ------------------------------------------- COIN-M algo orders and WS API

COIN_SYMBOL = "BTCUSD_PERP"
# separate symbol so the sync and async "cancel all" calls don't race under xdist
COIN_SYMBOL_ASYNC = "ETHUSD_PERP"


def _coin_price(ticker):
    return float(ticker[0]["price"])


def test_futures_coin_algo_orders(demoClient):
    c = demoClient
    price = _coin_price(c.futures_coin_symbol_ticker(symbol=COIN_SYMBOL))
    order = c.futures_coin_create_algo_order(
        symbol=COIN_SYMBOL,
        side="BUY",
        type="STOP_MARKET",
        quantity=1,
        triggerPrice=round(price * 1.3, 1),
    )
    try:
        assert order["algoType"] == "CONDITIONAL"
        open_ids = [
            o["algoId"] for o in c.futures_coin_get_open_algo_orders(symbol=COIN_SYMBOL)
        ]
        assert order["algoId"] in open_ids
        assert c.futures_coin_get_algo_order(algoId=order["algoId"])["algoId"] == (
            order["algoId"]
        )
    finally:
        c.futures_coin_cancel_algo_order(algoId=order["algoId"])
    assert c.futures_coin_get_all_algo_orders(symbol=COIN_SYMBOL, limit=1)
    c.futures_coin_cancel_all_algo_open_orders(symbol=COIN_SYMBOL)


@pytest.mark.asyncio
async def test_futures_coin_algo_orders_async(demoClientAsync):
    c = demoClientAsync
    price = _coin_price(await c.futures_coin_symbol_ticker(symbol=COIN_SYMBOL_ASYNC))
    order = await c.futures_coin_create_algo_order(
        symbol=COIN_SYMBOL_ASYNC,
        side="BUY",
        type="STOP_MARKET",
        quantity=1,
        triggerPrice=round(price * 1.3, 1),
    )
    try:
        assert order["algoType"] == "CONDITIONAL"
        open_orders = await c.futures_coin_get_open_algo_orders(symbol=COIN_SYMBOL_ASYNC)
        assert order["algoId"] in [o["algoId"] for o in open_orders]
    finally:
        await c.futures_coin_cancel_algo_order(algoId=order["algoId"])
    assert await c.futures_coin_get_all_algo_orders(symbol=COIN_SYMBOL_ASYNC, limit=1)
    await c.futures_coin_cancel_all_algo_open_orders(symbol=COIN_SYMBOL_ASYNC)


def test_ws_futures_coin_orders(demoClient):
    c = demoClient
    price = round(
        _coin_price(c.futures_coin_symbol_ticker(symbol=COIN_SYMBOL)) * 0.8, 1
    )
    order = c.ws_futures_coin_create_order(
        symbol=COIN_SYMBOL,
        side="BUY",
        type="LIMIT",
        timeInForce="GTC",
        quantity=1,
        price=price,
    )
    try:
        fetched = c.ws_futures_coin_get_order(
            symbol=COIN_SYMBOL, orderId=order["orderId"]
        )
        assert fetched["orderId"] == order["orderId"]
        edited = c.ws_futures_coin_edit_order(
            symbol=COIN_SYMBOL,
            orderId=order["orderId"],
            side="BUY",
            quantity=2,
            price=price,
        )
        assert edited["origQty"] == "2"
    finally:
        c.ws_futures_coin_cancel_order(symbol=COIN_SYMBOL, orderId=order["orderId"])
    assert isinstance(c.ws_futures_coin_account_balance(), list)
    assert isinstance(c.ws_futures_coin_account_position(), list)
    assert "assets" in c.ws_futures_coin_account_status()


@pytest.mark.asyncio
async def test_ws_futures_coin_orders_async(demoClientAsync):
    c = demoClientAsync
    ticker = await c.futures_coin_symbol_ticker(symbol=COIN_SYMBOL)
    price = _coin_price(ticker)
    order = await c.ws_futures_coin_create_order(
        symbol=COIN_SYMBOL,
        side="BUY",
        type="LIMIT",
        timeInForce="GTC",
        quantity=1,
        price=round(price * 0.8, 1),
    )
    try:
        fetched = await c.futures_coin_get_open_order(
            symbol=COIN_SYMBOL, orderId=order["orderId"]
        )
        assert fetched["orderId"] == order["orderId"]
    finally:
        await c.ws_futures_coin_cancel_order(
            symbol=COIN_SYMBOL, orderId=order["orderId"]
        )
    algo = await c.ws_futures_coin_create_algo_order(
        symbol=COIN_SYMBOL,
        side="BUY",
        type="STOP_MARKET",
        quantity=1,
        triggerPrice=round(price * 1.3, 1),
    )
    await c.ws_futures_coin_cancel_algo_order(algoId=algo["algoId"])
    assert isinstance(await c.ws_futures_coin_account_balance(), list)


def test_futures_v3_get_account(demoClient):
    assert "totalWalletBalance" in demoClient.futures_v3_get_account()


@pytest.mark.asyncio
async def test_futures_v3_get_account_async(demoClientAsync):
    assert "totalWalletBalance" in await demoClientAsync.futures_v3_get_account()


def test_sync_async_parity():
    """Every public Client method must exist on AsyncClient."""
    import inspect

    def names(cls):
        return {
            n
            for n, _ in inspect.getmembers(cls, inspect.isfunction)
            if not n.startswith("_")
        }

    assert names(Client) - names(AsyncClient) == set()


def test_more_new_stream_paths():
    from binance.enums import FuturesType
    from binance.ws.streams import BinanceSocketManager

    bm = BinanceSocketManager(AsyncClient("api_key", "api_secret"))
    market = "wss://fstream.binance.com/market/"
    coin = "wss://dstream.binance.com/"
    cases = [
        (bm.avg_price_socket(SYMBOL), "btcusdt@avgPrice", None),
        (bm.symbol_ticker_window_socket(SYMBOL, "4h"), "btcusdt@ticker_4h", None),
        (bm.ticker_window_socket("1d"), "!ticker_1d@arr", None),
        (bm.futures_force_order_socket(), "!forceOrder@arr", market),
        (bm.futures_force_order_socket(SYMBOL), "btcusdt@forceOrder", market),
        (
            bm.futures_force_order_socket("BTCUSD_PERP", FuturesType.COIN_M),
            "btcusd_perp@forceOrder",
            coin,
        ),
        (bm.futures_composite_index_socket("DEFIUSDT"), "defiusdt@compositeIndex", market),
        (bm.futures_asset_index_socket(), "!assetIndex@arr", market),
        (bm.futures_asset_index_socket("BTCUSD"), "btcusd@assetIndex", market),
        (bm.futures_trading_session_socket(), "tradingSession", market),
        (
            bm.futures_coin_index_price_kline_socket("BTCUSD", "5m"),
            "btcusd@indexPriceKline_5m",
            coin,
        ),
        (
            bm.futures_coin_mark_price_kline_socket("BTCUSD_PERP"),
            "btcusd_perp@markPriceKline_1m",
            coin,
        ),
        # <pair>@indexPrice@1s was removed by Binance on 2026-06-30
        (bm.index_price_socket("BTCUSD"), "btcusd@indexPrice", coin),
    ]
    for socket, path, url in cases:
        assert socket._path == path
        if url:
            assert socket._url == url


# ------------------------- session methods, filters, plain-text responses


def test_ws_session_methods(demoClient):
    status = demoClient.ws_session_status()
    assert "connectedSince" in status
    assert isinstance(demoClient.ws_session_subscriptions(), list)
    assert "connectedSince" in demoClient.ws_session_logout()


@pytest.mark.asyncio
async def test_ws_session_methods_async(demoClientAsync):
    assert "connectedSince" in await demoClientAsync.ws_session_status()
    assert isinstance(await demoClientAsync.ws_session_subscriptions(), list)
    assert "connectedSince" in await demoClientAsync.ws_session_logout()


def test_ws_api_signature_with_filter():
    """`filter` is signed as compact JSON with sorted keys, not url-encoded."""
    client = Client("api_key", "api_secret", ping=False)
    signed = {}
    client._hmac_signature = lambda query: signed.setdefault("query", query)
    client._generate_ws_api_signature(
        {
            "apiKey": "api_key",
            "filter": {"x": ["TRADE"], "e": ["executionReport"], "s": ["BTCUSDT"]},
            "timestamp": 1,
        }
    )
    assert signed["query"] == (
        'apiKey=api_key&filter={"e":["executionReport"],"s":["BTCUSDT"],"x":["TRADE"]}'
        "&timestamp=1"
    )


@pytest.mark.asyncio
async def test_user_socket_filter(demoClientAsync):
    import asyncio

    from binance.ws.streams import BinanceSocketManager

    c = demoClientAsync
    bm = BinanceSocketManager(c)
    price = float((await c.get_symbol_ticker(symbol=SYMBOL))["price"])
    events = []
    async with bm.user_socket(
        filter={"e": ["executionReport"], "x": ["CANCELED"]}
    ) as stream:
        order = await c.create_order(**_limit_order_params(price))
        await c.cancel_order(symbol=SYMBOL, orderId=order["orderId"])
        try:
            while True:
                msg = await asyncio.wait_for(stream.recv(), timeout=5)
                events.append((msg.get("e"), msg.get("x")))
        except asyncio.TimeoutError:
            pass
    # the NEW execution report is filtered out, only the cancel is delivered
    assert events == [("executionReport", "CANCELED")]


STOCK_CONTRACT_ENDPOINTS = [
    ("futures_v1_post_stock_contract", "https://fapi.binance.com/fapi/v1/stock/contract"),
    ("papi_v1_post_um_stock_contract", "https://papi.binance.com/papi/v1/um/stock/contract"),
    ("options_v1_post_stock_contract", "https://eapi.binance.com/eapi/v1/stock/contract"),
]


@pytest.mark.parametrize("name,url", STOCK_CONTRACT_ENDPOINTS)
def test_stock_contract_plain_text_response(name, url):
    client = Client("api_key", "api_secret", ping=False)
    with requests_mock.mock() as m:
        m.post(url, text="SUCCESS")
        assert getattr(client, name)() == {"msg": "SUCCESS"}
        m.post(url, text="<html>oops</html>")
        with pytest.raises(BinanceRequestException):
            getattr(client, name)()


@pytest.mark.asyncio
@pytest.mark.parametrize("name,url", STOCK_CONTRACT_ENDPOINTS)
async def test_stock_contract_plain_text_response_async(name, url):
    client = AsyncClient("api_key", "api_secret")
    try:
        with aioresponses() as m:
            m.post(re.compile(re.escape(url) + r"(\?.*)?$"), body="SUCCESS")
            assert await getattr(client, name)() == {"msg": "SUCCESS"}
    finally:
        await client.close_connection()


def test_futures_stock_contract_demo(demoClient):
    assert demoClient.futures_v1_post_stock_contract() == {"msg": "SUCCESS"}


def test_kline_socket_timezone_offset():
    from binance.ws.streams import BinanceSocketManager

    bm = BinanceSocketManager(AsyncClient("api_key", "api_secret"))
    assert bm.kline_socket(SYMBOL, "1m")._path == "btcusdt@kline_1m"
    assert (
        bm.kline_socket(SYMBOL, "1m", timezone_offset="+08:00")._path
        == "btcusdt@kline_1m@+08:00"
    )


def test_download_link_alias():
    client = Client("api_key", "api_secret", ping=False)
    url = "https://dapi.binance.com/dapi/v1/order/asyn/id"
    with requests_mock.mock() as m:
        m.get(url, json={"status": "completed"})
        assert client.futures_coin_account_order_history_download_link(downloadId="1")
        assert client.futures_coin_accout_order_history_download_link(downloadId="1")
    assert m.call_count == 2


def test_coin_futures_user_socket_url():
    """The COIN-M user socket must follow the client's environment."""
    from binance.ws.streams import BinanceSocketManager

    for kwargs, host in (
        ({}, "wss://dstream.binance.com/"),
        ({"demo": True}, "wss://dstream.binancefuture.com/"),
        ({"testnet": True}, "wss://dstream.binancefuture.com/"),
    ):
        bm = BinanceSocketManager(AsyncClient("api_key", "api_secret", **kwargs))
        assert bm.coin_futures_user_socket()._url == host


def test_user_socket_filter_not_shared():
    """A filtered user socket must not reuse the cached unfiltered one."""
    from binance.ws.streams import BinanceSocketManager

    bm = BinanceSocketManager(AsyncClient("api_key", "api_secret"))
    plain = bm.user_socket()
    filtered = bm.user_socket(filter={"x": ["TRADE"]})
    assert plain is not filtered
    assert plain._user_data_filter is None
    assert filtered._user_data_filter == {"x": ["TRADE"]}
    assert bm.user_socket() is plain
    assert bm.user_socket(filter={"x": ["TRADE"]}) is filtered


@pytest.mark.asyncio
async def test_coin_futures_user_socket_events(demoClientAsync):
    import asyncio

    from binance.ws.streams import BinanceSocketManager

    c = demoClientAsync
    events = []
    async with BinanceSocketManager(c).coin_futures_user_socket() as stream:
        for side in ("BUY", "SELL"):
            await c.futures_coin_create_order(
                symbol=COIN_SYMBOL_ASYNC, side=side, type="MARKET", quantity=1
            )
        try:
            while True:
                msg = await asyncio.wait_for(stream.recv(), timeout=6)
                events.append((msg.get("e"), (msg.get("o") or {}).get("X")))
        except asyncio.TimeoutError:
            pass
    assert ("ORDER_TRADE_UPDATE", "FILLED") in events
