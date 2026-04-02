# In scrapper/selector.py
import json
from typing import List
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import ChatPromptTemplate
from langchain.output_parsers import PydanticOutputParser

# Import models from both agents
from pro_search.models import Product  # From your existing agent
from scrapper.models import BestProduct    # From the file above

class ProductSelector:
    """Uses an LLM to select the single best product from a list of candidates."""
    
    def __init__(self, api_key: str):
        self.llm = ChatGoogleGenerativeAI(
            model="gemini-2.0-flash",
            google_api_key=api_key,
            temperature=0.1  # Low temp for decisive, repeatable choices
        )
        
        # Setup Pydantic parser to force the LLM output
        self.parser = PydanticOutputParser(pydantic_object=BestProduct)

        self.prompt = ChatPromptTemplate.from_messages([
            ("system", """You are an expert e-commerce analyst. Your job is to select the
            SINGLE BEST product from a provided list of top candidates for a user's search query.
            
            You will be given the original ranked data (title, price, rating) and
            newly "scraped" data (stock, delivery info).
            
            Your decision MUST be based on this hierarchy:
            1.  **Availability:** Must be "In Stock" or similar. Reject any "Out of Stock" or "Error" items.
            2.  **Relevance:** How perfectly does the title match the keyword?
            3.  **Value:** The best combination of price, rating, and review count.
            4.  **Delivery:** Faster or "Free delivery" is a bonus.

            Provide a `final_score` out of 10.
            List 2-3 `key_strengths` (e.g., "Best price", "Highest rating", "In stock").
            Write a brief `decision_reasoning`.

            You must provide your final choice in the exact JSON format requested.
            {format_instructions}"""),
            
            ("human", """Search Keyword: "{keyword}"
            
            Here are the top products to choose from. Analyze them and pick the single best one.
            
            Product Candidates:
            {product_data_json}
            
            Select the single best product.""")
        ])

        self.chain = self.prompt | self.llm | self.parser

    def select_best_product(self, keyword: str, ranked_products: List[Product], detailed_data: List[dict]) -> BestProduct:
        """
        Uses an LLM to select the single best product from a list.
        
        Args:
            keyword: The search keyword.
            ranked_products: The list of top products from the out/*.json file.
            detailed_data: The list of freshly scraped details for each product.
        """
        
        # Combine the original ranked data with the new detailed data
        combined_data = []
        for product, details in zip(ranked_products, detailed_data):
            # We use .model_dump() to get a clean dictionary
            combined_data.append({
                "original_data": product.model_dump(),
                "detailed_data": details
            })

        try:
            # Invoke the LLM chain
            best_product_result = self.chain.invoke({
                "keyword": keyword,
                "product_data_json": json.dumps(combined_data, indent=2),
                "format_instructions": self.parser.get_format_instructions()
            })
            
            # Add missing fields that the LLM doesn't know about
            # The LLM will have picked one product, we need to find which one
            for p, d in zip(ranked_products, detailed_data):
                if p.title == best_product_result.title:
                    best_product_result.product_url = p.url
                    best_product_result.platform = p.platform.value
                    best_product_result.add_to_cart_url = d.get("add_to_cart_url")
                    break
                    
            return best_product_result
            
        except Exception as e:
            print(f" Error during AI selection for '{keyword}': {e}")
            return None