
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClient:
    def __init__(self):
        self.server_params = StdioServerParameters(
            command="uv",
            args=[
                "run",
                "python",
                "-m",
                "sidekick.mcp_server"
            ],
        )
        self.session = None
        self.exit_stack = AsyncExitStack()

    async def connect(self):
        try:
            read, write = await self.exit_stack.enter_async_context(
                stdio_client(self.server_params)
            )

            self.session = await self.exit_stack.enter_async_context(
                ClientSession(read, write)
            )

            await self.session.initialize()
            return await self.list_tools()

        except Exception:
            await self.disconnect()
            raise

    async def list_tools(self):
        if self.session is None:
            raise RuntimeError("MCP client is not connected")

        result = await self.session.list_tools()
        return result.tools

    async def call_tool(self, tool_name: str, arguments: dict):
        if self.session is None:
            raise RuntimeError("MCP client is not connected")

        return await self.session.call_tool(tool_name, arguments)

    async def disconnect(self):
        self.session = None
        await self.exit_stack.aclose()
        self.exit_stack = AsyncExitStack()

    
    async def discover_tools(self):
        if self.session is None:
            raise RuntimeError("MCP client is not connected")

        try:
            response = await self.session.list_tools()
            discover_tools = []
            for tool in response.tools:
                discover_tools.append({

                    "name" : tool.name,
                    "description" : tool.description,
                    "input_schema" : tool.inputSchema,

                })

            return discover_tools

        except Exception as exc:
            raise RuntimeError(f"MCP Tool Failed: {exc}")from exc
        