from typing import Dict, Optional
import asyncio

from websockets.protocol import State  # type: ignore

from .constants import WSListenerState
from .reconnecting_websocket import ReconnectingWebsocket
from binance.exceptions import BinanceAPIException, BinanceWebsocketUnableToConnect


class WebsocketAPI(ReconnectingWebsocket):
    def __init__(
        self,
        url: str,
        tld: str = "com",
        testnet: bool = False,
        https_proxy: Optional[str] = None,
    ):
        self._tld = tld
        self._testnet = testnet
        self._responses: Dict[str, asyncio.Future] = {}
        self._connection_lock: Optional[asyncio.Lock] = None
        # Subscription queues for routing user data stream events
        self._subscription_queues: Dict[str, asyncio.Queue] = {}
        super().__init__(
            url=url, prefix="", path="", is_binary=False, https_proxy=https_proxy
        )

    def register_subscription_queue(
        self, subscription_id: str, queue: asyncio.Queue
    ) -> None:
        """Register a queue to receive events for a specific subscription."""
        self._subscription_queues[subscription_id] = queue

    def unregister_subscription_queue(self, subscription_id: str) -> None:
        """Unregister a subscription queue."""
        self._subscription_queues.pop(subscription_id, None)

    @property
    def connection_lock(self) -> asyncio.Lock:
        if self._connection_lock is None:
            loop = asyncio.get_event_loop()
            self._connection_lock = asyncio.Lock()
        return self._connection_lock

    async def _propagate_error(self, error_msg: dict):
        """Propagate error to main queue and all subscription queues."""
        await super()._propagate_error(error_msg)
        for queue in self._subscription_queues.values():
            try:
                queue.put_nowait(error_msg)
            except asyncio.QueueFull:
                self._log.error("Subscription queue full, dropping error message")

    def _handle_message(self, msg):
        """Override message handling to support request-response"""
        parsed_msg = super()._handle_message(msg)
        self._log.debug(f"Received message: {parsed_msg}")
        if parsed_msg is None:
            return None

        # Check if this is a subscription event (user data stream, etc.)
        # These have 'subscriptionId' and 'event' fields instead of 'id'
        if "subscriptionId" in parsed_msg and "event" in parsed_msg:
            subscription_id = parsed_msg["subscriptionId"]
            event = parsed_msg["event"]
            # Route to the registered subscription queue if one exists
            if subscription_id in self._subscription_queues:
                queue = self._subscription_queues[subscription_id]
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    self._log.error(
                        f"Subscription queue full for {subscription_id}, dropping event"
                    )
                except Exception as e:
                    self._log.error(
                        f"Error putting event in subscription queue for {subscription_id}: {e}"
                    )
                return None  # Don't put in main queue
            else:
                # No registered queue, return event for main queue (backward compat)
                return event

        req_id, exception = None, None
        if "id" in parsed_msg:
            req_id = parsed_msg["id"]
        if "status" in parsed_msg:
            if parsed_msg["status"] != 200:
                exception = BinanceAPIException(
                    parsed_msg,
                    parsed_msg["status"],
                    self.json_dumps(parsed_msg["error"]),
                )
        if req_id is not None and req_id in self._responses:
            future = self._responses[req_id]
            if future.done():
                self._log.debug(f"Ignoring response for finished request {req_id}")
            elif exception is not None:
                future.set_exception(exception)
            else:
                future.set_result(parsed_msg)
            return None  # Don't queue request-response messages
        elif exception is not None:
            raise exception
        else:
            self._log.warning(f"WS api receieved unknown message: {parsed_msg}")
            return None

    def _is_connected(self) -> bool:
        return (
            self.ws is not None
            and self.ws.state not in (State.CLOSING, State.CLOSED)
            and self.ws_state == WSListenerState.STREAMING
        )

    async def _wait_for_read_loop(self) -> None:
        """Wait while the read loop restores the connection

        A second connection opened in the meantime would have no reader, so the
        responses to its requests would be lost.
        """
        deadline = asyncio.get_event_loop().time() + self.TIMEOUT
        while self._handle_read_loop and not self._is_connected():
            if asyncio.get_event_loop().time() > deadline:
                raise BinanceWebsocketUnableToConnect(
                    f"WebSocket did not reconnect within {self.TIMEOUT} seconds"
                )
            await asyncio.sleep(0.05)

    async def _ensure_ws_connection(self) -> None:
        """Ensure WebSocket connection is established and has a reader

        The read loop reconnects by itself, so only connect here when it is not
        running: before the first request, or after it gave up.
        """
        while not (self._handle_read_loop and self._is_connected()):
            await self._wait_for_read_loop()
            async with self.connection_lock:
                if self._handle_read_loop:
                    continue
                try:
                    if self.ws:
                        # nothing reads from this connection anymore
                        await self.ws.close()
                    await self.connect()
                    self._log.debug("WebSocket connection established")
                except Exception as e:
                    self._log.error(f"Error ensuring WebSocket connection: {e}")
                    raise BinanceWebsocketUnableToConnect(
                        f"Connection failed: {str(e)}"
                    )

    async def request(self, id: str, payload: dict) -> dict:
        """Send request and wait for response"""
        await self._ensure_ws_connection()

        # Create future for response
        future = asyncio.Future()
        self._responses[id] = future

        try:
            # Send request
            if self.ws is None:
                raise BinanceWebsocketUnableToConnect(
                    "Trying to send request while WebSocket is not connected"
                )
            await self.ws.send(self.json_dumps(payload))

            # Wait for response
            response = await asyncio.wait_for(future, timeout=self.TIMEOUT)

            # Check for errors
            if "error" in response:
                raise BinanceWebsocketUnableToConnect(response["error"])

            return response.get("result", response)

        except asyncio.TimeoutError:
            raise BinanceWebsocketUnableToConnect("Request timed out")
        except Exception as e:
            raise e
        finally:
            self._responses.pop(id, None)

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Clean up responses before closing"""
        response_ids = list(self._responses.keys())  # Create a copy of keys
        for req_id in response_ids:
            future = self._responses.pop(req_id)  # Remove and get the future
            if not future.done():
                future.set_exception(
                    BinanceWebsocketUnableToConnect("WebSocket closing")
                )
        await super().__aexit__(exc_type, exc_val, exc_tb)
