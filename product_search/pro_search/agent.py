import os
import requests
import re
from typing import List, Dict, Any
from concurrent.futures import ThreadPoolExecutor, as_completed
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.prompts import ChatPromptTemplate
from langchain.tools import tool
from .models import Product, Platform, SearchResult, RankedSearchResult
from .ranking import GeminiRanker

class ProductSearchAgent:
    """LangChain-based agent for multi-platform product search"""
    # In pro_search/agent.py, inside the ProductSearchAgent class...

    def _get_product_details(self, product_url: str, platform: Platform) -> dict:
        """
        Fetches detailed data for a single product using its URL or ASIN.
        
        NOTE: This function assumes the RapidAPI provider has a "product-details" 
        endpoint. You MUST check your RapidAPI docs and update the 'url' and 
        'params' if they are different.
        """
        headers = {
            "X-RapidAPI-Key": self.rapidapi_key
            # "X-RapidAPI-Key": self.rapidapi_key
        }
        
        try:
            if platform == Platform.AMAZON:
                # 1. Extract ASIN from URL (e.g., /dp/B08X.../)
                asin_match = re.search(r"/dp/([A-Z0-9]{10})", product_url)
                if not asin_match:
                    print(f" ⚠️  Could not extract ASIN from URL: {product_url}")
                    return {"stock_status": "ASIN Error", "delivery_info": "Unknown"}
                
                asin = asin_match.group(1)

                # 2. Set up API call for Amazon Product Details
                # !!! WARNING: You must check your RapidAPI docs for the correct endpoint !!!
                # url = "https://real-time-amazon-data.p.rapidapi.com/product-details"
                # host = "real-time-amazon-data.p.rapidapi.com" # [cite: 91]
                # params = {"asin": asin, "country": "IN"}
                url = f"https://{self.amazon_api_host}/product-details"
                headers["X-RapidAPI-Host"] = self.amazon_api_host # Use variable
                params = {"asin": asin, "country": "IN"}
                
                headers["X-RapidAPI-Host"] = self.amazon_api_host

                response = requests.get(url, headers=headers, params=params, timeout=10)

                if response.status_code == 200:
                    data = response.json().get("data", {})
                    # 3. Parse details (you MUST adjust these keys based on API response)
                    return {
                        "stock_status": data.get("product_availability", "In Stock"),
                        "delivery_info": data.get("delivery_info", "Delivery info not found"),
                        "add_to_cart_url": data.get("add_to_cart_url", f"https://www.amazon.in/gp/aws/cart/add.html?ASIN.1={asin}")
                    }
                else:
                    return {"stock_status": f"API Error {response.status_code}", "delivery_info": "Unknown"}

            elif platform == Platform.FLIPKART:
                # !!! WARNING: Flipkart APIs are difficult. This is a best guess. !!!
                # You may need to extract a 'product_id' from the URL instead.
                # url = "https://flipkart-scraper-api.p.rapidapi.com/product/detail"
                # host = "flipkart-scraper-api.p.rapidapi.com" # [cite: 139]
                # params = {"url": product_url} # Assuming it can take a URL
                url = f"https://{self.flipkart_api_host}/product/detail"
                headers["X-RapidAPI-Host"] = self.flipkart_api_host # Use variable
                params = {"url": product_url}

                headers["X-RapidAPI-Host"] = self.flipkart_api_host

                # ... (Similar requests.get()... logic as Amazon) ...
                
                # Placeholder:
                return {"stock_status": "In Stock", "delivery_info": "Usually ships in 2 days", "add_to_cart_url": None}

        except Exception as e:
            print(f" ❌  Error fetching details for {product_url}: {e}")
            return {"stock_status": "Fetch Error", "delivery_info": "Unknown", "add_to_cart_url": None}
    def __init__(self, rapidapi_key: str, gemini_api_key: str, amazon_api_host: str, flipkart_api_host: str, enable_ai_ranking: bool = True):
        self.rapidapi_key = rapidapi_key
        self.gemini_api_key = gemini_api_key
        self.ranker = GeminiRanker(gemini_api_key, enable_ai_ranking=enable_ai_ranking)
        
        # --- MODIFICATION START ---
        # Store the hosts
        self.amazon_api_host = amazon_api_host
        self.flipkart_api_host = flipkart_api_host

        # Build URLs dynamically from the hosts
        self.amazon_api_url = f"https://{amazon_api_host}/search"
        self.flipkart_api_url = f"https://{flipkart_api_host}/product/search"
        # --- MODIFICATION END ---

        # Initialize LangChain agent
        self.agent_executor = self._create_agent()

    # ... (Keep _create_agent, search_amazon tool, search_flipkart tool, _search_platform) ...
    
    def _create_agent(self) -> AgentExecutor:
        """Create LangChain agent with search tools"""
        
        # Define tools for the agent
        @tool
        def search_amazon(query: str) -> str:
            """Search Amazon for products matching the query. Returns product information."""
            products = self._search_platform(query, Platform.AMAZON)
            return f"Found {len(products)} products on Amazon"
        
        @tool
        def search_flipkart(query: str) -> str:
            """Search Flipkart for products matching the query. Returns product information."""
            products = self._search_platform(query, Platform.FLIPKART)
            return f"Found {len(products)} products on Flipkart"
        
        tools = [search_amazon, search_flipkart]
        
        # Create LLM
        llm = ChatGoogleGenerativeAI(
            model="gemini-2.0-flash",
            google_api_key=self.gemini_api_key,
            temperature=0
        )
        
        # Create prompt
        prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a product search assistant. Your job is to:
