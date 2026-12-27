"""The agent's connection to the MCP server.

The MCP SDK is async and the agent is not, so one background thread runs the
event loop and keeps a single stdio session open for the whole process.
"""
import asyncio
import atexit
import copy
import os
import sys
import threading

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent import config

HOST_FILLED = "requested_by"     # filled in from the chat session, never shown to the model
START_TIMEOUT, CALL_TIMEOUT = 60, 60


class OpsClient:
    def __init__(self):
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._tools = []
        self._thread = threading.Thread(target=self._loop.run_until_complete, args=(self._serve(),), daemon=True)
        self._thread.start()
        if not self._ready.wait(START_TIMEOUT) or self._error:
            raise RuntimeError(f"The MCP server did not start: {self._error or 'timed out'}")
        self.takes_user = {t.name for t in self._tools if HOST_FILLED in t.inputSchema.get("properties", {})}
        # The server says which tools can change a service, so the agent keeps no list of its own.
        self.destructive = {t.name for t in self._tools if t.annotations and t.annotations.destructiveHint}
        atexit.register(self.close)

    async def _serve(self):
        # The server gets only what it needs: the VELDRA_ paths and time, never the Gemini key.
        env = {k: v for k, v in os.environ.items() if k.startswith("VELDRA_")}
        params = StdioServerParameters(command=sys.executable, args=["-m", config.SERVER_MODULE], env=env,
                                       cwd=str(config.ROOT_DIR))
        self._stop = asyncio.Event()
        try:
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                self._tools = (await session.list_tools()).tools
                self._session = session
                self._ready.set()
                await self._stop.wait()
        except BaseException as error:  # noqa: BLE001 - reported to the caller by __init__
            self._error = error
            self._ready.set()

    def tool_schemas(self) -> list[dict]:
        """The tools in function-calling format, without the arguments the host fills in."""
        out = []
        for tool in self._tools:
            schema = copy.deepcopy(tool.inputSchema)
            schema.get("properties", {}).pop(HOST_FILLED, None)
            schema["required"] = [r for r in schema.get("required", []) if r != HOST_FILLED]
            out.append({"type": "function", "function": {
                "name": tool.name, "description": tool.description or "", "parameters": schema}})
        return out

    def call(self, name: str, arguments: dict, user: str) -> tuple[str, bool]:
        """Run one tool for `user`. Returns (text, is_error); errors are text the model can act on."""
        if name not in {t.name for t in self._tools}:
            return f"There is no tool called {name}.", True
        arguments = {k: v for k, v in arguments.items() if k != HOST_FILLED}
        if name in self.takes_user:
            arguments[HOST_FILLED] = user
        try:
            result = asyncio.run_coroutine_threadsafe(
                self._session.call_tool(name, arguments), self._loop).result(CALL_TIMEOUT)
        except Exception as error:  # noqa: BLE001 - a broken call must not end the conversation
            return (f"The call to {name} failed ({type(error).__name__}). It may or may not have been carried out: "
                    "check with a read tool before you try again."), True
        return "\n".join(c.text for c in result.content if c.type == "text"), bool(result.isError)

    def close(self):
        if self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._stop.set)
            self._thread.join(5)
