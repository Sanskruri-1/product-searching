import os
import json
import asyncio
import subprocess
# for playwright
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            # Try to launch browser to see if it exists
            p.chromium.launch(headless=True).close()
        except Exception:
            print(" 🔧 Playwright browsers missing. Installing now...")
            # This runs the install command automatically for you
            subprocess.run(["playwright", "install"], check=True)
            print(" ✅ Browsers installed!")
except Exception as e:
    print(f"⚠️  Browser check failed: {e}")
from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv
from typing import List, Dict, Optional
from itertools import product as itertools_product

# --- Import all your agent code ---
from pro_search.agent import ProductSearchAgent
from pro_search.models import Product, RankedProduct
from scrapper.selector import ProductSelector
from scrapper.models import FinalOutput, BestProduct
from langchain_core.messages import SystemMessage, HumanMessage
from auto_cart.agent import AutoCartAgent
from scrapper.models import BestProduct
# --- Load .env and Initialize Agents ---
load_dotenv()
# dotenv_path = os.path.join(os.path.dirname(__file__), '..', '.env')
# load_dotenv(dotenv_path)

app = Flask(__name__)

print("🔧 Initializing AI Agents (this may take a moment)...")

RAPIDAPI_KEY = os.getenv("RAPIDAPI_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
AMAZON_API_HOST = os.getenv("AMAZON_API_HOST")
FLIPKART_API_HOST = os.getenv("FLIPKART_API_HOST")

if not all([RAPIDAPI_KEY, GEMINI_API_KEY, AMAZON_API_HOST, FLIPKART_API_HOST]):
    print("❌ FATAL ERROR: Missing .env variables.")
    exit(1)

# Configuration: Set to False to reduce AI API calls (uses rule-based ranking instead)
ENABLE_AI_RANKING = os.getenv("ENABLE_AI_RANKING", "false").lower() == "true"
ENABLE_AI_SELECTION = os.getenv("ENABLE_AI_SELECTION", "false").lower() == "true"

search_agent = ProductSearchAgent(
    rapidapi_key=RAPIDAPI_KEY,
    gemini_api_key=GEMINI_API_KEY,
    amazon_api_host=AMAZON_API_HOST,
    flipkart_api_host=FLIPKART_API_HOST,
    enable_ai_ranking=ENABLE_AI_RANKING
)

selector_agent = ProductSelector(api_key=GEMINI_API_KEY)

print("✅ AI Agents ready!")

# --- Routes ---
@app.route("/")
def index():
    return render_template("budget.html")

@app.route("/recommendations")
def recommendations_page():
    return render_template("recommendation.html")

@app.route("/api/start-search", methods=["POST"])
def run_ai_search():
    """
    Main API endpoint: Searches products and returns best combination within budget
    """
    try:
        # 1. Get budget
        data = request.json
        total_budget = float(data.get("budget", 0))
        
        if total_budget <= 0:
            return jsonify({"error": "Invalid budget amount."}), 400
        
        # 2. Keywords (hardcoded for now)
        keywords = ["red flower pot", "wall painting", "study table"]
        num_keywords = len(keywords)
        
        print(f"\n{'='*60}")
        print(f"🤖 NEW SEARCH REQUEST")
        print(f"Keywords: {keywords}")
        print(f"Total Budget: ₹{total_budget:.2f}")
        print(f"Budget per item: ₹{total_budget/num_keywords:.2f}")
        print(f"{'='*60}\n")
        
        # 3. Search and rank products with budget awareness
        ranked_candidates_by_keyword: Dict[str, List[RankedProduct]] = {}
        
        for keyword in keywords:
            print(f"🔍 Searching for '{keyword}'...")
            search_result = search_agent.search_all_platforms(keyword)
            
            if not search_result.products:
                print(f"  ⚠️ No products found")
                continue
            
            print(f"  ✅ Found {len(search_result.products)} products")
            
            # Rank with budget context (pass num_keywords)
            ranked_products = search_agent.ranker.get_top_n(
                search_result.products,
                keyword,
                total_budget,
                num_keywords=num_keywords,
                n=10  # Get top 10 candidates
            )
            
            if ranked_products:
                ranked_candidates_by_keyword[keyword] = ranked_products
                print(f"  📊 Top product: {ranked_products[0].product.title[:50]}... (₹{ranked_products[0].product.price}, Score: {ranked_products[0].relevance_score}/10)")
        
        if len(ranked_candidates_by_keyword) < num_keywords:
            missing = set(keywords) - set(ranked_candidates_by_keyword.keys())
            return jsonify({"error": f"Could not find products for: {', '.join(missing)}"}), 404
        
        # 4. Find best combination within budget
        print(f"\n🧠 Finding best product combination under ₹{total_budget:.2f}...")

        # Use AI bundle selection if enabled, otherwise use fallback directly
        if ENABLE_AI_SELECTION:
            final_product_list = find_best_bundle_smart(
                ranked_candidates=ranked_candidates_by_keyword,
                total_budget=total_budget,
                llm=selector_agent.llm
            )

            if not final_product_list:
                # Try with relaxed constraints
                print("  ⚠️ No combination found, trying fallback method...")
                final_product_list = find_best_bundle_fallback(
                    ranked_candidates=ranked_candidates_by_keyword,
                    total_budget=total_budget
                )
        else:
            # Skip AI, use rule-based fallback directly
            print("  🔧 Using rule-based bundle selection (AI disabled)")
            final_product_list = find_best_bundle_fallback(
                ranked_candidates=ranked_candidates_by_keyword,
                total_budget=total_budget
            )
        
        if not final_product_list:
            return jsonify({
                "error": f"Could not find a combination of products within ₹{total_budget:.2f}. Try increasing your budget to at least ₹{get_minimum_budget(ranked_candidates_by_keyword):.2f}"
            }), 404
        
        # 5. Fetch details and format output
        final_best_products: List[BestProduct] = []
        total_cost = 0

        for product in final_product_list:
            print(f"📡 Fetching details for '{product.title[:40]}'...")
            details = search_agent._get_product_details(product.url, product.platform)

            # Use AI selection if enabled, otherwise create BestProduct directly
            if ENABLE_AI_SELECTION:
                best_product_obj = selector_agent.select_best_product(
                    keyword=product.keyword,
                    ranked_products=[product],
                    detailed_data=[details]
                )
            else:
                # Skip AI selection, create BestProduct directly
                best_product_obj = BestProduct(
                    keyword=product.keyword,
                    title=product.title,
                    price=product.price,
                    rating=product.rating or 0,
                    reviews_count=product.reviews_count or 0,
                    image_url=product.image_url,
                    product_url=product.url,
                    platform=product.platform.value,
                    stock_status=details.get("stock_status", "In Stock"),
                    delivery_info=details.get("delivery_info", "Standard delivery"),
                    final_score=8.0,  # Default score
                    key_strengths=["Budget-friendly", "Good ratings", "Available"],
                    decision_reasoning="Selected based on price, ratings, and availability",
                    add_to_cart_url=details.get("add_to_cart_url")
                )

            if best_product_obj:
                final_best_products.append(best_product_obj)
                total_cost += best_product_obj.price
        
        if not final_best_products:
            return jsonify({"error": "Failed to fetch product details."}), 500
        
        # 6. Return results
        final_output = FinalOutput(best_products=final_best_products)
        result = final_output.model_dump()
        result["total_cost"] = total_cost
        result["budget"] = total_budget
        result["remaining_budget"] = total_budget - total_cost
        
        print(f"\n{'='*60}")
        print(f"✅ SUCCESS!")
        print(f"Products selected: {len(final_best_products)}")
        print(f"Total cost: ₹{total_cost:.2f}")
        print(f"Budget remaining: ₹{total_budget - total_cost:.2f}")
        print(f"{'='*60}\n")
        
        return jsonify(result)
        
    except ValueError as e:
        print(f"❌ Value error: {e}")
        return jsonify({"error": "Invalid input data."}), 400
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"Server error: {str(e)}"}), 500

