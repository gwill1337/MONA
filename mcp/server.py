from auth import ApiKeyVerifier, can_access
from fastmcp import FastMCP
from fastmcp.server.middleware import AuthMiddleware

mcp = FastMCP(
    "MONA Cluster MCP server",
    auth=ApiKeyVerifier(),
    middleware=[AuthMiddleware(auth=can_access)],
)
