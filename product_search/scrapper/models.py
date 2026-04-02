# In scrapper/models.py
from pydantic import BaseModel, Field
from typing import List, Optional

class BestProduct(BaseModel):
    """Model for the single best product selected by the AI."""
    keyword: str
    title: str
    price: float
    rating: float
    reviews_count: int = 0
    image_url: Optional[str] = None
    platform: str
    product_url: str
    add_to_cart_url: Optional[str] = None
    final_score: float = Field(ge=0, le=10, description="Overall score based on all factors")
    stock_status: str
    delivery_info: str = "Standard delivery"
    key_strengths: List[str] = Field(description="List of 2-3 key selling points")
    decision_reasoning: str = Field(description="Why this product was chosen as the best.")

class FinalOutput(BaseModel):
    """The root object for the final JSON file."""
    best_products: List[BestProduct]