1. Search both Amazon and Flipkart for the given product keywords
2. Collect results from both platforms
3. Report the total number of products found

Be concise and efficient."""),
            ("human", "{input}"),
            ("placeholder", "{agent_scratchpad}")
        ])
        
        # Create agent
        agent = create_tool_calling_agent(llm, tools, prompt)
        
        return AgentExecutor(
            agent=agent,
            tools=tools,
            verbose=True,
            handle_parsing_errors=True
        )
    
    def _search_platform(self, keyword: str, platform: Platform, max_results: int = 20) -> List[Product]:
        """
        Search a specific platform via RapidAPI
        
        Args:
            keyword: Search query
            platform: Amazon or Flipkart
            max_results: Maximum products to return
            
        Returns:
            List of Product objects
        """
        try:
            if platform == Platform.AMAZON:
                return self._search_amazon(keyword, max_results)
            else:
                return self._search_flipkart(keyword, max_results)
        except Exception as e:
            print(f"❌ Error searching {platform.value}: {e}")
            return []
    
    def _search_amazon(self, keyword: str, max_results: int) -> List[Product]:
        """Search Amazon via RapidAPI"""
        
        headers = {
            "X-RapidAPI-Key": self.rapidapi_key,
            "X-RapidAPI-Host": self.amazon_api_host  # Use variable
        }
        
        params = {
            "query": keyword,
            "page": "1",
            "country": "IN",  # India
            "sort_by": "RELEVANCE"
        }
        
        try:
            response = requests.get(
                self.amazon_api_url,
                headers=headers,
                params=params,
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json()
                products = []
                
                # Parse Amazon response (adjust based on actual API response)
                items = data.get("data", {}).get("products", [])[:max_results]
                
                for item in items:
                    try:
                        products.append(Product(
                            title=item.get("product_title", ""),
                            price=float(item.get("product_price", "0").replace("₹", "").replace(",", "")),
                            rating=float(item.get("product_star_rating", 0)),
                            reviews_count=int(item.get("product_num_ratings", 0)),
                            url=item.get("product_url", ""),
                            image_url=item.get("product_photo", ""),
                            platform=Platform.AMAZON,
                            keyword=keyword,
                            discount=item.get("product_original_price"),
                            availability=item.get("product_availability")
                        ))
                    except Exception as e:
                        print(f"⚠️  Skipping product due to parsing error: {e}")
                        continue
                
                return products
            else:
                print(f"❌ Amazon API error: {response.status_code}")
                return []
                
        except Exception as e:
            print(f"❌ Amazon request failed: {e}")
            return []
    
    def _search_flipkart(self, keyword: str, max_results: int) -> List[Product]:
        """Search Flipkart via RapidAPI"""
        
        headers = {
            # "X-RapidAPI-Key": self.rapidapi_key,
            # # "X-RapidAPI-Host": "flipkart-scraper-api.p.rapidapi.com"
            # "X-RapidAPI-Host": "flipkart-apis.p.rapidapi.com"
            "X-RapidAPI-Key": self.rapidapi_key,
            "X-RapidAPI-Host": self.flipkart_api_host  # Use variable
        }
        
        params = {
            "q": keyword,
            "page": "1"
        }
        
        try:
            response = requests.get(
                self.flipkart_api_url,
                headers=headers,
                params=params,
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json()
                products = []
                
                # Parse Flipkart response (adjust based on actual API response)
                items = data.get("products", [])[:max_results]
                
                for item in items:
                    try:
                        products.append(Product(
                            title=item.get("name", ""),
                            price=float(item.get("price", "0").replace("₹", "").replace(",", "")),
                            rating=float(item.get("rating", 0)),
                            reviews_count=int(item.get("reviews", 0)),
                            url=item.get("link", ""),
                            image_url=item.get("image", ""),
                            platform=Platform.FLIPKART,
                            keyword=keyword,
                            discount=item.get("discount")
                        ))
                    except Exception as e:
                        print(f"⚠️  Skipping product due to parsing error: {e}")
                        continue
                
                return products
            else:
                print(f"❌ Flipkart API error: {response.status_code}")
                return []
                
        except Exception as e:
            print(f"❌ Flipkart request failed: {e}")
            return []
    
    def search_all_platforms(self, keyword: str, products_per_platform: int = 20) -> SearchResult:
        """
        Search all platforms in parallel for a single keyword
        
        Args:
            keyword: Search query
            products_per_platform: Max products per platform
            
        Returns:
            SearchResult with all products found
        """
        print(f"\n🔍 Searching for: '{keyword}'")
        
        all_products = []
        
        # Parallel search across platforms
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {
                executor.submit(self._search_platform, keyword, Platform.AMAZON, products_per_platform): Platform.AMAZON,
                executor.submit(self._search_platform, keyword, Platform.FLIPKART, products_per_platform): Platform.FLIPKART
            }
            
            for future in as_completed(futures):
                platform = futures[future]
                try:
                    products = future.result()
                    all_products.extend(products)
                    print(f"✅ {platform.value.capitalize()}: Found {len(products)} products")
                except Exception as e:
                    print(f"❌ {platform.value.capitalize()}: Failed - {e}")
        
        return SearchResult(
            keyword=keyword,
            products=all_products,
            total_found=len(all_products),
            platforms_searched=[Platform.AMAZON, Platform.FLIPKART]
        )
    
    def search_and_rank(self, keywords: List[str], top_n: int = 20) -> Dict[str, RankedSearchResult]:
        """
        Main method: Search multiple keywords and rank results with LLM
        
        Args:
            keywords: List of search keywords
            top_n: Number of top products to return per keyword
            
        Returns:
            Dictionary mapping keywords to their ranked results
        """
        results = {}
        
        for keyword in keywords:
            # Step 1: Search all platforms
            search_result = self.search_all_platforms(keyword)
            
            if not search_result.products:
                print(f"⚠️  No products found for '{keyword}'")
                results[keyword] = RankedSearchResult(
                    keyword=keyword,
                    ranked_products=[],
                    total_evaluated=0
                )
                continue
            
            # Step 2: Rank with LLM
            print(f"\n🤖 Ranking {len(search_result.products)} products with Gemini AI...")
            ranked_products = self.ranker.get_top_n(
                search_result.products,
                keyword,
                n=top_n
            )
            
            results[keyword] = RankedSearchResult(
                keyword=keyword,
                ranked_products=ranked_products,
                total_evaluated=len(search_result.products)
            )
            
            print(f"✅ Top {len(ranked_products)} products ranked for '{keyword}'")
        
        return results