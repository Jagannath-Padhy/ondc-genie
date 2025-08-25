#!/usr/bin/env python3
"""Production MongoDB to Qdrant ETL Pipeline for ONDC Catalog"""

import asyncio
import logging
import time
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
import os
import sys
from tqdm import tqdm
import numpy as np

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from motor.motor_asyncio import AsyncIOMotorClient
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, UpdateStatus
from sentence_transformers import SentenceTransformer
from dotenv import load_dotenv

# Load environment
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration
MONGODB_URI = os.getenv("DB_URI")
DATABASE_NAME = os.getenv("MONGODB_DATABASE")
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "ondc_products")

# ETL Configuration
BATCH_SIZE = 1000
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
MAX_TEXT_LENGTH = 512
VECTOR_DIMENSION = 384

@dataclass
class ETLMetrics:
    """Metrics for ETL pipeline execution"""
    total_documents: int = 0
    processed_documents: int = 0
    successful_inserts: int = 0
    failed_inserts: int = 0
    skipped_documents: int = 0
    start_time: float = field(default_factory=time.time)
    end_time: Optional[float] = None
    
    @property
    def duration_seconds(self) -> float:
        end = self.end_time or time.time()
        return end - self.start_time
    
    @property
    def documents_per_second(self) -> float:
        if self.duration_seconds > 0:
            return self.processed_documents / self.duration_seconds
        return 0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_documents": self.total_documents,
            "processed_documents": self.processed_documents,
            "successful_inserts": self.successful_inserts,
            "failed_inserts": self.failed_inserts,
            "skipped_documents": self.skipped_documents,
            "duration_seconds": self.duration_seconds,
            "documents_per_second": self.documents_per_second,
            "success_rate": self.successful_inserts / max(self.processed_documents, 1)
        }

class ONDCTextProcessor:
    """Process ONDC item data for search text generation"""
    
    @staticmethod
    def create_search_text(item: Dict[str, Any], provider_name: str = "") -> str:
        """Create optimized search text from item data"""
        components = []
        
        # Extract descriptor fields
        descriptor = item.get("descriptor", {})
        if descriptor.get("name"):
            components.append(descriptor["name"])
        
        if descriptor.get("short_desc"):
            components.append(descriptor["short_desc"])
        
        if descriptor.get("long_desc"):
            # Limit long description to first 200 chars
            long_desc = descriptor["long_desc"][:200]
            components.append(long_desc)
        
        # Add category
        if item.get("category_id"):
            components.append(f"Category: {item['category_id']}")
        
        # Add provider name if available
        if provider_name:
            components.append(f"Seller: {provider_name}")
        
        # Add key attributes
        attributes = item.get("attributes", {})
        if isinstance(attributes, dict):
            for key, value in list(attributes.items())[:5]:  # Limit to 5 attributes
                if isinstance(value, (str, int, float)):
                    components.append(f"{key}: {value}")
        
        # Add tags if present
        tags = item.get("tags", [])
        if isinstance(tags, list):
            for tag in tags[:3]:  # Limit to 3 tags
                if isinstance(tag, dict) and tag.get("code"):
                    components.append(f"Tag: {tag['code']}")
        
        # Combine and clean
        search_text = " ".join(components)
        search_text = " ".join(search_text.split())  # Remove extra whitespace
        
        # Limit total length
        if len(search_text) > MAX_TEXT_LENGTH:
            search_text = search_text[:MAX_TEXT_LENGTH]
        
        return search_text
    
    @staticmethod
    def extract_metadata(item: Dict[str, Any]) -> Dict[str, Any]:
        """Extract metadata for filtering and display"""
        descriptor = item.get("descriptor", {})
        price_info = item.get("price", {})
        quantity_info = item.get("quantity", {})
        
        # Parse price
        price = 0.0
        if isinstance(price_info, dict):
            try:
                price = float(price_info.get("value", 0))
            except (ValueError, TypeError):
                price = 0.0
        
        # Parse availability
        available = True
        if isinstance(quantity_info, dict):
            available_info = quantity_info.get("available", {})
            if isinstance(available_info, dict):
                count = available_info.get("count", "1")
                try:
                    available = int(count) > 0
                except (ValueError, TypeError):
                    available = True
        
        # Extract images
        images = descriptor.get("images", [])
        if not isinstance(images, list):
            images = []
        
        metadata = {
            "item_id": str(item.get("_id", "")),
            "name": descriptor.get("name", ""),
            "price": price,
            "currency": price_info.get("currency", "INR") if isinstance(price_info, dict) else "INR",
            "category": item.get("category_id", ""),
            "provider_id": str(item.get("provider", "")),
            "available": available,
            "cod_available": bool(item.get("@ondc/org/available_on_cod", False)),
            "returnable": bool(item.get("@ondc/org/returnable", False)),
            "images": images[:3],  # Limit to 3 images
            "created_at": item.get("createdAt", datetime.utcnow()).isoformat() if item.get("createdAt") else datetime.utcnow().isoformat()
        }
        
        return metadata

