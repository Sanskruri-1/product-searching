from pydantic import BaseModel
from typing import List, Optional
from enum import Enum

class CartStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    PARTIAL = "partial"

class ProductCartResult(BaseModel):
    keyword: str
    title: str
    product_url: str
    platform: str
    cart_status: CartStatus
    message: str
    screenshot_path: Optional[str] = None

class AutoCartResult(BaseModel):
    total_products: int
    successful: int
    failed: int
    results: List[ProductCartResult]
    overall_status: CartStatus
    session_id: str