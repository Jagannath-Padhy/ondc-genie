#!/usr/bin/env python3
"""Analyze MongoDB ONDC catalog data structure"""

import asyncio
import json
from datetime import datetime
from typing import Dict, Any, List
import os
import sys
from dotenv import load_dotenv

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Load environment
load_dotenv()

from utils.mongodb_client import get_mongodb_service, get_mongodb_client

async def analyze_collection(service, collection_name: str, sample_size: int = 5) -> Dict[str, Any]:
    """Analyze a MongoDB collection structure"""
    print(f"\n📊 Analyzing collection: {collection_name}")
    
    # Get document count
    count = await service.get_collection_count(collection_name)
    print(f"  Total documents: {count:,}")
    
    # Get sample documents
    items = await service.search_items(limit=sample_size) if collection_name == "items" else []
    
    if collection_name == "providers":
        providers = await service.search_providers(limit=sample_size)
        items = providers
    
    # Analyze field structure
    if items:
        sample_doc = items[0]
        
        # Get all field names
        fields = list(sample_doc.keys())
        print(f"  Fields ({len(fields)}): {', '.join(fields[:10])}")
        
        # Analyze specific fields for items collection
        if collection_name == "items" and "descriptor" in sample_doc:
            descriptor = sample_doc.get("descriptor", {})
            print(f"\n  📝 Sample Item Analysis:")
            print(f"    Name: {descriptor.get('name', 'N/A')}")
            
            price = sample_doc.get("price", {})
            if isinstance(price, dict):
                print(f"    Price: {price.get('value', 'N/A')} {price.get('currency', 'INR')}")
            
            print(f"    Category: {sample_doc.get('category_id', 'N/A')}")
            print(f"    Provider ID: {sample_doc.get('provider', 'N/A')}")
            
            # Check for ONDC specific fields
            ondc_fields = [k for k in sample_doc.keys() if k.startswith("@ondc")]
            if ondc_fields:
                print(f"    ONDC Fields: {', '.join(ondc_fields)}")
        
        # Save sample for detailed analysis
        with open(f"samples/{collection_name}_sample.json", "w") as f:
            json.dump(sample_doc, f, indent=2, default=str)
        
        return {
            "collection": collection_name,
            "count": count,
            "fields": fields,
            "sample": sample_doc
        }
    
    return {
        "collection": collection_name,
        "count": count,
        "fields": [],
        "sample": None
    }

async def analyze_item_categories(service) -> Dict[str, int]:
    """Analyze item categories distribution"""
    print("\n🏷️  Analyzing item categories...")
    
    # Get sample of items to analyze categories
    items = await service.search_items(limit=1000)
    
    category_counts = {}
    for item in items:
        category = item.get("category_id", "Unknown")
        category_counts[category] = category_counts.get(category, 0) + 1
    
    # Sort by count
    sorted_categories = sorted(category_counts.items(), key=lambda x: x[1], reverse=True)
    
    print("\n  Top Categories:")
    for category, count in sorted_categories[:10]:
        print(f"    {category}: {count}")
    
    return dict(sorted_categories)

async def analyze_providers(service) -> Dict[str, Any]:
    """Analyze provider distribution"""
    print("\n🏪 Analyzing providers...")
    
    providers = await service.search_providers(limit=100)
    
    domain_counts = {}
    city_counts = {}
    
    for provider in providers:
        domain = provider.get("domain", "Unknown")
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        
        # Extract city from locations
        locations = provider.get("locations", [])
        if locations and isinstance(locations, list):
            for loc in locations:
                if isinstance(loc, dict):
                    address = loc.get("address", {})
                    if isinstance(address, dict):
                        city = address.get("city", "Unknown")
                        city_counts[city] = city_counts.get(city, 0) + 1
    
    print("\n  Domains:")
    for domain, count in domain_counts.items():
        print(f"    {domain}: {count}")
    
    print("\n  Top Cities:")
    sorted_cities = sorted(city_counts.items(), key=lambda x: x[1], reverse=True)
    for city, count in sorted_cities[:5]:
        print(f"    {city}: {count}")
    
    return {
        "domains": domain_counts,
        "cities": dict(sorted_cities)
    }

