#!/usr/bin/env python3
"""
ONDC Commerce Genie - Service Launcher
Launch individual microservices with clean separation.
"""

import sys
import argparse
import subprocess
import os

def start_chat_api():
    """Start the chat API service."""
    current_dir = os.getcwd()
    try:
        chat_dir = os.path.join(current_dir, "services", "chat-api")
        os.chdir(chat_dir)
        subprocess.run([sys.executable, "main.py"])
    finally:
        os.chdir(current_dir)

def start_catalog_service():
    """Start the catalog service."""
    current_dir = os.getcwd()
    try:
        catalog_dir = os.path.join(current_dir, "services", "catalog-service")
        os.chdir(catalog_dir)
        subprocess.run([sys.executable, "main.py"])
    finally:
        os.chdir(current_dir)

def start_order_service():
    """Start the order service."""
    current_dir = os.getcwd()
    try:
        order_dir = os.path.join(current_dir, "services", "order-service")
        os.chdir(order_dir)
        subprocess.run([sys.executable, "main.py"])
    finally:
        os.chdir(current_dir)

def start_all_services():
    """Start all services in parallel."""
    import concurrent.futures
    import time
    
    def run_service(service_func, service_name):
        try:
            print(f"Starting {service_name}...")
            service_func()
        except Exception as e:
            print(f"Error starting {service_name}: {e}")
    
    # Start chat and catalog services (order service still disabled)
    print("🚀 Starting ONDC Commerce Services...")
    print("✅ Chat API with conversational interface & search proxy")
    print("✅ Catalog Service with ONDC MongoDB integration") 
    print("⏸️ Order Service temporarily disabled")
    
    with concurrent.futures.ThreadPoolExecutor() as executor:
        executor.submit(run_service, start_chat_api, "Chat API (Port 8000)")
        executor.submit(run_service, start_catalog_service, "Catalog Service (Port 8001)")
        # TODO: Enable order service after testing
        # executor.submit(run_service, start_order_service, "Order Service (Port 8002)")
        
        time.sleep(2)  # Give services time to start
    
def main():
    """Main entry point with service selection."""
    parser = argparse.ArgumentParser(description="ONDC Commerce Genie Services")
    parser.add_argument("--service", 
                       choices=["chat", "catalog", "order", "all"], 
                       default="all",
                       help="Service to start (default: all)")
    
    args = parser.parse_args()
    
    if args.service == "chat":
        start_chat_api()
    elif args.service == "catalog":
        start_catalog_service()
    elif args.service == "order":
        start_order_service()
    elif args.service == "all":
        start_all_services()

if __name__ == "__main__":
    main()