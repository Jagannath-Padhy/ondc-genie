"""Python Models matching TypeScript ONDC Schemas"""

from typing import List, Optional, Dict, Any, Union
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime
from enum import Enum
from bson import ObjectId


class PyObjectId(ObjectId):
    """Custom ObjectId type for Pydantic"""
    @classmethod
    def __get_validators__(cls):
        yield cls.validate

    @classmethod
    def validate(cls, v, values=None):
        if not ObjectId.is_valid(v):
            raise ValueError("Invalid ObjectId")
        return ObjectId(v)

    @classmethod
    def __get_pydantic_json_schema__(cls, schema, handler):
        schema.update(type="string")
        return schema


# Descriptor Models
class ONDCDescriptor(BaseModel):
    """ONDC Descriptor Model"""
    name: Optional[str] = None
    symbol: Optional[str] = None
    short_desc: Optional[str] = None
    long_desc: Optional[str] = None
    code: Optional[str] = None
    images: List[str] = Field(default_factory=list)


# Quantity Models
class MeasureUnit(BaseModel):
    """Measure unit for quantity"""
    unit: Optional[str] = None
    value: Optional[float] = None


class Measure(BaseModel):
    """Measure for unitized quantity"""
    unit: str
    value: float


class UnitizedQuantity(BaseModel):
    """Unitized quantity model"""
    measure: Measure


class AvailableQuantity(BaseModel):
    """Available quantity model"""
    count: Optional[str] = None


class MaximumQuantity(BaseModel):
    """Maximum quantity model"""
    count: Optional[str] = None


class ONDCQuantity(BaseModel):
    """ONDC Quantity Model"""
    unitized: Optional[UnitizedQuantity] = None
    available: Optional[AvailableQuantity] = None
    maximum: Optional[MaximumQuantity] = None


# Price Models
class ONDCPrice(BaseModel):
    """ONDC Price Model"""
    currency: Optional[str] = "INR"
    value: Optional[float] = None
    maximum_value: Optional[str] = None
    defaultCustomizationPrice: Optional[float] = None


# Provider Models
class ContactInfo(BaseModel):
    """Contact information model"""
    phone: Optional[str] = None
    email: Optional[str] = None


class Address(BaseModel):
    """Address model"""
    street: Optional[str] = None
    city: Optional[str] = None
    area_code: Optional[str] = None
    state: Optional[str] = None


class GPSLocation(BaseModel):
    """GPS location model"""
    type: Optional[str] = "Point"
    coordinates: Optional[List[float]] = None


class Circle(BaseModel):
    """Circle location model"""
    gps: Optional[str] = None
    radius: Optional[Dict[str, str]] = None


class LocationTime(BaseModel):
    """Location time model"""
    label: Optional[str] = None
    timestamp: Optional[str] = None
    days: Optional[str] = None
    schedule: Optional[Dict[str, Any]] = None
    range: Optional[Dict[str, str]] = None


class ONDCLocation(BaseModel):
    """ONDC Location Model"""
    id: Optional[str] = None
    descriptor: Optional[ONDCDescriptor] = None
    gps: Optional[GPSLocation] = None
    address: Optional[Address] = None
    circle: Optional[Circle] = None
    time: Optional[LocationTime] = None


class Category(BaseModel):
    """Category model"""
    id: Optional[str] = None
    descriptor: Optional[ONDCDescriptor] = None


class TagListItem(BaseModel):
    """Tag list item model"""
    code: Optional[str] = None
    value: Optional[str] = None


class ONDCTag(BaseModel):
    """ONDC Tag Model"""
    code: Optional[str] = None
    list: List[TagListItem] = Field(default_factory=list)


class Fulfillment(BaseModel):
    """Fulfillment model"""
    id: Optional[str] = None
    type: Optional[str] = None
    contact: Optional[ContactInfo] = None


class BlacklistReason(BaseModel):
    """Blacklist reasoning model"""
    type: str
    params: Dict[str, Any]


