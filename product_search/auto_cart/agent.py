import uuid
import time
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate
from .models import AutoCartResult, ProductCartResult, CartStatus
from .browser_utils import BrowserAutomation

class AutoCartAgent:
    def __init__(self, gemini_api_key: str, headless: bool = False):
        self.session_id = str(uuid.uuid4())[:8]
        
        # 🔴 USING THE WORKING MODEL: gemini-2.0-flash
        self.llm = ChatGoogleGenerativeAI(
            model="gemini-2.0-flash", 
            google_api_key=gemini_api_key,
            temperature=0,
            max_retries=3  # Auto-retry if we hit 429 errors
        )

    def add_products_to_cart(self, products):
        results = []
        print(f" 📦 AGENT RECEIVED: {len(products)} products.") 
        print(" 👻 Starting GHOST MODE (Background Processing)...")

        # --- PHASE 1: INVISIBLE WORK (Headless=True) ---
        ghost_browser = BrowserAutomation(headless=True)
        ghost_instance = ghost_browser.__enter__()
        
        ghost_context = ghost_instance.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        ghost_page = ghost_context.new_page()
        
        used_platforms = set()

        if not products:
             print(" ⚠️ No products to process.")
             ghost_instance.__exit__(None, None, None)
             return AutoCartResult(0, 0, 0, [], CartStatus.FAILED, self.session_id)

        for idx, product in enumerate(products):
            print(f"   ⚡ [Ghost] Adding item {idx+1}: {product.title[:20]}...")
            used_platforms.add(product.platform.lower())
            
            res = self._process_single_item(ghost_page, product)
            results.append(res)
            
            time.sleep(10) # Allow server to sync

        # SAVE COOKIES
        print(" 💾 Saving Cart State...")
        cart_state = ghost_context.storage_state()
        
        # Close Ghost Browser
        ghost_instance.__exit__(None, None, None)

        # --- PHASE 2: THE REVEAL (Headless=False) ---
        print(" 🚀 Launching Final View...")
        
        visible_browser = BrowserAutomation(headless=False)
        visible_instance = visible_browser.__enter__()
        
        # Inject cookies into visible browser
        visible_context = visible_instance.browser.new_context(storage_state=cart_state, no_viewport=True)
        final_page = visible_context.new_page()

        # Navigate to Cart
        target_url = "https://www.amazon.in/gp/cart/view.html"
        if "flipkart" in used_platforms and "amazon" not in used_platforms:
            target_url = "https://www.flipkart.com/viewcart"
            
        try:
            print(f"   -> Opening Cart: {target_url}")
            final_page.goto(target_url)
        except: pass
        
        return AutoCartResult(
            total_products=len(products), successful=len(results), 
            failed=0, results=results, overall_status=CartStatus.SUCCESS, session_id=self.session_id
        )

    def _process_single_item(self, page, product):
        try:
            page.goto(product.product_url, timeout=60000)
            
            # 🟢 STEP 1: Try Standard Rules (Fastest & Free)
            selector = self._get_rule_selector(page, product.platform)

            # 🟠 STEP 2: Try AI (Smartest) if Rules fail
            if not selector:
                print(f"   🤖 Standard button not found. Asking Gemini AI...")
                selector = self._get_gemini_selector(page, product.platform)

            # 🔵 STEP 3: Execute Selector Click (If found in Step 1 or 2)
            if selector:
                try:
                    page.click(selector, timeout=5000)
                    return ProductCartResult(
                        keyword=product.keyword, title=product.title, product_url=product.product_url,
                        platform=product.platform, cart_status=CartStatus.SUCCESS, message="Added (AI/Rule)", screenshot_path=None
                    )
                except:
                    print("   ⚠️ Selector found but click failed. Trying fallback...")

            # 🔴 STEP 4: FALLBACK (The "Previous Technique")
            # If API failed, Quota exceeded, or Selector was bad -> Force Text Match
            print("   🔥 AI failed. Engaging Force-Click Fallback...")
            if self._fallback_click(page):
                return ProductCartResult(
                    keyword=product.keyword, title=product.title, product_url=product.product_url,
                    platform=product.platform, cart_status=CartStatus.SUCCESS, message="Added (Fallback)", screenshot_path=None
                )
            
            return ProductCartResult(
                keyword=product.keyword, title=product.title, product_url=product.product_url,
                platform=product.platform, cart_status=CartStatus.FAILED, message="All methods failed", screenshot_path=None
            )
                
        except Exception as e:
            print(f"   -> Error: {e}")
            return ProductCartResult(
                keyword=product.keyword, title=product.title, product_url=product.product_url,
                platform=product.platform, cart_status=CartStatus.FAILED, message=str(e), screenshot_path=None
            )

    def _get_rule_selector(self, page, platform):
        """Fast check for known buttons"""
        if "amazon" in platform.lower():
            selectors = ["#add-to-cart-button", "#buy-now-button", "input[name='submit.add-to-cart']"]
            for s in selectors:
                if page.query_selector(s): return s
        elif "flipkart" in platform.lower():
            selectors = ["button._2KpZ6l._2U9uOA._3v1-ww", "button:has-text('ADD TO CART')", "div._1AtVbE button"]
            for s in selectors:
                if page.query_selector(s): return s
        return None

    def _fallback_click(self, page):
        """
        Last Resort: Scans the page for ANY text looking like 'Add to Cart' and clicks it.
        This requires NO API calls.
        """
        try:
            # Try various text combinations using Playwright's text locator
            targets = [
                "text=/.*Add to Cart.*/i",  # Case insensitive regex
                "text=/.*Add to Bag.*/i",
                "text=/.*ADD TO CART.*/i",
                "button:has-text('Add')",
                "[aria-label='Add to Cart']"
            ]
            
            for target in targets:
                if page.is_visible(target):
                    page.click(target, timeout=3000)
                    print(f"      -> Force-clicked: {target}")
                    return True
            return False
        except:
            return False
    def _get_gemini_selector(self, page, platform):
        try:
            # optimized JS to get button candidates
            html_snippet = page.evaluate("""() => {
                const elements = Array.from(document.querySelectorAll('button, input[type="submit"], a[id*="cart"], a[class*="cart"]'));
                const relevant = elements.filter(el => {
                    const t = el.textContent.toLowerCase();
                    const id = el.id.toLowerCase();
                    return t.includes('cart') || t.includes('basket') || t.includes('add') || id.includes('cart') || id.includes('buy');
                });
                return relevant.slice(0, 15).map(b => b.outerHTML).join('\\n').substring(0, 8000); 
            }""")

            if not html_snippet: return None

            prompt = ChatPromptTemplate.from_template("""
                You are a browser automation expert.
                Task: Find the CSS Selector for the "Add to Cart" button.
                Platform: {platform}
                HTML Candidates:
                {html}
                
                Rules:
                1. Return ONLY the selector string (e.g. #add-to-cart-button).
                2. Prefer "Add to Cart" over "Buy Now".
                3. If nothing matches, return "None".
            """)
            
            response = self.llm.invoke(prompt.format(platform=platform, html=html_snippet))
            selector = response.content.strip()
            return None if "None" in selector else selector

        except Exception as e:
            print(f"   ⚠️ AI Error: {e}")
            return None