"""
Care Compass - Model Context Protocol (MCP) Base Client Interface
Standardized interface connecting agents to tools/services (maps-mcp, postgres-mcp, audit-mcp).
"""

from typing import Any, Dict, Optional
from app.s3.utils.logger import get_logger

logger = get_logger("mcp.client", component="mcp_layer")


class McpToolCall:
    def __init__(self, server_name: str, tool_name: str, parameters: Dict[str, Any]):
        self.server_name = server_name
        self.tool_name = tool_name
        self.parameters = parameters

    def to_dict(self) -> Dict[str, Any]:
        return {
            "server": self.server_name,
            "tool": self.tool_name,
            "parameters": self.parameters,
        }


class BaseMcpClient:
    """
    Base MCP protocol client connecting to an MCP server.
    """

    def __init__(self, server_name: str):
        self.server_name = server_name

    def call_tool(self, tool_name: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError("MCP tools must implement call_tool")
