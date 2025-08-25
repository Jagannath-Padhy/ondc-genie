#!/usr/bin/env python3
"""
ONDC Chat Backend Service
Handles conversational commerce interactions with MCP server integration.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from mcp_server.server import MCPServer
import uvicorn

def main():
    """Start the chat backend service."""
    server = MCPServer()
    
    # Run the server
    uvicorn.run(
        server.app,
        host="0.0.0.0",
        port=8000,
        log_level="info"
    )

if __name__ == "__main__":
    main()