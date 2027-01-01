"""Endpoint paths that follow Binance API changes, checked against a mocked transport."""

import hashlib
import hmac
import json
import re
import time
import warnings
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest
import requests_mock
from aioresponses import aioresponses

from binance import BinanceSocketManager
from binance.async_client import AsyncClient
from binance.client import Client
from binance.exceptions import BinanceAPIException
from binance.ws.keepalive_websocket import KeepAliveWebsocket

SAPI = "https://api.binance.com/sapi/v1/"

SIGNED_ENDPOINTS = [
    (
        "margin_v1_get_algo_futures_historical_orders",
        "GET",
        "https://api.binance.com/sapi/v1/algo/futures/historicalOrders",
    ),
    (
        "margin_v1_get_algo_futures_open_orders",
        "GET",
        "https://api.binance.com/sapi/v1/algo/futures/openOrders",
    ),
    (
        "margin_v1_get_algo_futures_sub_orders",
        "GET",
        "https://api.binance.com/sapi/v1/algo/futures/subOrders",
    ),
    (
        "margin_v2_get_loan_flexible_liquidation_history",
        "GET",
        "https://api.binance.com/sapi/v2/loan/flexible/liquidation/history",
    ),
    (
        "margin_v2_get_loan_interest_rate_history",
        "GET",
        "https://api.binance.com/sapi/v2/loan/interestRateHistory",
    ),
    (
        "papi_v1_get_cm_algo_algo_order",
        "GET",
        "https://papi.binance.com/papi/v1/cm/algo/algoOrder",
    ),
    (
        "papi_v1_get_cm_algo_all_algo_orders",
        "GET",
        "https://papi.binance.com/papi/v1/cm/algo/allAlgoOrders",
    ),
    (
        "papi_v1_delete_cm_algo_all_open_orders",
        "DELETE",
        "https://papi.binance.com/papi/v1/cm/algo/allOpenOrders",
    ),
    (
        "papi_v1_get_cm_algo_open_algo_orders",
        "GET",
        "https://papi.binance.com/papi/v1/cm/algo/openAlgoOrders",
    ),
    (
        "papi_v1_delete_cm_algo_order",
        "DELETE",
        "https://papi.binance.com/papi/v1/cm/algo/order",
    ),
    (
        "papi_v1_post_cm_algo_order",
        "POST",
        "https://papi.binance.com/papi/v1/cm/algo/order",
    ),
    (
        "margin_v1_get_portfolio_account",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/account",
    ),
    (
        "margin_v1_post_portfolio_auto_collection",
        "POST",
        "https://api.binance.com/sapi/v1/portfolio/auto-collection",
    ),
    (
        "margin_v1_post_portfolio_bnb_transfer",
        "POST",
        "https://api.binance.com/sapi/v1/portfolio/bnb-transfer",
    ),
    (
        "margin_v1_get_portfolio_earn_asset_balance",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/earn-asset-balance",
    ),
    (
        "margin_v1_post_portfolio_earn_asset_transfer",
        "POST",
        "https://api.binance.com/sapi/v1/portfolio/earn-asset-transfer",
    ),
    (
        "margin_v1_get_portfolio_interest_history",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/interest-history",
    ),
    (
        "margin_v1_get_portfolio_margin_asset_leverage",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/margin-asset-leverage",
    ),
    (
        "margin_v1_get_portfolio_pm_loan",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/pmLoan",
    ),
    (
        "margin_v1_get_portfolio_pmloan_history",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/pmloan-history",
    ),
    (
        "margin_v1_post_portfolio_repay",
        "POST",
        "https://api.binance.com/sapi/v1/portfolio/repay",
    ),
    (
        "margin_v1_post_portfolio_repay_futures_negative_balance",
        "POST",
        "https://api.binance.com/sapi/v1/portfolio/repay-futures-negative-balance",
    ),
    (
        "margin_v1_get_portfolio_repay_futures_switch",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/repay-futures-switch",
    ),
    (
        "margin_v1_get_fiat_get_order_detail",
        "GET",
        "https://api.binance.com/sapi/v1/fiat/get-order-detail",
    ),
    (
        "margin_v1_get_margin_api_key_list",
        "GET",
        "https://api.binance.com/sapi/v1/margin/api-key-list",
    ),
    (
        "margin_v1_post_margin_api_key",
        "POST",
        "https://api.binance.com/sapi/v1/margin/apiKey",
    ),
    (
        "margin_v1_delete_margin_api_key",
        "DELETE",
        "https://api.binance.com/sapi/v1/margin/apiKey",
    ),
    (
        "margin_v1_get_margin_api_key",
        "GET",
        "https://api.binance.com/sapi/v1/margin/apiKey",
    ),
    (
        "margin_v1_put_margin_api_key_ip",
        "PUT",
        "https://api.binance.com/sapi/v1/margin/apiKey/ip",
    ),
    (
        "margin_v1_get_margin_my_prevented_matches",
        "GET",
        "https://api.binance.com/sapi/v1/margin/myPreventedMatches",
    ),
    (
        "margin_v2_get_margin_capital_flow",
        "GET",
        "https://api.binance.com/sapi/v2/margin/capital-flow",
    ),
    (
        "margin_v1_get_rebate_tax_query",
        "GET",
        "https://api.binance.com/sapi/v1/rebate/taxQuery",
    ),
    (
        "margin_v1_get_bfusd_account",
        "GET",
        "https://api.binance.com/sapi/v1/bfusd/account",
    ),
    (
        "margin_v1_get_bfusd_history_rate_history",
        "GET",
        "https://api.binance.com/sapi/v1/bfusd/history/rateHistory",
    ),
    (
        "margin_v1_get_bfusd_history_redemption_history",
        "GET",
        "https://api.binance.com/sapi/v1/bfusd/history/redemptionHistory",
    ),
    (
        "margin_v1_get_bfusd_history_rewards_history",
        "GET",
        "https://api.binance.com/sapi/v1/bfusd/history/rewardsHistory",
    ),
    (
        "margin_v1_get_bfusd_history_subscription_history",
        "GET",
        "https://api.binance.com/sapi/v1/bfusd/history/subscriptionHistory",
    ),
    (
        "margin_v1_post_bfusd_redeem",
        "POST",
        "https://api.binance.com/sapi/v1/bfusd/redeem",
    ),
    (
        "margin_v1_post_bfusd_subscribe",
        "POST",
        "https://api.binance.com/sapi/v1/bfusd/subscribe",
    ),
    (
        "margin_v1_get_rwusd_account",
        "GET",
        "https://api.binance.com/sapi/v1/rwusd/account",
    ),
    (
        "margin_v1_get_rwusd_history_rate_history",
        "GET",
        "https://api.binance.com/sapi/v1/rwusd/history/rateHistory",
    ),
    (
        "margin_v1_get_rwusd_history_redemption_history",
        "GET",
        "https://api.binance.com/sapi/v1/rwusd/history/redemptionHistory",
    ),
    (
        "margin_v1_get_rwusd_history_rewards_history",
        "GET",
        "https://api.binance.com/sapi/v1/rwusd/history/rewardsHistory",
    ),
    (
        "margin_v1_get_rwusd_history_subscription_history",
        "GET",
        "https://api.binance.com/sapi/v1/rwusd/history/subscriptionHistory",
    ),
    ("margin_v1_get_rwusd_quota", "GET", "https://api.binance.com/sapi/v1/rwusd/quota"),
    (
        "margin_v1_post_rwusd_redeem",
        "POST",
        "https://api.binance.com/sapi/v1/rwusd/redeem",
    ),
    (
        "margin_v1_post_rwusd_subscribe",
        "POST",
        "https://api.binance.com/sapi/v1/rwusd/subscribe",
    ),
    (
        "margin_v1_get_simple_earn_flexible_history_collateral_record",
        "GET",
        "https://api.binance.com/sapi/v1/simple-earn/flexible/history/collateralRecord",
    ),
    (
        "margin_v1_get_simple_earn_flexible_history_rate_history",
        "GET",
        "https://api.binance.com/sapi/v1/simple-earn/flexible/history/rateHistory",
    ),
    (
        "margin_v1_get_simple_earn_flexible_history_rewards_record",
        "GET",
        "https://api.binance.com/sapi/v1/simple-earn/flexible/history/rewardsRecord",
    ),
    (
        "margin_v1_get_simple_earn_flexible_personal_left_quota",
        "GET",
        "https://api.binance.com/sapi/v1/simple-earn/flexible/personalLeftQuota",
    ),
    (
        "margin_v1_post_simple_earn_flexible_set_auto_subscribe",
        "POST",
        "https://api.binance.com/sapi/v1/simple-earn/flexible/setAutoSubscribe",
    ),
    (
        "margin_v1_get_simple_earn_flexible_subscription_preview",
        "GET",
        "https://api.binance.com/sapi/v1/simple-earn/flexible/subscriptionPreview",
    ),
    (
        "margin_v1_get_simple_earn_locked_history_rewards_record",
        "GET",
        "https://api.binance.com/sapi/v1/simple-earn/locked/history/rewardsRecord",
    ),
    (
        "margin_v1_get_simple_earn_locked_personal_left_quota",
        "GET",
        "https://api.binance.com/sapi/v1/simple-earn/locked/personalLeftQuota",
    ),
    (
        "margin_v1_post_simple_earn_locked_set_auto_subscribe",
        "POST",
        "https://api.binance.com/sapi/v1/simple-earn/locked/setAutoSubscribe",
    ),
    (
        "margin_v1_get_simple_earn_locked_subscription_preview",
        "GET",
        "https://api.binance.com/sapi/v1/simple-earn/locked/subscriptionPreview",
    ),
    (
        "margin_v1_get_eth_staking_eth_history_rate_history",
        "GET",
        "https://api.binance.com/sapi/v1/eth-staking/eth/history/rateHistory",
    ),
    (
        "margin_v1_get_eth_staking_eth_quota",
        "GET",
        "https://api.binance.com/sapi/v1/eth-staking/eth/quota",
    ),
    (
        "margin_v1_get_eth_staking_wbeth_history_unwrap_history",
        "GET",
        "https://api.binance.com/sapi/v1/eth-staking/wbeth/history/unwrapHistory",
    ),
    (
        "margin_v1_get_eth_staking_wbeth_history_wrap_history",
        "GET",
        "https://api.binance.com/sapi/v1/eth-staking/wbeth/history/wrapHistory",
    ),
    (
        "margin_v1_get_onchain_yields_account",
        "GET",
        "https://api.binance.com/sapi/v1/onchain-yields/account",
    ),
    (
        "margin_v1_get_onchain_yields_locked_history_redemption_record",
        "GET",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/history/redemptionRecord",
    ),
    (
        "margin_v1_get_onchain_yields_locked_history_rewards_record",
        "GET",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/history/rewardsRecord",
    ),
    (
        "margin_v1_get_onchain_yields_locked_history_subscription_record",
        "GET",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/history/subscriptionRecord",
    ),
    (
        "margin_v1_get_onchain_yields_locked_list",
        "GET",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/list",
    ),
    (
        "margin_v1_get_onchain_yields_locked_personal_left_quota",
        "GET",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/personalLeftQuota",
    ),
    (
        "margin_v1_get_onchain_yields_locked_position",
        "GET",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/position",
    ),
    (
        "margin_v1_post_onchain_yields_locked_redeem",
        "POST",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/redeem",
    ),
    (
        "margin_v1_post_onchain_yields_locked_set_auto_subscribe",
        "POST",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/setAutoSubscribe",
    ),
    (
        "margin_v1_post_onchain_yields_locked_set_redeem_option",
        "POST",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/setRedeemOption",
    ),
    (
        "margin_v1_post_onchain_yields_locked_subscribe",
        "POST",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/subscribe",
    ),
    (
        "margin_v1_get_onchain_yields_locked_subscription_preview",
        "GET",
        "https://api.binance.com/sapi/v1/onchain-yields/locked/subscriptionPreview",
    ),
    (
        "margin_v1_get_soft_staking_history_rewards_record",
        "GET",
        "https://api.binance.com/sapi/v1/soft-staking/history/rewardsRecord",
    ),
    (
        "margin_v1_get_soft_staking_list",
        "GET",
        "https://api.binance.com/sapi/v1/soft-staking/list",
    ),
    (
        "margin_v1_get_soft_staking_set",
        "GET",
        "https://api.binance.com/sapi/v1/soft-staking/set",
    ),
    (
        "margin_v1_get_loan_vip_accrued_interest",
        "GET",
        "https://api.binance.com/sapi/v1/loan/vip/accruedInterest",
    ),
    (
        "margin_v1_get_loan_vip_collateral_data",
        "GET",
        "https://api.binance.com/sapi/v1/loan/vip/collateral/data",
    ),
    (
        "margin_v1_post_loan_vip_fixed_borrow",
        "POST",
        "https://api.binance.com/sapi/v1/loan/vip/fixed/borrow",
    ),
    (
        "margin_v1_get_loan_vip_fixed_market",
        "GET",
        "https://api.binance.com/sapi/v1/loan/vip/fixed/market",
    ),
    (
        "margin_v1_get_loan_vip_interest_rate_history",
        "GET",
        "https://api.binance.com/sapi/v1/loan/vip/interestRateHistory",
    ),
    (
        "margin_v1_get_loan_vip_request_data",
        "GET",
        "https://api.binance.com/sapi/v1/loan/vip/request/data",
    ),
    (
        "margin_v1_get_address_verify_list",
        "GET",
        "https://api.binance.com/sapi/v1/addressVerify/list",
    ),
    (
        "margin_v1_get_capital_withdraw_address_list",
        "GET",
        "https://api.binance.com/sapi/v1/capital/withdraw/address/list",
    ),
    (
        "margin_v1_post_capital_withdraw_cancel",
        "POST",
        "https://api.binance.com/sapi/v1/capital/withdraw/cancel",
    ),
    (
        "margin_v1_get_capital_withdraw_quota",
        "GET",
        "https://api.binance.com/sapi/v1/capital/withdraw/quota",
    ),
    (
        "margin_v1_put_localentity_broker_deposit_provide_info",
        "PUT",
        "https://api.binance.com/sapi/v1/localentity/broker/deposit/provide-info",
    ),
    (
        "margin_v1_post_localentity_broker_withdraw_apply",
        "POST",
        "https://api.binance.com/sapi/v1/localentity/broker/withdraw/apply",
    ),
    (
        "margin_v1_get_localentity_questionnaire_requirements",
        "GET",
        "https://api.binance.com/sapi/v1/localentity/questionnaire-requirements",
    ),
    (
        "margin_v2_get_localentity_deposit_history",
        "GET",
        "https://api.binance.com/sapi/v2/localentity/deposit/history",
    ),
    (
        "margin_v2_put_localentity_deposit_provide_info",
        "PUT",
        "https://api.binance.com/sapi/v2/localentity/deposit/provide-info",
    ),
]