class DayTiming(BaseModel):
    """Day timing model"""
    day: int
    storeTiming: List[Dict[str, str]] = Field(default_factory=list)


# Provider Model
class ONDCProvider(BaseModel):
    """ONDC Provider Model"""
    id: Optional[str] = Field(None, alias="_id")
    local_id: Optional[str] = None
    descriptor: Optional[ONDCDescriptor] = None
    time: Optional[Dict[str, str]] = None
    ttl: Optional[str] = None
    locations: List[ONDCLocation] = Field(default_factory=list)
    categories: List[Category] = Field(default_factory=list)
    tags: List[ONDCTag] = Field(default_factory=list)
    fulfillments: List[Fulfillment] = Field(default_factory=list)
    bpp: Optional[PyObjectId] = None
    items: List[PyObjectId] = Field(default_factory=list)
    domain: Optional[str] = None
    domainName: Optional[str] = None
    subCategories: List[str] = Field(default_factory=list)
    offers: List[PyObjectId] = Field(default_factory=list)
    isDeleted: bool = False
    isBlacklisted: bool = False
    blacklistedReason: List[BlacklistReason] = Field(default_factory=list)
    timingTag: Optional[Dict[str, Any]] = None
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={ObjectId: str}
    )


# Statutory Requirements
class StatutoryRequirements(BaseModel):
    """Statutory requirements for packaged food"""
    manufacturer_or_packer_name: Optional[str] = None
    manufacturer_or_packer_address: Optional[str] = None
    common_or_generic_name_of_commodity: Optional[str] = None
    net_quantity_or_measure_of_commodity_in_pkg: Optional[str] = None
    month_year_of_manufacture_packing_import: Optional[str] = None


class ProviderMetadata(BaseModel):
    """Provider metadata for items"""
    id: Optional[PyObjectId] = None
    local_id: Optional[str] = None
    domain: Optional[str] = None
    descriptor: Optional[ONDCDescriptor] = None


# Item Model
class ONDCItem(BaseModel):
    """ONDC Item Model"""
    id: Optional[str] = Field(None, alias="_id")
    hash_id: Optional[str] = None
    itemId: Optional[str] = None
    parent_item_id: Optional[str] = None
    provider: Optional[PyObjectId] = None
    provider_metadata: Optional[ProviderMetadata] = None
    related_items_list: List[str] = Field(default_factory=list)
    descriptor: Optional[ONDCDescriptor] = None
    quantity: Optional[ONDCQuantity] = None
    price: Optional[ONDCPrice] = None
    category_id: Optional[str] = None
    fulfillment_id: Optional[str] = None
    location_id: Optional[str] = None
    
    # ONDC specific fields
    ondc_org_returnable: Optional[bool] = Field(None, alias="@ondc/org/returnable")
    ondc_org_return_window: Optional[str] = Field(None, alias="@ondc/org/return_window")
    ondc_org_cancellable: Optional[bool] = Field(None, alias="@ondc/org/cancellable")
    ondc_org_seller_pickup_return: Optional[bool] = Field(None, alias="@ondc/org/seller_pickup_return")
    ondc_org_time_to_ship: Optional[str] = Field(None, alias="@ondc/org/time_to_ship")
    ondc_org_available_on_cod: Optional[bool] = Field(None, alias="@ondc/org/available_on_cod")
    ondc_org_contact_details_consumer_care: Optional[str] = Field(None, alias="@ondc/org/contact_details_consumer_care")
    ondc_org_statutory_reqs_prepackaged_food: Optional[StatutoryRequirements] = Field(None, alias="@ondc/org/statutory_reqs_prepackaged_food")
    
    # Customization
    initial_custom_groups: List[PyObjectId] = Field(default_factory=list)
    custom_groups: List[PyObjectId] = Field(default_factory=list)
    customization_items: List[PyObjectId] = Field(default_factory=list)
    
    # Additional fields
    attributes: Dict[str, Any] = Field(default_factory=dict)
    tags: List[ONDCTag] = Field(default_factory=list)
    isDeleted: bool = False
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={ObjectId: str}
    )


