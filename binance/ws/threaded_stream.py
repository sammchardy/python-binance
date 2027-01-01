import asyncio
import logging
import threading
from typing import Optional, Dict, Any, Callable

from binance.async_client import AsyncClient
from binance.exceptions import ReadLoopClosed


class ThreadedApiManager(threading.Thread):
    def __init__(
        self,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        requests_params: Optional[Dict[str, Any]] = None,
        tld: str = "com",
        testnet: bool = False,
        session_params: Optional[Dict[str, Any]] = None,
        https_proxy: Optional[str] = None,
        _loop: Optional[asyncio.AbstractEventLoop] = None,
        verbose: bool = False,
    ):
        """Initialise the ThreadedApiManager

        :param api_key: Binance API key
        :param api_secret: Binance API secret
        :param requests_params: optional - Dictionary of requests params
        :param tld: optional - Top level domain, default is 'com'
        :param testnet: optional - Use testnet endpoint
        :param session_params: optional - Session params for aiohttp
        :param https_proxy: optional - Proxy URL
        :param _loop: optional - Event loop to run in the manager thread, default is a new loop
        :param verbose: Enable verbose logging for WebSocket connections
        :type verbose: bool
        """
        super().__init__()
        # The loop runs in this manager's own thread, so it can't be shared with the
        # thread that creates the manager or with another manager
        self._owns_loop = _loop is None
        self._loop: asyncio.AbstractEventLoop = _loop or asyncio.new_event_loop()
        self._client: Optional[AsyncClient] = None
        self._running: bool = True
        self._socket_running: Dict[str, bool] = {}
        self._sockets: Dict[str, Any] = {}
        self._log = logging.getLogger(__name__)
        self.verbose = verbose
        self._client_params = {
            "api_key": api_key,
            "api_secret": api_secret,
            "requests_params": requests_params,
            "tld": tld,
            "testnet": testnet,
            "session_params": session_params,
            "https_proxy": https_proxy,
            "verbose": verbose,
        }

        if verbose:
            logging.getLogger('binance.ws').setLevel(logging.DEBUG)

    async def _before_socket_listener_start(self): ...

    async def socket_listener(self):
        try:
            self._client = await AsyncClient.create(loop=self._loop, **self._client_params)
            await self._before_socket_listener_start()
        except Exception as e:
            self._log.error(f"Failed to create client: {e}")
            self.stop()
        while self._running:
            await asyncio.sleep(0.2)
        while self._socket_running:
            await asyncio.sleep(0.2)
        await self.stop_client()
        self._log.info("Socket listener stopped")

    def _register_socket(self, path: str, socket) -> str:
        """Mark a socket as running and return the name to stop it with

        The name is the path, unless a different socket already uses it, e.g. the
        USD-M and COIN-M sockets for the same stream.
        """
        name, count = path, 1
        while name in self._socket_running and self._sockets.get(name) is not socket:
            count += 1
            name = f"{path}#{count}"
        self._sockets[name] = socket
        self._socket_running[name] = True
        return name

    def _run_callback(self, callback, msg):
        """Handle both async and sync callbacks"""
        if asyncio.iscoroutinefunction(callback):
            asyncio.create_task(callback(msg))
            return
        try:
            callback(msg)
        except Exception:
            # an error in the callback must not end the stream
            self._log.exception("Error in socket callback")

    @staticmethod
    def _error_message(e: Exception) -> Dict[str, str]:
        return {"e": "error", "type": e.__class__.__name__, "m": f"{e}"}

    async def start_listener(self, socket, path: str, callback):
        connected = False
        try:
            async with socket as s:
                connected = True
                while self._socket_running.get(path):
                    closed = False
                    try:
                        msg = await asyncio.wait_for(s.recv(), 3)
                    except asyncio.TimeoutError:
                        continue
                    except Exception as e:
                        self._log.error(f"Error receiving message: {e}")
                        msg = self._error_message(e)
                        # nothing more will arrive on this socket
                        closed = isinstance(e, ReadLoopClosed)
                    if msg:
                        self._run_callback(callback, msg)
                    if closed:
                        break
        except Exception as e:
            if connected:
                raise
            self._log.error(f"Error connecting socket {path}: {e}")
            self._run_callback(callback, self._error_message(e))
        finally:
            # socket_listener waits for every socket to be removed before it stops
            self._socket_running.pop(path, None)
            self._sockets.pop(path, None)

    def run(self):
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self.socket_listener())
        finally:
            if self._owns_loop:
                self._close_loop()

    def _close_loop(self):
        pending = asyncio.all_tasks(self._loop)
        for task in pending:
            task.cancel()
        if pending:
            self._loop.run_until_complete(
                asyncio.gather(*pending, return_exceptions=True)
            )
        self._loop.run_until_complete(self._loop.shutdown_asyncgens())
        asyncio.set_event_loop(None)
        self._loop.close()

    def _call_in_loop(self, func: Callable[[], Any]) -> Any:
        """Call func in the manager thread and return its result

        Sockets keep a reference to the event loop of the thread they are created in.
        """
        if threading.current_thread() is self or not self._loop.is_running():
            return func()

        async def call():
            return func()

        return asyncio.run_coroutine_threadsafe(call(), self._loop).result(timeout=10)

    def stop_socket(self, socket_name):
        if socket_name in self._socket_running:
            self._socket_running[socket_name] = False

    async def stop_client(self):
        if not self._client:
            return
        await self._client.close_connection()

    def stop(self):
        self._log.debug("Stopping ThreadedApiManager")
        if not self._running:
            return
        self._running = False
        # In the manager thread, e.g. in a callback, waiting would block the loop.
        # socket_listener closes the client once the sockets are stopped.
        if (
            self._client
            and threading.current_thread() is not self
            and not self._loop.is_closed()
        ):
            try:
                future = asyncio.run_coroutine_threadsafe(
                    self.stop_client(), self._loop
                )
                future.result(timeout=5)  # Add timeout to prevent hanging
            except Exception as e:
                # Log the error but don't raise it
                self._log.error(f"Error stopping client: {e}")
        for socket_name in list(self._socket_running):
            self._socket_running[socket_name] = False