UNSIGNED_ENDPOINTS = [
    (
        "options_v1_delete_listen_key",
        "DELETE",
        "https://eapi.binance.com/eapi/v1/listenKey",
    ),
    ("options_v1_put_listen_key", "PUT", "https://eapi.binance.com/eapi/v1/listenKey"),
    (
        "options_v1_post_listen_key",
        "POST",
        "https://eapi.binance.com/eapi/v1/listenKey",
    ),
    (
        "margin_v1_get_portfolio_asset_index_price",
        "GET",
        "https://api.binance.com/sapi/v1/portfolio/asset-index-price",
    ),
    (
        "margin_v2_get_portfolio_retail_collateral_rate",
        "GET",
        "https://api.binance.com/sapi/v2/portfolio/retail/collateralRate",
    ),
    (
        "margin_v1_get_margin_limit_price_pairs",
        "GET",
        "https://api.binance.com/sapi/v1/margin/limit-price-pairs",
    ),
    (
        "margin_v1_get_margin_list_schedule",
        "GET",
        "https://api.binance.com/sapi/v1/margin/list-schedule",
    ),
    (
        "margin_v1_get_margin_restricted_asset",
        "GET",
        "https://api.binance.com/sapi/v1/margin/restricted-asset",
    ),
    (
        "margin_v1_get_margin_risk_based_liquidation_ratio",
        "GET",
        "https://api.binance.com/sapi/v1/margin/risk-based-liquidation-ratio",
    ),
    (
        "margin_v1_get_spot_open_symbol_list",
        "GET",
        "https://api.binance.com/sapi/v1/spot/open-symbol-list",
    ),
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
]