# BPP Model
class ONDCContext(BaseModel):
    """ONDC Context Model"""
    domain: Optional[str] = None
    country: Optional[str] = None
    city: Optional[str] = None
    core_version: Optional[str] = None
    bpp_id: Optional[str] = None
    bpp_uri: Optional[str] = None
    transaction_id: Optional[str] = None
    message_id: Optional[str] = None
    timestamp: Optional[str] = None
    action: Optional[str] = None


class ONDCBPP(BaseModel):
    """ONDC BPP Model"""
    id: Optional[str] = Field(None, alias="_id")
    context: Optional[ONDCContext] = None
    message: Optional[Dict[str, Any]] = None
    providers: List[PyObjectId] = Field(default_factory=list)
    isDeleted: bool = False
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={ObjectId: str}
    )


# Custom Group Model
class ONDCCustomGroup(BaseModel):
    """ONDC Custom Group Model"""
    id: Optional[str] = Field(None, alias="_id")
    provider: Optional[PyObjectId] = None
    descriptor: Optional[ONDCDescriptor] = None
    config: Dict[str, Any] = Field(default_factory=dict)
    options: List[PyObjectId] = Field(default_factory=list)
    tags: List[ONDCTag] = Field(default_factory=list)
    isDeleted: bool = False
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={ObjectId: str}
    )


# Customization Model
class ONDCCustomization(BaseModel):
    """ONDC Customization Model"""
    id: Optional[str] = Field(None, alias="_id")
    provider: Optional[PyObjectId] = None
    descriptor: Optional[ONDCDescriptor] = None
    price: Optional[ONDCPrice] = None
    parent_custom_group: Optional[PyObjectId] = None
    child_custom_group: List[PyObjectId] = Field(default_factory=list)
    is_veg: Optional[bool] = None
    tags: List[ONDCTag] = Field(default_factory=list)
    isDeleted: bool = False
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={ObjectId: str}
    )


# Variant Group Model
class VariantAttribute(BaseModel):
    """Variant attribute model"""
    name: Optional[str] = None
    seq: Optional[str] = None


class ONDCVariantGroup(BaseModel):
    """ONDC Variant Group Model"""
    id: Optional[str] = Field(None, alias="_id")
    provider: Optional[PyObjectId] = None
    descriptor: Optional[ONDCDescriptor] = None
    attributes: List[VariantAttribute] = Field(default_factory=list)
    options: List[PyObjectId] = Field(default_factory=list)
    tags: List[ONDCTag] = Field(default_factory=list)
    isDeleted: bool = False
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={ObjectId: str}
    )


# Offer Model
class ONDCOffer(BaseModel):
    """ONDC Offer Model"""
    id: Optional[str] = Field(None, alias="_id")
    provider_id: Optional[PyObjectId] = None
    descriptor: Optional[ONDCDescriptor] = None
    item_ids: List[PyObjectId] = Field(default_factory=list)
    tags: List[ONDCTag] = Field(default_factory=list)
    isDeleted: bool = False
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={ObjectId: str}
    )


# Search Dump Model
class ONDCSearchDump(BaseModel):
    """ONDC Search Dump Model"""
    id: Optional[str] = Field(None, alias="_id")
    timestamp: Optional[str] = None
    transaction_id: Optional[str] = None
    message_id: Optional[str] = None
    provider_id: Optional[str] = None
    provider_name: Optional[str] = None
    city_code: Optional[str] = None
    domain: Optional[str] = None
    payload: Optional[Dict[str, Any]] = None
    isDeleted: bool = False
    createdAt: Optional[datetime] = None
    updatedAt: Optional[datetime] = None

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
        json_encoders={ObjectId: str}
    )


# Search Response Models
class ItemSearchResult(BaseModel):
    """Search result for items"""
    item: ONDCItem
    provider: Optional[ONDCProvider] = None
    score: Optional[float] = None
    relevance: Optional[float] = None


class ProviderSearchResult(BaseModel):
    """Search result for providers"""
    provider: ONDCProvider
    item_count: Optional[int] = None
    available_categories: List[str] = Field(default_factory=list)


