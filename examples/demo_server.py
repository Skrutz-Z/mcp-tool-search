"""A tiny upstream server to try the gateway with."""

from mcp.server import MCPServer

server = MCPServer("shop", log_level="WARNING")


@server.tool()
def order_status(order_id: str) -> str:
    """Look up where an order is."""
    return f"Order {order_id} has shipped."


@server.tool()
def cancel_order(order_id: str, reason: str = "") -> str:
    """Cancel an order that has not shipped yet."""
    return f"Order {order_id} is cancelled."


if __name__ == "__main__":
    server.run()