ENDPOINTS = [(*e, True) for e in SIGNED_ENDPOINTS] + [
    (*e, False) for e in UNSIGNED_ENDPOINTS
]

# (method, arguments, http method, path, parameters the library must send)
REPLACED_ENDPOINTS = [
    (
        "create_margin_loan",
        {"asset": "BTC", "amount": "1"},
        "POST",
        "margin/borrow-repay",
        {"type": "BORROW", "isIsolated": "FALSE"},
    ),
    (
        "repay_margin_loan",
        {"asset": "BTC", "amount": "1", "isIsolated": "TRUE", "symbol": "BTCUSDT"},
        "POST",
        "margin/borrow-repay",
        {"type": "REPAY", "isIsolated": "TRUE"},
    ),
    (
        "get_margin_loan_details",
        {"txId": 1},
        "GET",
        "margin/borrow-repay",
        {"type": "BORROW"},
    ),
    (
        "get_margin_repay_details",
        {"txId": 1},
        "GET",
        "margin/borrow-repay",
        {"type": "REPAY"},
    ),
    (
        "transfer_margin_to_spot",
        {"asset": "BTC", "amount": "1"},
        "POST",
        "asset/transfer",
        {"type": "MARGIN_MAIN"},
    ),
    (
        "transfer_spot_to_margin",
        {"asset": "BTC", "amount": "1"},
        "POST",
        "asset/transfer",
        {"type": "MAIN_MARGIN"},
    ),
    (
        "get_isolated_margin_tranfer_history",
        {"symbol": "BTCUSDT", "transFrom": "SPOT"},
        "GET",
        "margin/transfer",
        {"isolatedSymbol": "BTCUSDT", "type": "ROLL_IN"},
    ),
    ("get_margin_dustlog", {}, "GET", "asset/dribblet", {"accountType": "MARGIN"}),
    ("get_margin_dust_assets", {}, "POST", "asset/dust-btc", {"accountType": "MARGIN"}),
    (
        "transfer_margin_dust",
        {"asset": "BTC"},
        "POST",
        "asset/dust",
        {"accountType": "MARGIN"},
    ),
    ("enable_fast_withdraw_switch", {}, "POST", "account/enableFastWithdrawSwitch", {}),
    (
        "disable_fast_withdraw_switch",
        {},
        "POST",
        "account/disableFastWithdrawSwitch",
        {},
    ),
]

