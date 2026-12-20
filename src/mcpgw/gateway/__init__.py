"""Gateway (M5): an MCP server that exposes ``search_tools`` and ``call_tool`` to agents."""

from mcpgw.gateway.policy import Policy
from mcpgw.gateway.selector import RetrieverSelector
from mcpgw.gateway.server import Gateway, build_server
from mcpgw.gateway.upstreams import UpstreamPool

__all__ = ["Gateway", "Policy", "RetrieverSelector", "UpstreamPool", "build_server"]
