"""ONDC Schema Definitions and Validation"""

from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field, validator
from datetime import datetime
from enum import Enum


class ONDCCategory(str, Enum):
    """ONDC Category IDs"""
    GROCERY = "RET10"
    FOOD_BEVERAGE = "RET11"
    FASHION = "RET12"
    BEAUTY_PERSONAL_CARE = "RET13"
    ELECTRONICS = "RET14"
    HOME_DECOR = "RET15"
    APPLIANCES = "RET16"


class ONDCDescriptor(BaseModel):
    """ONDC Descriptor Schema"""
    name: str = Field(..., description="Product name")
    symbol: Optional[str] = Field(None, description="Product symbol/logo URL")
    short_desc: Optional[str] = Field(None, description="Short description")
    long_desc: Optional[str] = Field(None, description="Detailed description")
    images: List[str] = Field(default=[], description="Product images")


class ONDCPrice(BaseModel):
    """ONDC Price Schema"""
    value: float = Field(..., description="Current selling price")
    maximum_value: Optional[float] = Field(None, description="MRP/maximum price")
    currency: str = Field(default="INR", description="Currency code")


class ONDCLocation(BaseModel):
    """ONDC Location Schema"""
    id: str = Field(..., description="Location identifier")
    descriptor: Optional[ONDCDescriptor] = None
    gps: Optional[str] = Field(None, description="GPS coordinates")
    address: Optional[str] = Field(None, description="Full address")
    city: Optional[str] = Field(None, description="City name")
    country: Optional[str] = Field(None, description="Country code")
    area_code: Optional[str] = Field(None, description="Postal code")


class ONDCFulfillment(BaseModel):
    """ONDC Fulfillment Schema"""
    id: str = Field(..., description="Fulfillment identifier")
    type: str = Field(default="Delivery", description="Fulfillment type")
    rateable: Optional[bool] = Field(True, description="Can be rated")


class ONDCPayment(BaseModel):
    """ONDC Payment Schema"""
    id: str = Field(..., description="Payment method identifier")
    type: str = Field(..., description="Payment type (ON-ORDER, PRE-FULFILLMENT, etc.)")
    collected_by: str = Field(..., description="Who collects payment (BAP, BPP)")


class ONDCOffer(BaseModel):
    """ONDC Offer Schema"""
    id: str = Field(..., description="Offer identifier")
    descriptor: Optional[ONDCDescriptor] = None
    location_ids: List[str] = Field(default=[], description="Applicable locations")
    category_ids: List[str] = Field(default=[], description="Applicable categories")
    item_ids: List[str] = Field(default=[], description="Applicable items")


class ONDCItemTime(BaseModel):
    """ONDC Item Time Schema"""
    label: str = Field(..., description="Time label")
    timestamp: datetime = Field(..., description="Timestamp")


class ONDCItem(BaseModel):
    """ONDC Item Schema"""
    id: str = Field(..., description="Item identifier (SKU)")
    parent_item_id: Optional[str] = Field(None, description="Parent item identifier")
    descriptor: ONDCDescriptor = Field(..., description="Item descriptor")
    price: ONDCPrice = Field(..., description="Item price")
    category_id: str = Field(..., description="Item category")
    fulfillment_id: Optional[str] = Field(None, description="Fulfillment method")
    location_id: Optional[str] = Field(None, description="Location identifier")
    time: Optional[ONDCItemTime] = Field(None, description="Time-related info")
    rateable: bool = Field(default=True, description="Can be rated")
    matched: bool = Field(default=True, description="Matches search criteria")
    related: bool = Field(default=False, description="Related to other items")
    recommended: bool = Field(default=False, description="Recommended item")
    
    # ONDC specific fields
    ondc_org_returnable: bool = Field(default=True, alias="@ondc/org/returnable")
    ondc_org_seller_pickup_return: bool = Field(default=True, alias="@ondc/org/seller_pickup_return")
    ondc_org_return_window: str = Field(default="P7D", alias="@ondc/org/return_window")
    ondc_org_available_on_cod: bool = Field(default=True, alias="@ondc/org/available_on_cod")
    ondc_org_time_to_ship: str = Field(default="PT2H", alias="@ondc/org/time_to_ship")
    ondc_org_contact_details_consumer_care: Optional[str] = Field(None, alias="@ondc/org/contact_details_consumer_care")
    
    # Category-specific fields
    ondc_org_statutory_reqs_packaged_commodities: Optional[Dict[str, str]] = Field(None, alias="@ondc/org/statutory_reqs_packaged_commodities")
    ondc_org_statutory_reqs_prepackaged_food: Optional[Dict[str, str]] = Field(None, alias="@ondc/org/statutory_reqs_prepackaged_food")
    ondc_org_mandatory_reqs_veggies_fruits: Optional[Dict[str, str]] = Field(None, alias="@ondc/org/mandatory_reqs_veggies_fruits")


