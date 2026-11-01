
import asyncio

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
    async def run(self):
        async with stdio_client(self.server_params) as (read, write):
            async with ClientSession(read, write) as session:

                await session.initialize()

                # Discover tools
                tools_result = await session.list_tools()

                print("Available MCP tools:")

                for tool in tools_result.tools:
                    print({
                        "name": tool.name,
                        "description": tool.description,
                        "input_schema": tool.inputSchema,
                    })

                # Call a discovered tool
                result = await session.call_tool(
                    "check_server_status",
                    arguments={
                        "hostname": "server01.company.local"
                    }
                )

                print("\nTool result:")

                for content in result.content:
                    if hasattr(content, "text"):
                        print(content.text)


async def main():
    client = MCPClient()
    await client.run()


if __name__ == "__main__":
    asyncio.run(main())