# (method, argument, path, response, expected result)
SINGLE_ITEM_METHODS = [
    ("get_margin_asset", {"asset": "BNB"}, "margin/allAssets", "assetName"),
    ("get_margin_symbol", {"symbol": "BNBBTC"}, "margin/allPairs", "symbol"),
    (
        "get_isolated_margin_symbol",
        {"symbol": "BNBBTC"},
        "margin/isolated/allPairs",
        "symbol",
    ),
]

DEPRECATED_METHODS = [
    "papi_create_um_conditional_order",
    "papi_get_um_conditional_open_orders",
    "papi_create_cm_conditional_order",
    "papi_cancel_cm_conditional_all_open_orders",
    "futures_coin_v1_get_pm_account_info",
    "stream_get_listen_key",
    "transfer_spot_to_isolated_margin",
]


def _sent_params(request):
    query = parse_qs(urlsplit(request.url).query)
    query.update(parse_qs(request.text or ""))
    return {k: v[0] for k, v in query.items()}


@pytest.mark.parametrize("name,http_method,url,signed", ENDPOINTS)
def test_endpoint(name, http_method, url, signed):
    client = Client("api_key", "api_secret", ping=False)
    with requests_mock.mock() as m:
        m.register_uri(http_method, url, json={})
        getattr(client, name)(asset="BTC")
    assert m.call_count == 1
    assert ("signature" in _sent_params(m.last_request)) is signed