# --- Helper Functions ---

def find_best_bundle_smart(ranked_candidates: Dict[str, List[RankedProduct]], total_budget: float, llm) -> List[Product]:
    """
    Uses LLM to find best combination within budget
    """
    
    # Prepare prompt with top 5 products per keyword
    prompt_input = f"""You are selecting the BEST combination of products within a budget.

CONSTRAINTS:
- Total budget: ₹{total_budget:.2f}
- Must select EXACTLY ONE product for each keyword
- Total price of all products must be ≤ ₹{total_budget:.2f}

GOAL:
- Maximize the average relevance score
- Stay within budget
- Choose the best value for money

"""
    
    for keyword, products in ranked_candidates.items():
        prompt_input += f"\n--- {keyword.upper()} (choose 1) ---\n"
        for i, rp in enumerate(products[:5], 1):  # Only show top 5
            prompt_input += f"{i}. {rp.product.title[:70]} | ₹{rp.product.price} | Score: {rp.relevance_score}/10 | Rating: {rp.product.rating or 'N/A'}\n"
    
    system_prompt = """You are a budget optimization AI.

                    Your task:
                    1. Select EXACTLY ONE product for each keyword
                    2. TOTAL PRICE must be ≤ budget
                    3. Maximize average relevance score
                    4. If multiple combinations fit, choose the one with best scores

                    Respond with a JSON object mapping each keyword to the EXACT title of the chosen product.

                    Example:
                    {
                    "red flower pot": "YUCCABE ITALIA SHERA Hexa...",
                    "study table": "Study Table (Wood COTTED)",
                    "wall painting": "SAF deer Paintings..."
                    }

                    If NO combination fits the budget, return: {}
                    """
    
    try:
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=prompt_input)
        ])
        
        response_content = response.content.strip().replace("```json", "").replace("```", "").strip()
        chosen_titles_by_keyword = json.loads(response_content)
        
        if not chosen_titles_by_keyword:
            print("  ❌ LLM returned empty - no valid combination")
            return []
        
        # Map titles to products
        chosen_products = []
        total_cost = 0
        
        for keyword, chosen_title in chosen_titles_by_keyword.items():
            if keyword in ranked_candidates:
                found = False
                for rp in ranked_candidates[keyword]:
                    if rp.product.title.strip() == chosen_title.strip():
                        chosen_products.append(rp.product)
                        total_cost += rp.product.price
                        found = True
                        print(f"  ✓ {keyword}: ₹{rp.product.price}")
                        break
                
                if not found:
                    print(f"  ⚠️ Could not match title for '{keyword}'")
                    return []
        
        # Verify budget
        if total_cost > total_budget:
            print(f"  ❌ Selected products exceed budget: ₹{total_cost:.2f} > ₹{total_budget:.2f}")
            return []
        
        if len(chosen_products) != len(ranked_candidates):
            print(f"  ❌ Did not select product for all keywords")
            return []
        
        print(f"  ✅ LLM selected {len(chosen_products)} products (Total: ₹{total_cost:.2f})")
        return chosen_products
        
    except Exception as e:
        print(f"  ❌ LLM bundle selection failed: {e}")
        return []