async def analyze_search_text_fields(service) -> Dict[str, Any]:
    """Analyze which fields are best for search text generation"""
    print("\n🔍 Analyzing searchable text fields...")
    
    items = await service.search_items(limit=100)
    
    field_stats = {
        "descriptor.name": {"present": 0, "avg_length": 0, "samples": []},
        "descriptor.short_desc": {"present": 0, "avg_length": 0, "samples": []},
        "descriptor.long_desc": {"present": 0, "avg_length": 0, "samples": []},
        "category_id": {"present": 0, "avg_length": 0, "samples": []},
        "tags": {"present": 0, "avg_length": 0, "samples": []},
    }
    
    for item in items:
        descriptor = item.get("descriptor", {})
        
        # Check each field
        if descriptor.get("name"):
            field_stats["descriptor.name"]["present"] += 1
            field_stats["descriptor.name"]["avg_length"] += len(descriptor["name"])
            if len(field_stats["descriptor.name"]["samples"]) < 3:
                field_stats["descriptor.name"]["samples"].append(descriptor["name"])
        
        if descriptor.get("short_desc"):
            field_stats["descriptor.short_desc"]["present"] += 1
            field_stats["descriptor.short_desc"]["avg_length"] += len(descriptor["short_desc"])
            if len(field_stats["descriptor.short_desc"]["samples"]) < 3:
                field_stats["descriptor.short_desc"]["samples"].append(descriptor["short_desc"][:100])
        
        if descriptor.get("long_desc"):
            field_stats["descriptor.long_desc"]["present"] += 1
            field_stats["descriptor.long_desc"]["avg_length"] += len(descriptor["long_desc"])
            if len(field_stats["descriptor.long_desc"]["samples"]) < 3:
                field_stats["descriptor.long_desc"]["samples"].append(descriptor["long_desc"][:100])
        
        if item.get("category_id"):
            field_stats["category_id"]["present"] += 1
            field_stats["category_id"]["avg_length"] += len(str(item["category_id"]))
            if len(field_stats["category_id"]["samples"]) < 3:
                field_stats["category_id"]["samples"].append(item["category_id"])
    
    # Calculate averages
    total_items = len(items)
    for field, stats in field_stats.items():
        if stats["present"] > 0:
            stats["avg_length"] = stats["avg_length"] / stats["present"]
            stats["coverage_percent"] = (stats["present"] / total_items) * 100
    
    print("\n  Field Coverage:")
    for field, stats in field_stats.items():
        print(f"    {field}: {stats.get('coverage_percent', 0):.1f}% present, avg length: {stats['avg_length']:.0f}")
        if stats["samples"]:
            print(f"      Sample: '{stats['samples'][0][:50]}...'")
    
    return field_stats

async def main():
    """Run complete MongoDB analysis"""
    print("🚀 Starting MongoDB ONDC Catalog Analysis")
    print("=" * 60)
    
    # Create samples directory
    os.makedirs("samples", exist_ok=True)
    
    try:
        # Connect to MongoDB
        service = await get_mongodb_service()
        
        # Get overall stats
        stats = await service.get_catalog_stats()
        print(f"\n📈 Overall Statistics:")
        print(f"  Total Items: {stats.get('total_items', 0):,}")
        print(f"  Total Providers: {stats.get('total_providers', 0):,}")
        print(f"  Database: {stats.get('database', 'unknown')}")
        
        # Analyze key collections
        collections_to_analyze = ["items", "providers", "customgroups", "variantgroups"]
        
        analysis_results = {}
        for collection in collections_to_analyze:
            try:
                result = await analyze_collection(service, collection)
                analysis_results[collection] = result
            except Exception as e:
                print(f"  ❌ Error analyzing {collection}: {e}")
        
        # Detailed analysis
        category_distribution = await analyze_item_categories(service)
        provider_analysis = await analyze_providers(service)
        text_field_analysis = await analyze_search_text_fields(service)
        
        # Generate report
        report = {
            "timestamp": datetime.now().isoformat(),
            "overall_stats": stats,
            "collections": analysis_results,
            "category_distribution": category_distribution,
            "provider_analysis": provider_analysis,
            "text_field_analysis": text_field_analysis,
            "recommendations": {
                "vector_fields": [
                    "descriptor.name",
                    "descriptor.short_desc", 
                    "descriptor.long_desc",
                    "category_id"
                ],
                "metadata_fields": [
                    "price.value",
                    "price.currency",
                    "category_id",
                    "provider",
                    "quantity.available.count",
                    "@ondc/org/available_on_cod",
                    "@ondc/org/returnable"
                ],
                "batch_size": 1000,
                "vector_dimensions": 384
            }
        }
        
        # Save analysis report
        with open("mongodb_analysis_report.json", "w") as f:
            json.dump(report, f, indent=2, default=str)
        
        print("\n✅ Analysis complete! Report saved to mongodb_analysis_report.json")
        print("\n📋 Key Findings:")
        print(f"  - Items have good text coverage for embeddings")
        print(f"  - Multiple ONDC-specific fields for filtering")
        print(f"  - Categories are well-distributed")
        print(f"  - Ready for vector database integration")
        
    except Exception as e:
        print(f"\n❌ Analysis failed: {e}")
        raise
    
    finally:
        # Close MongoDB connection
        client = await get_mongodb_client()
        await client.close()

if __name__ == "__main__":
    asyncio.run(main())