@pytest.mark.asyncio
@pytest.mark.parametrize("name,http_method,url,signed", ENDPOINTS)
async def test_endpoint_async(name, http_method, url, signed):
    client = AsyncClient("api_key", "api_secret")
    client._request = AsyncMock(return_value={})
    try:
        await getattr(client, name)()
    finally:
        await client.close_connection()
    client._request.assert_awaited_once()
    assert client._request.call_args.args[:3] == (http_method.lower(), url, signed)


@pytest.mark.parametrize("name,args,http_method,path,expected", REPLACED_ENDPOINTS)
def test_replaced_endpoint(name, args, http_method, path, expected):
    client = Client("api_key", "api_secret", ping=False)
    with requests_mock.mock() as m, warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        m.register_uri(http_method, SAPI + path, json={"tranId": 1})
        assert getattr(client, name)(**args) == {"tranId": 1}
    sent = _sent_params(m.last_request)
    assert {k: sent.get(k) for k in expected} == expected
    assert "transFrom" not in sent


@pytest.mark.asyncio
@pytest.mark.parametrize("name,args,http_method,path,expected", REPLACED_ENDPOINTS)
async def test_replaced_endpoint_async(name, args, http_method, path, expected):
    client = AsyncClient("api_key", "api_secret")
    client._request = AsyncMock(return_value={"tranId": 1})
    try:
        assert await getattr(client, name)(**args) == {"tranId": 1}
    finally:
        await client.close_connection()
    call = client._request.call_args
    assert call.args[:2] == (http_method.lower(), SAPI + path)
    assert expected.items() <= call.kwargs["data"].items()


