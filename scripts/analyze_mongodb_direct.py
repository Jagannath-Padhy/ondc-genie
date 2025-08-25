#!/usr/bin/env python3
"""Direct MongoDB analysis for ONDC catalog data"""

import asyncio
import json
import os
from datetime import datetime
from typing import Dict, Any, List
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv

# Load environment
load_dotenv()

# MongoDB connection
MONGODB_URI = os.getenv("DB_URI")
DATABASE_NAME = os.getenv("MONGODB_DATABASE")

async def get_collection_stats(db, collection_name: str) -> Dict[str, Any]:
    """Get statistics for a collection"""
    collection = db[collection_name]
    
    # Count documents
    count = await collection.count_documents({})
    
    # Get sample documents
    samples = await collection.find().limit(5).to_list(5)
    
    # Get field statistics
    field_stats = {}
    if samples:
        # Analyze first document structure
        first_doc = samples[0]
        field_stats = analyze_document_structure(first_doc)
    
    return {
        "name": collection_name,
        "count": count,
        "field_count": len(field_stats),
        "fields": list(field_stats.keys()),
        "samples": samples
    }

def analyze_document_structure(doc: Dict[str, Any], prefix: str = "") -> Dict[str, str]:
    """Recursively analyze document structure"""
    fields = {}
    
    for key, value in doc.items():
        if key == "_id":
            continue
            
        field_path = f"{prefix}.{key}" if prefix else key
        
        if isinstance(value, dict):
            fields[field_path] = "object"
            # Recursively analyze nested objects
            nested_fields = analyze_document_structure(value, field_path)
            fields.update(nested_fields)
        elif isinstance(value, list):
            fields[field_path] = f"array[{len(value)}]"
            # Analyze first item if array is not empty
            if value and isinstance(value[0], dict):
                nested_fields = analyze_document_structure(value[0], f"{field_path}[0]")
                fields.update(nested_fields)
        else:
            fields[field_path] = type(value).__name__
    
    return fields

