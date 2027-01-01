"""Changed endpoints that demo trading has, and market data without an account"""

import json

import pytest

SYMBOL = "LTCUSDT"


def _orders(client):
    price = float(client.futures_symbol_ticker(symbol=SYMBOL)["price"])
    return [
        {
            "symbol": SYMBOL,
            "side": "BUY",
            "type": "LIMIT",
            "timeInForce": "GTC",
            "quantity": "1",
            "price": str(round(price * 0.8, 1)),
        }
        for _ in range(2)
    ]


def test_futures_v1_batch_orders(demoClient):
    c = demoClient
    orders = _orders(c)
    compact = {"separators": (",", ":")}
    placed = c.futures_v1_post_batch_order(batchOrders=json.dumps(orders, **compact))
    ids = [order["orderId"] for order in placed]
    try:
        changes = [
            {
                "orderId": order_id,
                "symbol": SYMBOL,
                "side": "BUY",
                "quantity": "2",
                "price": orders[0]["price"],
            }
            for order_id in ids
        ]
        edited = c.futures_v1_put_batch_order(
            batchOrders=json.dumps(changes, **compact)
        )
        assert [float(order["origQty"]) for order in edited] == [2, 2]
    finally:
        canceled = c.futures_v1_delete_batch_order(
            symbol=SYMBOL, orderIdList=json.dumps(ids, **compact)
        )
    assert [order["status"] for order in canceled] == ["CANCELED"] * 2


@pytest.mark.asyncio
async def test_futures_v1_batch_orders_async(demoClientAsync, demoClient):
    c = demoClientAsync
    placed = await c.futures_v1_post_batch_order(
        batchOrders=_orders(demoClient)
    )
    canceled = await c.futures_v1_delete_batch_order(
        symbol=SYMBOL,
        orderIdList=[order["orderId"] for order in placed],
    )
    assert [order["status"] for order in canceled] == ["CANCELED"] * 2


def test_papi_ping(liveClient):
    assert liveClient.papi_v1_post_ping() == {}


@pytest.mark.asyncio
async def test_papi_ping_async(liveClientAsync):
    assert await liveClientAsync.papi_v1_post_ping() == {}
