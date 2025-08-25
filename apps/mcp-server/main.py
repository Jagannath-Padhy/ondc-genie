#!/usr/bin/env python3
"""
ONDC MCP Server
Model Context Protocol server for tool execution and context management.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import asyncio
from mcp import server, types
from mcp.server import Server
from typing import Any, Sequence
import json
import logging
from services.catalog_service import CatalogService
from services.cart_service import CartService
from services.order_service import OrderService

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Global service instances
catalog_service = None
cart_service = None
order_service = None

# Create MCP server instance
mcp_server = Server("ondc-commerce-server")

@mcp_server.list_tools()
async def list_tools() -> list[types.Tool]:
    """List available tools."""
    return [
        types.Tool(
            name="search_products",
            description="Search for products in the ONDC catalog",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "limit": {"type": "integer", "default": 10, "description": "Maximum results to return"},
                    "filters": {"type": "object", "description": "Optional filters"}
                },
                "required": ["query"]
            }
        ),
        types.Tool(
            name="get_product_details",
            description="Get detailed information about a specific product",
            inputSchema={
                "type": "object", 
                "properties": {
                    "product_id": {"type": "string", "description": "Product ID"}
                },
                "required": ["product_id"]
            }
        ),
        types.Tool(
            name="add_to_cart",
            description="Add a product to the shopping cart",
            inputSchema={
                "type": "object",
                "properties": {
                    "product_id": {"type": "string", "description": "Product ID"},
                    "quantity": {"type": "integer", "default": 1, "description": "Quantity to add"},
                    "session_id": {"type": "string", "description": "User session ID"}
                },
                "required": ["product_id", "session_id"]
            }
        ),
        types.Tool(
            name="view_cart",
            description="View items in the shopping cart",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": {"type": "string", "description": "User session ID"}
                },
                "required": ["session_id"]
            }
        ),
        types.Tool(
            name="remove_from_cart",
            description="Remove an item from the shopping cart",
            inputSchema={
                "type": "object",
                "properties": {
                    "product_id": {"type": "string", "description": "Product ID to remove"},
                    "session_id": {"type": "string", "description": "User session ID"}
                },
                "required": ["product_id", "session_id"]
            }
        ),
        types.Tool(
            name="create_order",
            description="Create an order from cart items",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": {"type": "string", "description": "User session ID"},
                    "delivery_address": {"type": "object", "description": "Delivery address details"}
                },
                "required": ["session_id"]
            }
        )
    ]

@mcp_server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> Sequence[types.TextContent]:
    """Execute a tool call."""
    try:
        if name == "search_products":
            results = await catalog_service.search_products(
                query=arguments["query"],
                limit=arguments.get("limit", 10),
                filters=arguments.get("filters")
            )
            return [types.TextContent(
                type="text",
                text=json.dumps({"results": results, "count": len(results)})
            )]
        
        elif name == "get_product_details":
            product = await catalog_service.get_product_by_id(arguments["product_id"])
            return [types.TextContent(
                type="text",
                text=json.dumps(product) if product else json.dumps({"error": "Product not found"})
            )]
        
        elif name == "add_to_cart":
            success = await cart_service.add_to_cart(
                session_id=arguments["session_id"],
                product_id=arguments["product_id"],
                quantity=arguments.get("quantity", 1)
            )
            return [types.TextContent(
                type="text",
                text=json.dumps({"success": success, "message": "Item added to cart" if success else "Failed to add item"})
            )]
        
        elif name == "view_cart":
            cart = await cart_service.get_cart(arguments["session_id"])
            return [types.TextContent(
                type="text",
                text=json.dumps(cart)
            )]
        
        elif name == "remove_from_cart":
            success = await cart_service.remove_from_cart(
                session_id=arguments["session_id"],
                product_id=arguments["product_id"]
            )
            return [types.TextContent(
                type="text",
                text=json.dumps({"success": success, "message": "Item removed" if success else "Failed to remove item"})
            )]
        
        elif name == "create_order":
            order = await order_service.create_order(
                session_id=arguments["session_id"],
                delivery_address=arguments.get("delivery_address")
            )
            return [types.TextContent(
                type="text",
                text=json.dumps(order)
            )]
        
        else:
            return [types.TextContent(
                type="text",
                text=json.dumps({"error": f"Unknown tool: {name}"})
            )]
    
    except Exception as e:
        logger.error(f"Tool execution error: {e}")
        return [types.TextContent(
            type="text",
            text=json.dumps({"error": str(e)})
        )]

async def main():
    """Main function to run the MCP server."""
    global catalog_service, cart_service, order_service
    
    # Initialize services
    catalog_service = CatalogService()
    cart_service = CartService()
    order_service = OrderService()
    
    await catalog_service.initialize()
    await cart_service.initialize()
    await order_service.initialize()
    
    logger.info("MCP Server initialized successfully")
    
    # Run the server
    from mcp.server.stdio import stdio_server
    async with stdio_server() as (read_stream, write_stream):
        await mcp_server.run(
            read_stream,
            write_stream,
            mcp_server.create_initialization_options()
        )

if __name__ == "__main__":
    asyncio.run(main())