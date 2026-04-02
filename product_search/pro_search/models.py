from pydantic import BaseModel, Field
from typing import List, Optional
from enum import Enum


class Platform(str, Enum):
    AMAZON = "amazon"
    FLIPKART = "flipkart"


class Product(BaseModel):
    """Product model for search results"""
    title: str
    price: float
    rating: Optional[float] = None
    reviews_count: Optional[int] = None
    url: str
    image_url: Optional[str] = None
    platform: Platform
    keyword: str  # Which keyword led to this product
    
    # Additional fields that might come from API
    discount: Optional[str] = None
    availability: Optional[str] = None
    description: Optional[str] = None


class RankedProduct(BaseModel):
    """Product with AI-generated ranking score"""
    product: Product
    relevance_score: float = Field(ge=0, le=10, description="LLM-generated relevance score")
    reasoning: str = Field(description="LLM explanation for the score")
    rank: Optional[int] = None


class SearchResult(BaseModel):
    """Complete search result for a keyword"""
    keyword: str
    products: List[Product]
    total_found: int
    platforms_searched: List[Platform]


class RankedSearchResult(BaseModel):
    """Final ranked results for a keyword"""
    keyword: str
    ranked_products: List[RankedProduct]
    total_evaluated: int