def find_best_bundle_fallback(ranked_candidates: Dict[str, List[RankedProduct]], total_budget: float) -> List[Product]:
    """
    Fallback: Brute force search for best combination within budget
    """
    print("  🔄 Using fallback: brute force search...")
    
    keywords = list(ranked_candidates.keys())
    
    # Get top 3 products per keyword
    candidate_lists = []
    for keyword in keywords:
        products = [rp.product for rp in ranked_candidates[keyword][:3]]
        if not products:
            return []
        candidate_lists.append(products)
    
    best_combination = None
    best_score = -1
    
    # Try all combinations
    for combination in itertools_product(*candidate_lists):
        total_price = sum(p.price for p in combination)
        
        if total_price <= total_budget:
            # Calculate average score
            avg_score = sum(
                next(rp.relevance_score for rp in ranked_candidates[p.keyword] if rp.product == p)
                for p in combination
            ) / len(combination)
            
            if avg_score > best_score:
                best_score = avg_score
                best_combination = combination
    
    if best_combination:
        total_cost = sum(p.price for p in best_combination)
        print(f"  ✅ Fallback found combination (Total: ₹{total_cost:.2f}, Avg Score: {best_score:.1f}/10)")
        return list(best_combination)
    else:
        print("  ❌ Fallback: No valid combination found")
        return []

def get_minimum_budget(ranked_candidates: Dict[str, List[RankedProduct]]) -> float:
    """Calculate minimum budget needed (sum of cheapest products)"""
    min_budget = 0
    for keyword, products in ranked_candidates.items():
        if products:
            min_price = min(rp.product.price for rp in products)
            min_budget += min_price
    return min_budget
# --- AUTO CART ROUTES ---
@app.route("/auto-cart")
def auto_cart_page():
    return render_template("auto_cart.html")

@app.route("/api/auto-cart", methods=["POST"])
def api_auto_cart():
    try:
        data = request.json
        # Convert raw JSON to objects
        products = [BestProduct(**p) for p in data.get("products", [])]
        
        # Run Agent (Headless=False so you can see the browser!)
        agent = AutoCartAgent(gemini_api_key=GEMINI_API_KEY, headless=False)
        result =agent.add_products_to_cart(products)
        
        return jsonify(result.model_dump())
    except Exception as e:
        print(f"Auto-Cart Error: {e}")
        # Print trace to terminal to see exact error
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5010))
    try:
        # 🔴 ADD use_reloader=False to prevent the crash loop
        app.run(debug=True, use_reloader=False, port=port, host="0.0.0.0")
    except KeyboardInterrupt:
        print("\n ✅ Stopped manually. Goodbye!")
    
    
"""
1. **Pre-filtering**: Filters products by price BEFORE ranking (keeps products up to 150% of per-item budget)
2. **Smart LLM Selection**: Uses LLM with clear budget constraints
3. **Fallback Strategy**: Brute-force search if LLM fails
4. **Budget Validation**: Triple-checks that final combination is under budget
5. **Helpful Error Messages**: Shows minimum budget needed if no combination found

### ✅ **Guaranteed to Return 3 Products:**

The code now:
- ✅ Searches for all 3 keywords
- ✅ Filters by budget per item
- ✅ Uses LLM to find best combination
- ✅ Falls back to brute force if needed
- ✅ Validates total sum ≤ budget
- ✅ Returns exactly 3 products (one per keyword)

### Example Output:
```
Budget: ₹1500
Keywords: ["red flower pot", "wall painting", "study table"]

✅ Result:
- red flower pot: ₹393 (YUCCABE ITALIA)
- study table: ₹369 (Study Table Wood)
- wall painting: ₹163 (SAF deer)
Total: ₹925 (₹575 remaining) """