class ONDCProvider(BaseModel):
    """ONDC Provider Schema"""
    id: str = Field(..., description="Provider identifier")
    descriptor: ONDCDescriptor = Field(..., description="Provider descriptor")
    category_id: Optional[str] = Field(None, description="Provider category")
    rating: Optional[float] = Field(None, description="Provider rating")
    ttl: str = Field(default="P1D", description="Time to live")
    
    # Location and services
    locations: List[ONDCLocation] = Field(default=[], description="Provider locations")
    categories: List[str] = Field(default=[], description="Available categories")
    fulfillments: List[ONDCFulfillment] = Field(default=[], description="Fulfillment options")
    payments: List[ONDCPayment] = Field(default=[], description="Payment methods")
    offers: List[ONDCOffer] = Field(default=[], description="Available offers")
    items: List[ONDCItem] = Field(default=[], description="Available items")
    
    # ONDC specific fields
    ondc_org_fssai_license_no: Optional[str] = Field(None, alias="@ondc/org/fssai_license_no")
    ondc_org_contact_details_consumer_care: Optional[str] = Field(None, alias="@ondc/org/contact_details_consumer_care")


class ONDCCatalog(BaseModel):
    """ONDC Catalog Schema"""
    bpp_descriptor: ONDCDescriptor = Field(..., description="BPP descriptor")
    bpp_providers: List[ONDCProvider] = Field(..., description="List of providers")


class ONDCQuotationBreakup(BaseModel):
    """ONDC Quotation Breakup Schema"""
    ondc_org_item_id: str = Field(..., alias="@ondc/org/item_id")
    ondc_org_item_quantity: Dict[str, int] = Field(..., alias="@ondc/org/item_quantity")
    title: str = Field(..., description="Breakup item title")
    ondc_org_title_type: str = Field(..., alias="@ondc/org/title_type", description="Title type (item, delivery, packing, tax, convenience charge, discount)")
    price: ONDCPrice = Field(..., description="Price for this breakup item")
    

class ONDCQuotation(BaseModel):
    """ONDC Quotation Schema"""
    price: ONDCPrice = Field(..., description="Total price")
    breakup: List[ONDCQuotationBreakup] = Field(..., description="Price breakup")
    ttl: str = Field(default="PT30S", description="Quote validity")


# Validation functions
def validate_ondc_item(item_data: Dict[str, Any]) -> bool:
    """Validate item data against ONDC schema"""
    try:
        # Convert to ONDC format
        ondc_descriptor = ONDCDescriptor(
            name=item_data.get("name", ""),
            short_desc=item_data.get("description", "")[:100] if item_data.get("description") else None,
            long_desc=item_data.get("description", ""),
            images=item_data.get("images", [])
        )
        
        ondc_price = ONDCPrice(
            value=item_data.get("price", 0),
            currency=item_data.get("currency", "INR")
        )
        
        ondc_item = ONDCItem(
            id=item_data.get("id", ""),
            descriptor=ondc_descriptor,
            price=ondc_price,
            category_id=map_category_to_ondc(item_data.get("category", ""))
        )
        
        return True
        
    except Exception as e:
        print(f"ONDC validation error: {e}")
        return False


