#!/usr/bin/env python3
"""
ONDC Commerce Genie - Unified Entry Point
Start all services or individual services based on arguments.
"""

import sys
import argparse
import subprocess
import os

def start_chat_backend():
    """Start the chat backend service."""
    os.chdir("apps/chat-backend")
    subprocess.run([sys.executable, "main.py"])

def start_rag_service():
    """Start the RAG service."""
    os.chdir("apps/rag-service")
    subprocess.run([sys.executable, "main.py"])

def start_mcp_server():
    """Start the MCP server."""
    os.chdir("apps/mcp-server")
    subprocess.run([sys.executable, "main.py"])

def start_all_services():
    """Start all services in parallel."""
    import concurrent.futures
    import threading
    
    def run_service(service_func, service_name):
        try:
            print(f"Starting {service_name}...")
            service_func()
        except Exception as e:
            print(f"Error starting {service_name}: {e}")
    
    with concurrent.futures.ThreadPoolExecutor() as executor:
        executor.submit(run_service, start_chat_backend, "Chat Backend")
        executor.submit(run_service, start_rag_service, "RAG Service")
        # MCP server runs in stdio mode, so we'll skip it in all-services mode
    
def main():
    """Main entry point with service selection."""
    parser = argparse.ArgumentParser(description="ONDC Commerce Genie Services")
    parser.add_argument("--service", 
                       choices=["chat", "rag", "mcp", "all"], 
                       default="chat",
                       help="Service to start (default: chat)")
    
    args = parser.parse_args()
    
    if args.service == "chat":
        start_chat_backend()
    elif args.service == "rag":
        start_rag_service()
    elif args.service == "mcp":
        start_mcp_server()
    elif args.service == "all":
        start_all_services()

if __name__ == "__main__":
    main()