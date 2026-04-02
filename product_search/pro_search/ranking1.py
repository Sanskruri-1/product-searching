import os
import json
from typing import List
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import ChatPromptTemplate
from langchain.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field
from .models import Product, RankedProduct


class ProductScore(BaseModel):
    """Schema for LLM scoring output"""
    title: str
    relevance_score: float = Field(ge=0, le=10)
    reasoning: str


class BatchProductScores(BaseModel):
    """Schema for batch scoring"""
    scores: List[ProductScore]


class GeminiRanker:
    """LLM-based product ranking using Gemini"""
    
    def __init__(self, api_key: str, model: str = "gemini-2.0-flash-exp"):
        self.llm = ChatGoogleGenerativeAI(
            model=model,
            google_api_key=api_key,
            temperature=0.3,  # Lower for more consistent scoring
        )
        
        # Setup output parser
        self.parser = PydanticOutputParser(pydantic_object=BatchProductScores)
        
        # Create ranking prompt
        self.ranking_prompt = ChatPromptTemplate.from_messages([
            ("system", """You are an expert e-commerce product analyst. Your task is to evaluate products based on their relevance to the user's search query.

Scoring Criteria (0-10):
- 10: Perfect match - exact product type, great specs, good price, high ratings
- 7-9: Very relevant - matches intent, good quality indicators
- 4-6: Somewhat relevant - partial match or missing key features
- 1-3: Barely relevant - tangential match
- 0: Not relevant

Consider:
1. Title relevance to search query
2. Price reasonableness
3. Ratings and review count
4. Product quality indicators
5. Platform reputation (Amazon vs Flipkart)

{format_instructions}"""),
            ("human", """Search Query: "{keyword}"
Budget Consideration: Total budget is ₹{total_budget}, approximately ₹{budget_per_item} per item.
Products to evaluate:
{products_json}

Provide relevance scores and brief reasoning for each product.""")
        ])
    
    def rank_products(self, products: List[Product], keyword: str, batch_size: int = 10) -> List[RankedProduct]:
        """
        Rank products using LLM in batches
        
        Args:
            products: List of products to rank
            keyword: Original search keyword
            batch_size: Number of products to process at once
            
        Returns:
            List of ranked products sorted by score
        """
        ranked_products = []
        
        # Process in batches to avoid token limits
        for i in range(0, len(products), batch_size):
            batch = products[i:i+batch_size]
            batch_ranked = self._rank_batch(batch, keyword)
            ranked_products.extend(batch_ranked)
        
        # Sort by relevance score (descending)
        ranked_products.sort(key=lambda x: x.relevance_score, reverse=True)
        
        # Assign final ranks
        for idx, rp in enumerate(ranked_products, 1):
            rp.rank = idx
        
        return ranked_products
    
    def _rank_batch(self, products: List[Product], keyword: str) -> List[RankedProduct]:
        """Rank a single batch of products"""
        
        # Prepare products for LLM
        products_data = []
        for p in products:
            products_data.append({
                "title": p.title,
                "price": f"₹{p.price}",
                "rating": p.rating or "N/A",
                "reviews": p.reviews_count or 0,
                "platform": p.platform.value,
            })
        
        # Create chain
        chain = self.ranking_prompt | self.llm
        
        # Invoke LLM
        try:
            response = chain.invoke({
                "keyword": keyword,
                "products_json": json.dumps(products_data, indent=2),
                "format_instructions": self.parser.get_format_instructions()
            })
            
            # Parse response
            content = response.content
            
            # Extract JSON from markdown if present
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            
            parsed = json.loads(content)
            scores_data = BatchProductScores(**parsed)
            
            # Map scores back to products
            ranked = []
            for product, score_data in zip(products, scores_data.scores):
                ranked.append(RankedProduct(
                    product=product,
                    relevance_score=score_data.relevance_score,
                    reasoning=score_data.reasoning
                ))
            
            return ranked
            
        except Exception as e:
            print(f"⚠️  Error in LLM ranking: {e}")
            # Fallback: assign neutral scores
            return [
                RankedProduct(
                    product=p,
                    relevance_score=5.0,
                    reasoning="Error in LLM ranking, neutral score assigned"
                )
                for p in products
            ]
    
    def get_top_n(self, products: List[Product], keyword: str, n: int = 20) -> List[RankedProduct]:
        """
        Get top N products after ranking
        
        Args:
            products: All products to consider
            keyword: Search keyword
            n: Number of top products to return
            
        Returns:
            Top N ranked products
        """
        all_ranked = self.rank_products(products, keyword)
        return all_ranked[:n]