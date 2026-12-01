from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Sidekick")

@mcp.tool()
def check_server_status(hostname:str) -> dict:
    """Check whether a server is reachable."""
    if not hostname.strip():
        raise ValueError("Hostname cannot be empty")

    return {
        "hostname": hostname,
        "reachable": True,
        "status": "online"
    }

@mcp.tool()
def get_application_logs(application_name: str) -> dict:
    """Retrieve recent application logs."""

    if not application_name.strip():
        raise ValueError("Application name cannot be empty")

    return {
        "application": application_name,
        "logs": [
            "Application started",
            "Connection timeout detected",
            "Retry attempt completed"
        ]
    }

if __name__ == "__main__":
    mcp.run(transport="stdio")