async def analyze_items_collection(db) -> Dict[str, Any]:
    """Detailed analysis of items collection"""
    print("\n🛍️  Analyzing Items Collection in Detail...")
    
    items = db["items"]
    
    # Get sample items with different queries
    all_items_sample = await items.find({"isDeleted": {"$ne": True}}).limit(100).to_list(100)
    
    # Category distribution
    category_pipeline = [
        {"$match": {"isDeleted": {"$ne": True}}},
        {"$group": {"_id": "$category_id", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 20}
    ]
    categories = await items.aggregate(category_pipeline).to_list(20)
    
    # Price range analysis
    price_pipeline = [
        {"$match": {"isDeleted": {"$ne": True}, "price.value": {"$exists": True}}},
        {"$group": {
            "_id": None,
            "min_price": {"$min": "$price.value"},
            "max_price": {"$max": "$price.value"},
            "avg_price": {"$avg": "$price.value"}
        }}
    ]
    price_stats = await items.aggregate(price_pipeline).to_list(1)
    
    # Text field coverage
    text_coverage = {
        "with_name": 0,
        "with_short_desc": 0,
        "with_long_desc": 0,
        "with_category": 0,
        "with_images": 0
    }
    
    search_text_samples = []
    
    for item in all_items_sample:
        descriptor = item.get("descriptor", {})
        
        if descriptor.get("name"):
            text_coverage["with_name"] += 1
        if descriptor.get("short_desc"):
            text_coverage["with_short_desc"] += 1
        if descriptor.get("long_desc"):
            text_coverage["with_long_desc"] += 1
        if item.get("category_id"):
            text_coverage["with_category"] += 1
        if descriptor.get("images") and len(descriptor.get("images", [])) > 0:
            text_coverage["with_images"] += 1
        
        # Create sample search text
        if len(search_text_samples) < 5:
            search_text = f"{descriptor.get('name', '')} {descriptor.get('short_desc', '')} {item.get('category_id', '')}"
            search_text_samples.append({
                "id": str(item.get("_id", "")),
                "name": descriptor.get("name", ""),
                "search_text": search_text.strip(),
                "price": item.get("price", {}).get("value", 0),
                "category": item.get("category_id", "")
            })
    
    # Convert coverage to percentages
    total_sample = len(all_items_sample)
    for key in text_coverage:
        text_coverage[key] = (text_coverage[key] / total_sample * 100) if total_sample > 0 else 0
    
    return {
        "total_items": await items.count_documents({"isDeleted": {"$ne": True}}),
        "categories": [{"category": c["_id"], "count": c["count"]} for c in categories],
        "price_stats": price_stats[0] if price_stats else {},
        "text_coverage_percent": text_coverage,
        "search_text_samples": search_text_samples
    }

async def analyze_providers_collection(db) -> Dict[str, Any]:
    """Detailed analysis of providers collection"""
    print("\n🏪 Analyzing Providers Collection...")
    
    providers = db["providers"]
    
    # Get sample providers
    sample_providers = await providers.find({
        "isDeleted": {"$ne": True},
        "isBlacklisted": {"$ne": True}
    }).limit(50).to_list(50)
    
    # Domain distribution
    domain_pipeline = [
        {"$match": {"isDeleted": {"$ne": True}, "isBlacklisted": {"$ne": True}}},
        {"$group": {"_id": "$domain", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}}
    ]
    domains = await providers.aggregate(domain_pipeline).to_list(None)
    
    # Location analysis
    location_info = {
        "providers_with_locations": 0,
        "total_locations": 0,
        "cities": {}
    }
    
    for provider in sample_providers:
        locations = provider.get("locations", [])
        if locations:
            location_info["providers_with_locations"] += 1
            location_info["total_locations"] += len(locations)
            
            for loc in locations:
                if isinstance(loc, dict) and "address" in loc:
                    city = loc["address"].get("city", "Unknown")
                    location_info["cities"][city] = location_info["cities"].get(city, 0) + 1
    
    return {
        "total_providers": await providers.count_documents({
            "isDeleted": {"$ne": True},
            "isBlacklisted": {"$ne": True}
        }),
        "domains": [{"domain": d["_id"], "count": d["count"]} for d in domains],
        "location_info": location_info
    }

async def generate_qdrant_schema_recommendation(items_analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Generate Qdrant collection schema recommendation"""
    return {
        "collection_name": "ondc_products",
        "vector_config": {
            "size": 384,  # sentence-transformers/all-MiniLM-L6-v2
            "distance": "Cosine"
        },
        "payload_schema": {
            "item_id": {"type": "keyword", "indexed": True},
            "name": {"type": "text", "indexed": True},
            "price": {"type": "float", "indexed": True},
            "currency": {"type": "keyword", "indexed": True},
            "category": {"type": "keyword", "indexed": True},
            "provider_id": {"type": "keyword", "indexed": True},
            "provider_name": {"type": "text", "indexed": False},
            "available": {"type": "bool", "indexed": True},
            "cod_available": {"type": "bool", "indexed": True},
            "returnable": {"type": "bool", "indexed": True},
            "images": {"type": "text[]", "indexed": False},
            "created_at": {"type": "datetime", "indexed": True}
        },
        "text_fields_for_embedding": [
            "descriptor.name",
            "descriptor.short_desc",
            "descriptor.long_desc",
            "category_id"
        ],
        "estimated_vectors": items_analysis.get("total_items", 0)
    }

async def main():
    """Run MongoDB analysis"""
    print("🚀 MongoDB ONDC Catalog Analysis")
    print("=" * 60)
    print(f"📦 Database: {DATABASE_NAME}")
    print(f"🔗 Connection: {MONGODB_URI.split('@')[1] if '@' in MONGODB_URI else 'localhost'}")
    
    # Create output directory
    os.makedirs("samples", exist_ok=True)
    
    client = AsyncIOMotorClient(MONGODB_URI)
    db = client[DATABASE_NAME]
    
    try:
        # Test connection
        await client.admin.command('ping')
        print("✅ Connected to MongoDB successfully!")
        
        # Analyze main collections
        collections = ["items", "providers", "bpps", "customgroups", "customizations", "offers", "variantgroups", "searchdumps"]
        
        collection_stats = {}
        
        for collection_name in collections:
            try:
                stats = await get_collection_stats(db, collection_name)
                collection_stats[collection_name] = stats
                
                print(f"\n📊 {collection_name}: {stats['count']:,} documents")
                
                # Save sample documents
                if stats['samples']:
                    with open(f"samples/{collection_name}_sample.json", "w") as f:
                        json.dump(stats['samples'][0], f, indent=2, default=str)
                        
            except Exception as e:
                print(f"❌ Error analyzing {collection_name}: {e}")
        
        # Detailed analysis
        items_analysis = await analyze_items_collection(db)
        providers_analysis = await analyze_providers_collection(db)
        
        # Generate Qdrant schema recommendation
        qdrant_schema = await generate_qdrant_schema_recommendation(items_analysis)
        
        # Create final report
        report = {
            "timestamp": datetime.now().isoformat(),
            "database": DATABASE_NAME,
            "collections": collection_stats,
            "items_analysis": items_analysis,
            "providers_analysis": providers_analysis,
            "qdrant_schema_recommendation": qdrant_schema,
            "implementation_steps": [
                "1. Install Qdrant and create collection with recommended schema",
                "2. Extract items with relevant text fields from MongoDB",
                "3. Generate embeddings using sentence-transformers",
                "4. Batch insert vectors with metadata into Qdrant",
                "5. Implement hybrid search API with filters",
                "6. Add incremental sync for updates"
            ]
        }
        
        # Save report
        with open("mongodb_analysis_report.json", "w") as f:
            json.dump(report, f, indent=2, default=str)
        
        # Print summary
        print("\n" + "=" * 60)
        print("📊 ANALYSIS SUMMARY")
        print("=" * 60)
        print(f"✅ Total Items: {items_analysis['total_items']:,}")
        print(f"✅ Total Providers: {providers_analysis['total_providers']:,}")
        print(f"✅ Top Categories: {len(items_analysis['categories'])}")
        print(f"✅ Price Range: ${items_analysis['price_stats'].get('min_price', 0):.2f} - ${items_analysis['price_stats'].get('max_price', 0):.2f}")
        
        print("\n📝 Text Coverage:")
        for field, coverage in items_analysis['text_coverage_percent'].items():
            print(f"  {field}: {coverage:.1f}%")
        
        print("\n🚀 Ready for Qdrant Integration!")
        print(f"  Recommended vector size: {qdrant_schema['vector_config']['size']}")
        print(f"  Estimated vectors: {qdrant_schema['estimated_vectors']:,}")
        
        print("\n✅ Analysis complete! Check mongodb_analysis_report.json for full details.")
        
    except Exception as e:
        print(f"\n❌ Analysis failed: {e}")
        raise
    
    finally:
        client.close()

if __name__ == "__main__":
    asyncio.run(main())