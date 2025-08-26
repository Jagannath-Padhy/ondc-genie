#!/usr/bin/env python3
"""
Standalone ONDC Catalog Ingestion Script with Progress Tracking
Ingests products from MongoDB to Qdrant with visual progress using tqdm
"""

import asyncio
import sys
import os
import time
import json
import argparse
from datetime import datetime
from typing import List, Dict, Any, Optional

# Add project root to path
project_root = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, project_root)

# Import required modules
from tqdm import tqdm
from tqdm.asyncio import tqdm as atqdm
import logging
from dotenv import load_dotenv

# Import project modules
from packages.shared.database import get_mongodb_service
from packages.ai_core.search.qdrant_search import QdrantVectorSearch
from packages.ondc_core.models.ondc_models import mongodb_doc_to_item, mongodb_doc_to_provider, item_to_search_format
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('ingestion.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


class CatalogIngester:
    """Handles catalog ingestion with progress tracking"""
    
    def __init__(self, collection_name: str = "ondc_products_v2", batch_size: int = 20):
        self.collection_name = collection_name
        self.batch_size = batch_size
        self.checkpoint_file = f"ingestion_checkpoint_{collection_name}.json"
        self.error_log_file = f"ingestion_errors_{collection_name}.log"
        
        # Stats tracking
        self.stats = {
            "total_items": 0,
            "processed": 0,
            "successful": 0,
            "failed": 0,
            "start_time": None,
            "errors": []
        }
        
    def save_checkpoint(self):
        """Save current progress to checkpoint file"""
        checkpoint = {
            "processed": self.stats["processed"],
            "successful": self.stats["successful"],
            "failed": self.stats["failed"],
            "timestamp": datetime.utcnow().isoformat()
        }
        with open(self.checkpoint_file, 'w') as f:
            json.dump(checkpoint, f, indent=2)
    
    def load_checkpoint(self) -> Optional[Dict]:
        """Load checkpoint if exists"""
        if os.path.exists(self.checkpoint_file):
            try:
                with open(self.checkpoint_file, 'r') as f:
                    return json.load(f)
            except:
                return None
        return None
    
    def log_error(self, item_id: str, error: str):
        """Log error to file"""
        with open(self.error_log_file, 'a') as f:
            f.write(f"{datetime.utcnow().isoformat()} - Item {item_id}: {error}\n")
        self.stats["errors"].append({"item_id": item_id, "error": str(error)})
    
    async def create_collection(self, vector_search: QdrantVectorSearch):
        """Create new Qdrant collection"""
        logger.info(f"🔄 Creating collection: {self.collection_name}")
        
        client = vector_search.client
        
        # Check if collection exists
        collections = client.get_collections().collections
        exists = any(c.name == self.collection_name for c in collections)
        
        if exists:
            response = input(f"Collection '{self.collection_name}' already exists. Delete and recreate? (y/n): ")
            if response.lower() == 'y':
                client.delete_collection(self.collection_name)
                logger.info(f"🗑️ Deleted existing collection: {self.collection_name}")
            else:
                logger.info(f"📌 Using existing collection: {self.collection_name}")
                return
        
        # Create new collection
        client.create_collection(
            collection_name=self.collection_name,
            vectors_config=VectorParams(
                size=768,  # Gemini embedding dimensions
                distance=Distance.COSINE
            )
        )
        logger.info(f"✅ Created collection: {self.collection_name}")
    
    async def ingest(self):
        """Main ingestion process with progress tracking"""
        self.stats["start_time"] = time.time()
        
        try:
            # Initialize services
            logger.info("🚀 Initializing services...")
            mongodb_service = await get_mongodb_service()
            vector_search = QdrantVectorSearch()
            
            # Override collection name
            original_collection = vector_search.collection_name
            vector_search.collection_name = self.collection_name
            
            # Create collection
            await self.create_collection(vector_search)
            
            # Get total count
            logger.info("📊 Getting total item count from MongoDB...")
            self.stats["total_items"] = await mongodb_service.get_total_items_count()
            logger.info(f"📦 Total items to process: {self.stats['total_items']:,}")
            
            # Check for checkpoint
            checkpoint = self.load_checkpoint()
            skip = 0
            if checkpoint and checkpoint.get("processed", 0) > 0:
                response = input(f"Found checkpoint with {checkpoint['processed']} items processed. Resume? (y/n): ")
                if response.lower() == 'y':
                    skip = checkpoint["processed"]
                    self.stats.update({
                        "processed": checkpoint["processed"],
                        "successful": checkpoint["successful"],
                        "failed": checkpoint["failed"]
                    })
                    logger.info(f"📌 Resuming from item {skip}")
            
            # Create progress bars
            pbar_total = tqdm(
                total=self.stats["total_items"],
                initial=skip,
                desc="Total Progress",
                unit="items",
                position=0,
                leave=True,
                bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {rate_fmt}]"
            )
            
            pbar_batch = tqdm(
                total=self.batch_size,
                desc="Current Batch",
                unit="items",
                position=1,
                leave=False,
                bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{rate_fmt}]"
            )
            
            # Process in batches
            for offset in range(skip, self.stats["total_items"], self.batch_size):
                batch_size = min(self.batch_size, self.stats["total_items"] - offset)
                
                # Update batch progress bar
                pbar_batch.reset()
                pbar_batch.set_description(f"Batch {offset//self.batch_size + 1}")
                pbar_batch.total = batch_size
                
                # Fetch batch from MongoDB
                try:
                    items = await mongodb_service.search_items(
                        limit=batch_size,
                        skip=offset
                    )
                    
                    if not items:
                        logger.warning(f"No items returned for offset {offset}")
                        continue
                    
                    # Process items
                    products_batch = []
                    for item_doc in items:
                        try:
                            # Convert to ONDC format
                            item = mongodb_doc_to_item(item_doc)
                            provider = None
                            
                            if item_doc.get("provider_info"):
                                provider = mongodb_doc_to_provider(item_doc["provider_info"][0])
                            
                            # Convert to search format
                            search_doc = item_to_search_format(
                                item,
                                provider,
                                original_doc=item_doc
                            )
                            products_batch.append(search_doc)
                            
                        except Exception as e:
                            item_id = item_doc.get("_id", "unknown")
                            self.log_error(item_id, str(e))
                            self.stats["failed"] += 1
                            logger.error(f"Error processing item {item_id}: {e}")
                        
                        pbar_batch.update(1)
                    
                    # Add to Qdrant if we have products
                    if products_batch:
                        try:
                            added = await vector_search.add_products_batch(products_batch)
                            self.stats["successful"] += added
                            self.stats["processed"] += len(items)
                            
                            # Update total progress
                            pbar_total.update(len(items))
                            
                            # Update stats display
                            elapsed = time.time() - self.stats["start_time"]
                            rate = self.stats["processed"] / elapsed if elapsed > 0 else 0
                            pbar_total.set_postfix({
                                "✅": self.stats["successful"],
                                "❌": self.stats["failed"],
                                "⚡": f"{rate:.1f} items/s"
                            })
                            
                        except Exception as e:
                            logger.error(f"Error adding batch to Qdrant: {e}")
                            self.stats["failed"] += len(products_batch)
                    
                    # Save checkpoint every 10 batches
                    if (offset // self.batch_size) % 10 == 0:
                        self.save_checkpoint()
                    
                except Exception as e:
                    logger.error(f"Error processing batch at offset {offset}: {e}")
                    continue
            
            # Close progress bars
            pbar_batch.close()
            pbar_total.close()
            
            # Final stats
            self.print_final_stats()
            
            # Save final checkpoint
            self.save_checkpoint()
            
            # Restore original collection name
            vector_search.collection_name = original_collection
            
        except Exception as e:
            logger.error(f"Fatal error during ingestion: {e}")
            raise
    
    def print_final_stats(self):
        """Print final statistics"""
        elapsed = time.time() - self.stats["start_time"]
        
        print("\n" + "="*60)
        print("🎉 INGESTION COMPLETE")
        print("="*60)
        print(f"📊 Total items: {self.stats['total_items']:,}")
        print(f"✅ Successful: {self.stats['successful']:,}")
        print(f"❌ Failed: {self.stats['failed']:,}")
        print(f"⏱️ Time elapsed: {elapsed/60:.1f} minutes")
        print(f"⚡ Average rate: {self.stats['processed']/elapsed:.1f} items/second")
        print(f"📁 Collection: {self.collection_name}")
        
        if self.stats["failed"] > 0:
            print(f"\n⚠️ Failed items logged to: {self.error_log_file}")
        
        # Print embedding cost estimate
        embedding_service = QdrantVectorSearch().embedding_service
        usage_stats = embedding_service.get_usage_stats()
        if usage_stats["total_requests"] > 0:
            print(f"\n💰 EMBEDDING COSTS:")
            print(f"   Total requests: {usage_stats['total_requests']:,}")
            print(f"   Estimated cost: ${usage_stats['estimated_cost_usd']:.4f}")
        
        print("="*60)


async def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(description="Ingest ONDC catalog to Qdrant")
    parser.add_argument(
        "--collection",
        default="ondc_products_v2",
        help="Qdrant collection name (default: ondc_products_v2)"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=2000,
        help="Batch size for processing (default: 20)"
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Clean checkpoint and start fresh"
    )
    
    args = parser.parse_args()
    
    # Create ingester
    ingester = CatalogIngester(
        collection_name=args.collection,
        batch_size=args.batch_size
    )
    
    # Clean checkpoint if requested
    if args.clean and os.path.exists(ingester.checkpoint_file):
        os.remove(ingester.checkpoint_file)
        logger.info(f"🗑️ Removed checkpoint file: {ingester.checkpoint_file}")
    
    # Start ingestion
    await ingester.ingest()


if __name__ == "__main__":
    print("🚀 ONDC Catalog Ingestion Script")
    print("================================")
    asyncio.run(main())