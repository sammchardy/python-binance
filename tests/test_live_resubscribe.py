"""User data subscription after a lost WebSocket API connection, on demo trading"""

import asyncio

import pytest

from binance.ws.streams import BinanceSocketManager


async def _order_events(client, stream):
    """Place and cancel an order, and return the events that arrive for it"""
    price = float((await client.get_symbol_ticker(symbol="LTCUSDT"))["price"])
    order = await client.create_order(
        symbol="LTCUSDT",
        side="BUY",
        type="LIMIT",
        timeInForce="GTC",
        quantity="1",
        price=str(round(price * 0.8, 1)),
    )
    await client.cancel_order(symbol="LTCUSDT", orderId=order["orderId"])
    events = []
    try:
        while len(events) < 2:
            msg = await asyncio.wait_for(stream.recv(), timeout=10)
            if msg.get("i") == order["orderId"]:
                events.append(msg["x"])
    except asyncio.TimeoutError:
        pass
    return events


@pytest.mark.asyncio
async def test_user_socket_after_connection_loss(demoClientAsync):
    c = demoClientAsync
    async with BinanceSocketManager(c).user_socket() as stream:
        assert await _order_events(c, stream) == ["NEW", "CANCELED"]
        for _ in range(2):
            # drop the connection without a closing handshake
            lost = c.ws_api.ws
            lost.transport.abort()
            for _ in range(60):
                await asyncio.sleep(0.5)
                if c.ws_api.ws is not lost and c.ws_api.ws is not None:
                    break
            await asyncio.sleep(3)
            assert await _order_events(c, stream) == ["NEW", "CANCELED"]