class CatalogSearchResult(BaseModel):
    """Combined catalog search result"""
    items: List[ItemSearchResult] = Field(default_factory=list)
    providers: List[ProviderSearchResult] = Field(default_factory=list)
    total_items: int = 0
    total_providers: int = 0
    query: Optional[str] = None
    filters: Dict[str, Any] = Field(default_factory=dict)
    execution_time_ms: Optional[float] = None


# Utility functions for model conversion
def mongodb_doc_to_item(doc: Dict[str, Any]) -> ONDCItem:
    """Convert MongoDB document to ONDCItem"""
    # Create a copy to avoid modifying the original
    doc_copy = doc.copy()
    
    # Convert _id to string
    if "_id" in doc_copy:
        doc_copy["_id"] = str(doc_copy["_id"])
    
    # Handle ObjectId fields
    if "provider" in doc_copy and doc_copy["provider"]:
        doc_copy["provider"] = str(doc_copy["provider"])
    
    # Handle arrays of ObjectIds
    for field in ["initial_custom_groups", "custom_groups", "customization_items"]:
        if field in doc_copy and doc_copy[field]:
            doc_copy[field] = [str(oid) for oid in doc_copy[field]]
    
    return ONDCItem(**doc_copy)


def mongodb_doc_to_provider(doc: Dict[str, Any]) -> ONDCProvider:
    """Convert MongoDB document to ONDCProvider"""
    # Create a copy to avoid modifying the original
    doc_copy = doc.copy()
    
    # Convert _id to string
    if "_id" in doc_copy:
        doc_copy["_id"] = str(doc_copy["_id"])
    
    # Handle ObjectId fields
    if "bpp" in doc_copy and doc_copy["bpp"]:
        doc_copy["bpp"] = str(doc_copy["bpp"])
    
    # Handle arrays of ObjectIds
    for field in ["items", "offers"]:
        if field in doc_copy and doc_copy[field]:
            doc_copy[field] = [str(oid) for oid in doc_copy[field]]
    
    return ONDCProvider(**doc_copy)


def item_to_search_format(item: ONDCItem, provider: Optional[ONDCProvider] = None, original_doc: Dict[str, Any] = None) -> Dict[str, Any]:
    """Convert item to search-friendly format with complete data preservation"""
    import json
    
    # Extract key fields for search and display (keep existing logic)
    search_data = {
        "id": item.itemId or item.id,
        "name": item.descriptor.name if item.descriptor else "",
        "description": item.descriptor.long_desc if item.descriptor else "",
        "short_description": item.descriptor.short_desc if item.descriptor else "",
        "price": item.price.value if item.price else 0.0,
        "currency": item.price.currency if item.price else "INR",
        "category": item.category_id or "",
        "brand": provider.descriptor.name if provider and provider.descriptor else "",
        "images": item.descriptor.images if item.descriptor else [],
        "seller_id": str(item.provider) if item.provider else "",
        "available": item.quantity and item.quantity.available and int(item.quantity.available.count or "0") > 0,
        "stock_quantity": int(item.quantity.available.count or "0") if item.quantity and item.quantity.available else 0,
        "attributes": item.attributes or {},
        "returnable": item.ondc_org_returnable,
        "cod_available": item.ondc_org_available_on_cod,
        "return_window": item.ondc_org_return_window,
        "created_at": item.createdAt.isoformat() if item.createdAt else None,
        "updated_at": item.updatedAt.isoformat() if item.updatedAt else None
    }
    
    # Add provider data if available
    if provider:
        search_data["provider_data"] = provider.dict(exclude_none=True)
    
    # IMPORTANT: Store complete original MongoDB document
    if original_doc:
        # Convert ObjectId and other non-serializable types to string
        search_data["_original_doc"] = json.loads(json.dumps(original_doc, default=str))
    
    # Store complete ONDC item data
    search_data["_ondc_item"] = item.dict(exclude_none=True, by_alias=True)
    
    return search_data