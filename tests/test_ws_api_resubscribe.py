"""User data subscriptions belong to a WebSocket API connection, these tests use
a local server to check that they are restored after a reconnect."""

import asyncio
import json
import time
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
import websockets

from binance.async_client import AsyncClient
from binance.ws.streams import BinanceSocketManager

SUBSCRIBE = "userDataStream.subscribe.signature"
SUBSCRIBE_TOKEN = "userDataStream.subscribe.listenToken"


class FakeWsApi:
    """Numbers the subscriptions of each connection from 0, like Binance does."""

    def __init__(self):
        self.connections = []
        self.requests = []
        self.reject_next = 0

    async def handle(self, ws, *_):
        self.connections.append(ws)
        connection = len(self.connections)
        next_id = 0
        async for raw in ws:
            request = json.loads(raw)
            self.requests.append((connection, request["method"], request["params"]))
            response = {"id": request["id"], "status": 200, "result": {}}
            if self.reject_next:
                self.reject_next -= 1
                response = {
                    "id": request["id"],
                    "status": 400,
                    "error": {"code": -1000, "msg": "try again"},
                }
            elif "subscribe." in request["method"]:
                response["result"] = {"subscriptionId": next_id}
                next_id += 1
            await ws.send(json.dumps(response))

    async def send_event(self, subscription_id, name):
        await self.connections[-1].send(
            json.dumps({"subscriptionId": subscription_id, "event": {"e": name}})
        )

    def methods(self, connection):
        return [method for conn, method, _ in self.requests if conn == connection]

    async def wait_for(self, connection, method, count=1):
        while self.methods(connection).count(method) < count:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)  # let the client handle the response


@pytest_asyncio.fixture
async def server():
    fake = FakeWsApi()
    async with websockets.serve(fake.handle, "127.0.0.1", 0) as listener:
        fake.port = listener.sockets[0].getsockname()[1]
        yield fake


@pytest_asyncio.fixture
async def client(server, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    client = AsyncClient("key", "secret")
    client.ws_api._url = f"ws://127.0.0.1:{server.port}"
    client.ws_api._get_reconnect_wait = lambda attempts: 0
    client.ws_api.TIMEOUT = 1  # closing waits for the read loop, up to this long
    client.margin_create_listen_token = AsyncMock(
        side_effect=lambda **kwargs: {
            "token": kwargs.get("symbol", "cross"),
            "expirationTime": int(time.time() * 1000) + 24 * 60 * 60 * 1000,
        }
    )
    yield client
    await client.close_connection()


async def next_event(socket):
    """Skip the error messages that report the disconnect."""
    while True:
        msg = await asyncio.wait_for(socket.recv(), 5)
        if msg["e"] != "error":
            return msg["e"]


@pytest.mark.asyncio
async def test_subscriptions_are_restored_after_reconnect(server, client):
    bm = BinanceSocketManager(client)
    async with bm.user_socket() as user, bm.margin_socket() as margin:
        await server.send_event(0, "user-1")
        await server.send_event(1, "margin-1")
        assert await next_event(user) == "user-1"
        assert await next_event(margin) == "margin-1"

        await server.connections[0].close()
        await asyncio.wait_for(server.wait_for(2, SUBSCRIBE), 5)
        await asyncio.wait_for(server.wait_for(2, SUBSCRIBE_TOKEN), 5)

        # The new IDs depend on the order in which the requests arrive
        user_id = server.methods(2).index(SUBSCRIBE)
        await server.send_event(user_id, "user-2")
        await server.send_event(1 - user_id, "margin-2")
        assert await next_event(user) == "user-2"
        assert await next_event(margin) == "margin-2"


@pytest.mark.asyncio
async def test_failed_restore_is_retried(server, client):
    bm = BinanceSocketManager(client)
    async with bm.user_socket() as user:
        user._get_reconnect_wait = lambda attempts: 0
        server.reject_next = 1
        await server.connections[0].close()
        await asyncio.wait_for(server.wait_for(2, SUBSCRIBE, count=2), 5)
        await server.send_event(0, "user-2")
        assert await next_event(user) == "user-2"


@pytest.mark.asyncio
async def test_closed_socket_is_not_restored(server, client):
    bm = BinanceSocketManager(client)
    async with bm.user_socket():
        async with bm.margin_socket():
            pass
        await server.connections[0].close()
        await asyncio.wait_for(server.wait_for(2, SUBSCRIBE), 5)
        assert server.methods(2) == [SUBSCRIBE]
