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
    
    def __init__(self, api_key: str, model: str = "gemini-2.0-flash", enable_ai_ranking: bool = True):
        self.enable_ai_ranking = enable_ai_ranking
        self.llm = ChatGoogleGenerativeAI(
            model=model,
            google_api_key=api_key,
            temperature=0.3,
        ) if enable_ai_ranking else None
        
        self.parser = PydanticOutputParser(pydantic_object=BatchProductScores)
        
        self.ranking_prompt = ChatPromptTemplate.from_messages([
            ("system", """You are an expert e-commerce product analyst. Your task is to evaluate products based on their relevance to the user's search query and budget constraints.

Scoring Criteria (0-10):
- 10: Perfect match - exact product type, great specs, excellent price-to-value ratio, high ratings
- 7-9: Very relevant - matches intent, good quality indicators, reasonable price
- 4-6: Somewhat relevant - partial match or acceptable features
- 1-3: Barely relevant - tangential match or poor value
- 0: Not relevant

IMPORTANT: Consider the suggested budget per item (₹{budget_per_item}). Products significantly over this amount should receive lower scores unless they offer exceptional value.

Consider:
1. Title relevance to search query (40% weight)
2. Price-to-value ratio relative to budget (30% weight)
3. Ratings and review count (20% weight)
4. Product quality indicators (10% weight)

{format_instructions}"""),
            ("human", """Search Query: "{keyword}"
Budget Context: Total budget is ₹{total_budget}, approximately ₹{budget_per_item} per item for {num_keywords} items.

Products to evaluate:
{products_json}

Provide relevance scores and brief reasoning for each product. Prioritize products that offer the best value within the suggested budget range.""")
        ])
    
    def rank_products(self, products: List[Product], keyword: str, total_budget: float = None, num_keywords: int = 3, batch_size: int = 10) -> List[RankedProduct]:
        """
        Rank products using LLM in batches with budget awareness (or fallback to rule-based)

        Args:
            products: List of products to rank
            keyword: Original search keyword
            total_budget: User's total budget
            num_keywords: Number of keywords being searched (for budget division)
            batch_size: Number of products to process at once

        Returns:
            List of ranked products sorted by score
        """
        ranked_products = []

        # Calculate approximate budget per item
        budget_per_item = (total_budget / num_keywords) if total_budget else None

        # Filter products by budget BEFORE ranking (keep some buffer)
        if budget_per_item:
            # Keep products up to 150% of budget per item (allows some flexibility)
            max_price = budget_per_item * 1.5
            products = [p for p in products if p.price <= max_price]
            print(f"  📊 Filtered to {len(products)} products under ₹{max_price:.2f}")

        if not products:
            print(f"  ⚠️ No products found within budget range for '{keyword}'")
            return []

        # Use rule-based ranking if AI is disabled
        if not self.enable_ai_ranking:
            print(f"  🔧 Using rule-based ranking (AI disabled)")
            return self._rule_based_ranking(products, keyword, budget_per_item)

        # Process in batches with AI
        for i in range(0, len(products), batch_size):
            batch = products[i:i+batch_size]
            batch_ranked = self._rank_batch(batch, keyword, total_budget, budget_per_item, num_keywords)
            ranked_products.extend(batch_ranked)

        # Sort by relevance score (descending)
        ranked_products.sort(key=lambda x: x.relevance_score, reverse=True)

        # Assign final ranks
        for idx, rp in enumerate(ranked_products, 1):
            rp.rank = idx

        return ranked_products

    def _rule_based_ranking(self, products: List[Product], keyword: str, budget_per_item: float = None) -> List[RankedProduct]:
        """Fast rule-based ranking without AI API calls"""
        ranked = []
        keyword_lower = keyword.lower()

        for p in products:
            title_lower = p.title.lower()

            # Title relevance (0-4 points)
            title_score = 0
            keyword_words = set(keyword_lower.split())
            title_words = set(title_lower.split())
            matching_words = keyword_words.intersection(title_words)
            title_score = min(4, len(matching_words) * 1.5)

            # Price score (0-3 points)
            if budget_per_item:
                if p.price <= budget_per_item:
                    price_score = 3  # Within budget
                elif p.price <= budget_per_item * 1.2:
                    price_score = 2  # Slightly over
                else:
                    price_score = 1  # Over budget
            else:
                price_score = 2.5

            # Rating score (0-2 points)
            rating_score = ((p.rating or 3) / 5) * 2

            # Reviews count bonus (0-1 point)
            reviews_score = min(1, (p.reviews_count or 0) / 1000)

            total_score = title_score + price_score + rating_score + reviews_score

            ranked.append(RankedProduct(
                product=p,
                relevance_score=min(10, total_score),
                reasoning=f"Rule-based: title={title_score:.1f}, price={price_score:.1f}, rating={rating_score:.1f}"
            ))

        # Sort by score
        ranked.sort(key=lambda x: x.relevance_score, reverse=True)

        # Assign ranks
        for idx, rp in enumerate(ranked, 1):
            rp.rank = idx

        return ranked
    
    def _rank_batch(self, products: List[Product], keyword: str, total_budget: float = None, budget_per_item: float = None, num_keywords: int = 3) -> List[RankedProduct]:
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
        
        chain = self.ranking_prompt | self.llm
        
        try:
            response = chain.invoke({
                "keyword": keyword,
                "total_budget": f"₹{total_budget:.2f}" if total_budget else "Not specified",
                "budget_per_item": f"₹{budget_per_item:.2f}" if budget_per_item else "Not specified",
                "num_keywords": num_keywords,
                "products_json": json.dumps(products_data, indent=2),
                "format_instructions": self.parser.get_format_instructions()
            })
            
            content = response.content
            
            # Extract JSON from markdown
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
            print(f"⚠️ Error in LLM ranking: {e}")
            # Fallback: score based on price-rating ratio
            ranked = []
            for p in products:
                # Simple fallback scoring
                price_score = 5.0 if budget_per_item is None else max(0, 10 - (p.price / budget_per_item) * 5)
                rating_score = (p.rating or 3) * 2  # Convert 5-star to 10-point scale
                fallback_score = (price_score + rating_score) / 2
                
                ranked.append(RankedProduct(
                    product=p,
                    relevance_score=min(10, fallback_score),
                    reasoning="Fallback scoring due to ranking error"
                ))
            return ranked
    
    def get_top_n(self, products: List[Product], keyword: str, total_budget: float = None, num_keywords: int = 3, n: int = 20) -> List[RankedProduct]:
        """
        Get top N products after ranking with budget awareness
        
        Args:
            products: All products to consider
            keyword: Search keyword
            total_budget: User's total budget
            num_keywords: Number of keywords (for budget division)
            n: Number of top products to return
            
        Returns:
            Top N ranked products
        """
        all_ranked = self.rank_products(products, keyword, total_budget, num_keywords)
        return all_ranked[:n]