class MongoDBToQdrantETL:
    """Production ETL pipeline for MongoDB to Qdrant"""
    
    def __init__(self):
        self.mongo_client = None
        self.qdrant_client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
        self.embedding_model = SentenceTransformer(EMBEDDING_MODEL)
        self.text_processor = ONDCTextProcessor()
        self.metrics = ETLMetrics()
        
        logger.info(f"Initialized ETL pipeline")
        logger.info(f"MongoDB: {DATABASE_NAME}")
        logger.info(f"Qdrant: {QDRANT_HOST}:{QDRANT_PORT}/{QDRANT_COLLECTION}")
        logger.info(f"Embedding Model: {EMBEDDING_MODEL}")
    
    async def connect_mongodb(self):
        """Connect to MongoDB"""
        self.mongo_client = AsyncIOMotorClient(MONGODB_URI)
        self.db = self.mongo_client[DATABASE_NAME]
        
        # Test connection
        await self.mongo_client.admin.command('ping')
        logger.info("✅ Connected to MongoDB")
    
    def generate_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a batch of texts"""
        try:
            embeddings = self.embedding_model.encode(
                texts,
                batch_size=32,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=True  # Cosine similarity
            )
            return embeddings.tolist()
        except Exception as e:
            logger.error(f"Error generating embeddings: {e}")
            # Return zero vectors as fallback
            return [[0.0] * VECTOR_DIMENSION for _ in texts]
    
    async def extract_items_batch(self, skip: int, limit: int) -> List[Dict[str, Any]]:
        """Extract a batch of items from MongoDB"""
        pipeline = [
            {"$match": {"isDeleted": {"$ne": True}}},
            {"$skip": skip},
            {"$limit": limit},
            {"$lookup": {
                "from": "providers",
                "localField": "provider",
                "foreignField": "_id",
                "as": "provider_info"
            }}
        ]
        
        items = await self.db["items"].aggregate(pipeline).to_list(None)
        return items
    
    def prepare_qdrant_points(
        self, 
        items: List[Dict[str, Any]], 
        embeddings: List[List[float]],
        start_id: int
    ) -> List[PointStruct]:
        """Prepare Qdrant points from items and embeddings"""
        points = []
        
        for idx, (item, embedding) in enumerate(zip(items, embeddings)):
            try:
                # Extract provider name
                provider_name = ""
                provider_info = item.get("provider_info", [])
                if provider_info and isinstance(provider_info, list) and provider_info[0]:
                    provider_descriptor = provider_info[0].get("descriptor", {})
                    provider_name = provider_descriptor.get("name", "")
                
                # Extract metadata
                metadata = self.text_processor.extract_metadata(item)
                metadata["provider_name"] = provider_name
                
                # Create point
                point = PointStruct(
                    id=start_id + idx,
                    vector=embedding,
                    payload=metadata
                )
                points.append(point)
                
            except Exception as e:
                logger.warning(f"Error processing item {item.get('_id')}: {e}")
                self.metrics.skipped_documents += 1
        
        return points
    
    async def run_etl(self, limit: Optional[int] = None):
        """Run the complete ETL pipeline"""
        try:
            # Connect to MongoDB
            await self.connect_mongodb()
            
            # Get total item count
            total_count = await self.db["items"].count_documents({"isDeleted": {"$ne": True}})
            if limit:
                total_count = min(total_count, limit)
            
            self.metrics.total_documents = total_count
            logger.info(f"📊 Starting ETL for {total_count:,} items")
            
            # Check Qdrant collection
            collections = self.qdrant_client.get_collections().collections
            if not any(c.name == QDRANT_COLLECTION for c in collections):
                logger.error(f"❌ Collection '{QDRANT_COLLECTION}' not found. Run qdrant_setup.py first!")
                return
            
            # Process in batches
            processed = 0
            point_id = 1
            
            with tqdm(total=total_count, desc="Processing items") as pbar:
                while processed < total_count:
                    batch_start = time.time()
                    
                    # Extract batch from MongoDB
                    items = await self.extract_items_batch(processed, BATCH_SIZE)
                    if not items:
                        break
                    
                    # Generate search texts
                    search_texts = []
                    for item in items:
                        provider_name = ""
                        provider_info = item.get("provider_info", [])
                        if provider_info and isinstance(provider_info, list) and provider_info[0]:
                            provider_descriptor = provider_info[0].get("descriptor", {})
                            provider_name = provider_descriptor.get("name", "")
                        
                        search_text = self.text_processor.create_search_text(item, provider_name)
                        search_texts.append(search_text)
                    
                    # Generate embeddings
                    embeddings = self.generate_embeddings_batch(search_texts)
                    
                    # Prepare Qdrant points
                    points = self.prepare_qdrant_points(items, embeddings, point_id)
                    
                    # Insert into Qdrant
                    if points:
                        try:
                            operation_info = self.qdrant_client.upsert(
                                collection_name=QDRANT_COLLECTION,
                                points=points,
                                wait=True
                            )
                            
                            if operation_info.status == UpdateStatus.COMPLETED:
                                self.metrics.successful_inserts += len(points)
                            else:
                                self.metrics.failed_inserts += len(points)
                                logger.warning(f"Batch insert failed: {operation_info}")
                        
                        except Exception as e:
                            self.metrics.failed_inserts += len(points)
                            logger.error(f"Error inserting batch: {e}")
                    
                    # Update metrics
                    processed += len(items)
                    self.metrics.processed_documents = processed
                    point_id += len(points)
                    
                    # Update progress
                    pbar.update(len(items))
                    
                    # Log batch performance
                    batch_duration = time.time() - batch_start
                    logger.debug(f"Batch processed: {len(items)} items in {batch_duration:.2f}s")
            
            # Finalize metrics
            self.metrics.end_time = time.time()
            
            # Print summary
            self._print_summary()
            
        except Exception as e:
            logger.error(f"ETL pipeline failed: {e}")
            raise
        
        finally:
            if self.mongo_client:
                self.mongo_client.close()
    
    def _print_summary(self):
        """Print ETL execution summary"""
        metrics = self.metrics.to_dict()
        
        print("\n" + "=" * 60)
        print("📊 ETL PIPELINE SUMMARY")
        print("=" * 60)
        print(f"✅ Total Documents: {metrics['total_documents']:,}")
        print(f"✅ Processed: {metrics['processed_documents']:,}")
        print(f"✅ Successful Inserts: {metrics['successful_inserts']:,}")
        print(f"❌ Failed Inserts: {metrics['failed_inserts']:,}")
        print(f"⏭️  Skipped: {metrics['skipped_documents']:,}")
        print(f"⏱️  Duration: {metrics['duration_seconds']:.2f} seconds")
        print(f"📈 Speed: {metrics['documents_per_second']:.2f} docs/sec")
        print(f"✨ Success Rate: {metrics['success_rate']:.1%}")
        print("=" * 60)

async def main():
    """Run the MongoDB to Qdrant ETL pipeline"""
    import argparse
    
    parser = argparse.ArgumentParser(description="MongoDB to Qdrant ETL Pipeline")
    parser.add_argument("--limit", type=int, help="Limit number of documents to process")
    parser.add_argument("--batch-size", type=int, default=1000, help="Batch size for processing")
    args = parser.parse_args()
    
    if args.batch_size:
        global BATCH_SIZE
        BATCH_SIZE = args.batch_size
    
    # Run ETL
    etl = MongoDBToQdrantETL()
    await etl.run_etl(limit=args.limit)

if __name__ == "__main__":
    asyncio.run(main())