@pytest.mark.parametrize("name,args,path,key", SINGLE_ITEM_METHODS)
def test_single_item_methods(name, args, path, key):
    wanted = {key: next(iter(args.values()))}
    client = Client("api_key", "api_secret", ping=False)
    with requests_mock.mock() as m:
        m.get(SAPI + path, json=[{key: "OTHER"}, wanted])
        assert getattr(client, name)(**args) == wanted


@pytest.mark.parametrize("name", DEPRECATED_METHODS)
def test_deprecated_methods_warn_at_the_caller(name):
    client = Client("api_key", "api_secret", ping=False)
    client._request = MagicMock(return_value={"listenKey": "key"})
    with pytest.warns(DeprecationWarning) as record:
        getattr(client, name)()
    assert record[0].filename == __file__


def test_cm_algo_order_defaults():
    client = Client("api_key", "api_secret", ping=False)
    client._request = MagicMock(return_value={})
    client.papi_v1_post_cm_algo_order(symbol="BTCUSD_PERP")
    data = client._request.call_args.kwargs["data"]
    assert data["algoType"] == "CONDITIONAL"
    assert data["clientAlgoId"].startswith(client.CONTRACT_ORDER_PREFIX)


def test_documented_methods_exist():
    text = (Path(__file__).parent.parent / "Endpoints.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"client\.(\w+)\(", text))
    assert documented
    assert {name for name in documented if not hasattr(Client, name)} == set()


# ------------------------------------------------------------ margin sockets


def _api_error(code):
    return BinanceAPIException(None, 400, '{"code": %d, "msg": "error"}' % code)


def _margin_client(**overrides):
    client = MagicMock(spec=AsyncClient)
    client.tld = "com"
    client.https_proxy = None
    client.testnet = False
    client.demo = False
    client.TIME_UNIT = None
    client.ws_api = MagicMock()
    client._ws_api_request = AsyncMock(return_value={"subscriptionId": 1})
    client.margin_create_listen_token = AsyncMock(
        return_value={"token": "t", "expirationTime": (time.time() + 86400) * 1000}
    )
    client.margin_v2_post_margin_listen_key = AsyncMock(
        return_value={"listenKey": "v2key"}
    )
    client.margin_v2_put_margin_listen_key = AsyncMock(return_value={})
    for name, value in overrides.items():
        setattr(client, name, value)
    return client


def _full_url(socket):
    return f"{socket._url}{socket._prefix}{socket._path}"


V2_URL = "wss://fstream.binance.com/private/ws/v2key"


@pytest.mark.asyncio
@pytest.mark.parametrize("symbol", [None, "BTCUSDT"])
async def test_margin_socket_falls_back_to_v2(symbol):
    client = _margin_client(
        margin_create_listen_token=AsyncMock(side_effect=_api_error(-3086))
    )
    bsm = BinanceSocketManager(client)
    socket = bsm.isolated_margin_socket(symbol) if symbol else bsm.margin_socket()
    await socket._before_connect()
    assert _full_url(socket) == V2_URL
    assert not socket._uses_ws_api_subscription

    # a reconnect keeps the listen key and does not try the token flow again
    await socket._before_connect()
    assert client.margin_create_listen_token.await_count == 1
    assert client.margin_v2_post_margin_listen_key.await_count == 1

    await socket._keepalive_socket()
    client.margin_v2_put_margin_listen_key.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_margin_socket_other_errors_are_raised():
    client = _margin_client(
        margin_create_listen_token=AsyncMock(side_effect=_api_error(-2015))
    )
    with pytest.raises(BinanceAPIException):
        await BinanceSocketManager(client).margin_socket()._before_connect()
    client.margin_v2_post_margin_listen_key.assert_not_awaited()


@pytest.mark.asyncio
async def test_margin_socket_use_v2():
    client = _margin_client()
    socket = BinanceSocketManager(client).margin_socket(use_v2=True)
    await socket._before_connect()
    assert _full_url(socket) == V2_URL
    client.margin_create_listen_token.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("new_id", [1, 2])
async def test_margin_listen_token_is_renewed(new_id):
    client = _margin_client()
    socket = KeepAliveWebsocket(client=client, url="", keepalive_type="margin")
    await socket._before_connect()

    await socket._keepalive_socket()  # 24 hours left: nothing to do
    assert client.margin_create_listen_token.await_count == 1

    socket._listen_token_expiration = (time.time() + 60) * 1000
    client._ws_api_request.return_value = {"subscriptionId": new_id}
    await socket._keepalive_socket()
    assert client.margin_create_listen_token.await_count == 2
    assert socket._subscription_id == new_id
    assert socket._listen_token_expiration > (time.time() + 3600) * 1000
    unsubscribed = [
        c.kwargs["params"]["subscriptionId"]
        for c in client._ws_api_request.await_args_list
        if c.args[0] == "userDataStream.unsubscribe"
    ]
    assert unsubscribed == ([] if new_id == 1 else [1])


BATCH_METHODS = [
    ("futures_v1_post_batch_order", "POST", "https://fapi.binance.com/fapi/v1/batchOrders"),
    ("futures_v1_put_batch_order", "PUT", "https://fapi.binance.com/fapi/v1/batchOrders"),
    ("futures_v1_put_batch_orders", "PUT", "https://fapi.binance.com/fapi/v1/batchOrders"),
    ("futures_coin_v1_put_batch_orders", "PUT", "https://dapi.binance.com/dapi/v1/batchOrders"),
    ("futures_v1_delete_batch_order", "DELETE", "https://fapi.binance.com/fapi/v1/batchOrders"),
]


def _check_batch_payload(payload, param, expected):
    """The signature has to match the encoded payload, and the list has to be JSON"""
    signed, _, signature = payload.rpartition("&signature=")
    digest = hmac.new(b"api_secret", signed.encode(), hashlib.sha256).hexdigest()
    assert signature == digest
    sent = dict(parse_qsl(signed, strict_parsing=True))
    assert json.loads(sent[param]) == expected


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("name,http_method,url", BATCH_METHODS)
@pytest.mark.asyncio
async def test_batch_order_signature(name, http_method, url, as_json):
    """Binance answered -1022, the list was encoded after it was signed"""
    if http_method == "DELETE":
        param, sent_param, value, expected = "orderIdList", "orderidlist", [1, 2], [1, 2]
    else:
        param = sent_param = "batchOrders"
        value = [{"orderId": 12, "price": "1", "quantity": 1e-05, "reduceOnly": False}]
        expected = [
            {"orderId": "12", "price": "1", "quantity": "0.00001", "reduceOnly": "false"}
        ]
    params = {"symbol": "BTCUSDT", param: json.dumps(value) if as_json else value}

    client = Client("api_key", "api_secret", ping=False)
    with requests_mock.mock() as m:
        m.register_uri(http_method, url, json=[])
        getattr(client, name)(**params)
        request = m.last_request
        _check_batch_payload(request.text or urlsplit(request.url).query, sent_param, expected)

    async_client = AsyncClient("api_key", "api_secret")
    try:
        with aioresponses() as m:
            m.add(re.compile(re.escape(url)), method=http_method, payload=[])
            await getattr(async_client, name)(**params)
            ((_, sent_url), (call,)), = m.requests.items()
        _check_batch_payload(
            call.kwargs["data"] or sent_url.raw_query_string, sent_param, expected
        )
    finally:
        await async_client.close_connection()