def map_category_to_ondc(category: str) -> str:
    """Map generic category to ONDC category ID"""
    category_mapping = {
        "electronics": ONDCCategory.ELECTRONICS.value,
        "fashion": ONDCCategory.FASHION.value,
        "sports": ONDCCategory.FASHION.value,  # Sports apparel goes to fashion
        "grocery": ONDCCategory.GROCERY.value,
        "food": ONDCCategory.FOOD_BEVERAGE.value,
        "beauty": ONDCCategory.BEAUTY_PERSONAL_CARE.value,
        "home": ONDCCategory.HOME_DECOR.value,
        "appliances": ONDCCategory.APPLIANCES.value
    }
    
    return category_mapping.get(category.lower(), ONDCCategory.ELECTRONICS.value)


def convert_to_ondc_format(item_data: Dict[str, Any]) -> Dict[str, Any]:
    """Convert generic item data to ONDC format"""
    try:
        # Create descriptor
        descriptor = {
            "name": item_data.get("name", ""),
            "short_desc": item_data.get("description", "")[:100] if item_data.get("description") else "",
            "long_desc": item_data.get("description", ""),
            "images": item_data.get("images", [])
        }
        
        # Create price
        price = {
            "value": float(item_data.get("price", 0)),
            "maximum_value": float(item_data.get("mrp", item_data.get("price", 0))),
            "currency": item_data.get("currency", "INR")
        }
        
        # Create ONDC item
        ondc_item = {
            "id": item_data.get("id", ""),
            "descriptor": descriptor,
            "price": price,
            "category_id": map_category_to_ondc(item_data.get("category", "")),
            "fulfillment_id": "delivery_1",
            "location_id": "location_1",
            "rateable": True,
            "matched": True,
            "related": False,
            "recommended": False,
            "@ondc/org/returnable": item_data.get("returnable", True),
            "@ondc/org/seller_pickup_return": True,
            "@ondc/org/return_window": "P7D",
            "@ondc/org/available_on_cod": item_data.get("cod_available", True),
            "@ondc/org/time_to_ship": "PT2H",
            "@ondc/org/contact_details_consumer_care": "support@seller.com"
        }
        
        # Add category-specific fields
        if item_data.get("category", "").lower() == "food":
            ondc_item["@ondc/org/statutory_reqs_prepackaged_food"] = {
                "nutritional_info": "Available on package",
                "additives_info": "Available on package",
                "brand_owner_FSSAI_license_no": "12345678901234",
                "other_FSSAI_license_no": "12345678901234"
            }
        
        return ondc_item
        
    except Exception as e:
        print(f"Error converting to ONDC format: {e}")
        return item_data


# Sample ONDC provider data
def create_sample_ondc_provider(provider_id: str, name: str) -> Dict[str, Any]:
    """Create sample ONDC provider data"""
    return {
        "id": provider_id,
        "descriptor": {
            "name": name,
            "symbol": f"https://example.com/symbols/{provider_id}.jpg",
            "short_desc": f"{name} - Quality products",
            "long_desc": f"{name} is a trusted seller offering quality products with excellent service",
            "images": [f"https://example.com/providers/{provider_id}.jpg"]
        },
        "category_id": "retail",
        "rating": 4.5,
        "ttl": "P1D",
        "locations": [
            {
                "id": "location_1",
                "descriptor": {"name": "Main Store"},
                "gps": "12.9716,77.5946",
                "address": "123 Main Street, City, State 560001",
                "city": "Bangalore",
                "country": "IND",
                "area_code": "560001"
            }
        ],
        "fulfillments": [
            {
                "id": "delivery_1",
                "type": "Delivery",
                "rateable": True
            },
            {
                "id": "pickup_1",
                "type": "Self-Pickup",
                "rateable": True
            }
        ],
        "payments": [
            {
                "id": "payment_1",
                "type": "ON-ORDER",
                "collected_by": "BAP"
            },
            {
                "id": "payment_2",
                "type": "PRE-FULFILLMENT",
                "collected_by": "BPP"
            }
        ],
        "@ondc/org/contact_details_consumer_care": f"support@{provider_id}.com,1800-123-4567",
        "offers": [],
        "items": []
    }