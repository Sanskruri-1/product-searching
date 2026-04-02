# In scrapper/run_selector.py
import os
import json
from pathlib import Path
from dotenv import load_dotenv
from rich.console import Console

# Import from both agents
from pro_search.agent import ProductSearchAgent
from pro_search.models import Product
from scrapper.selector import ProductSelector
from scrapper.models import FinalOutput

def main():
    load_dotenv()
    console = Console()
    
    rapidapi_key = os.getenv("RAPIDAPI_KEY")
    gemini_api_key = os.getenv("GEMINI_API_KEY")
    amazon_api_host = os.getenv("AMAZON_API_HOST")
    flipkart_api_host = os.getenv("FLIPKART_API_HOST")
    # if not rapidapi_key or not gemini_api_key:
    #     console.print(" ❌  Error: Missing API keys in .env file", style="bold red")
    #     return
    if not all([rapidapi_key, gemini_api_key, amazon_api_host, flipkart_api_host]):
        console.print(" ❌  Error: Missing API keys or HOSTS in .env file", style="bold red")
        return

    # 1. Initialize the agents
    console.print(" 🔧  Initializing AI Agents...", style="yellow")
    # We need ProductSearchAgent to use its _get_product_details method
    search_agent = ProductSearchAgent(rapidapi_key, gemini_api_key,amazon_api_host, 
        flipkart_api_host)
    selector_agent = ProductSelector(gemini_api_key)
    console.print(" ✅  Agents ready!", style="green")

    # 2. Define file paths
    input_dir = Path("pro_search/out")
    output_file = Path("best_products.json")
    
    all_best_products = []
    
    if not input_dir.exists():
        console.print(f" ❌  Input directory '{input_dir}' not found.", style="bold red")
        console.print("Please run the 'pro_search' agent first.", style="yellow")
        return

    json_files = list(input_dir.glob("*.json"))
    console.print(f" 📂  Found {len(json_files)} JSON files to process...")

    # 3. Process each JSON file
    for file_path in json_files:
        console.print(f"\n--- Processing: [bold cyan]{file_path.name}[/bold cyan] ---")
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        keyword = data['query']
        
        # 4. Load the top N products from the file
        # We only process the Top 3 for speed and to save API costs
        top_n_to_check = 3
        products_to_check = [Product(**item) for item in data['items'][:top_n_to_check]]

        if not products_to_check:
            console.print(f" ⚠️  No products found in file for '{keyword}'", style="yellow")
            continue

        # 5. Get fresh "scraped" data for these top products
        console.print(f" 📡  Fetching details for top {len(products_to_check)} products...")
        detailed_data = []
        for product in products_to_check:
            console.print(f"    -> Fetching: {product.title[:40]}...")
            details = search_agent._get_product_details(product.url, product.platform)
            detailed_data.append(details)

        # 6. Use the AI Selector to pick the best one
        console.print(f" 🤖  Asking AI to select the single best product for '{keyword}'...")
        best_product = selector_agent.select_best_product(
            keyword=keyword,
            ranked_products=products_to_check,
            detailed_data=detailed_data
        )
        
        if best_product:
            all_best_products.append(best_product)
            console.print(f" ✅  Best product selected: [bold green]{best_product.title}[/bold green]")
        else:
            console.print(f" ❌  AI failed to select a product for '{keyword}'", style="bold red")

    # 7. Write the final combined JSON output
    if all_best_products:
        final_output = FinalOutput(best_products=all_best_products)
        with open(output_file, 'w', encoding='utf-8') as f:
            # Use .model_dump() for clean Pydantic output
            f.write(json.dumps(final_output.model_dump(), ensure_ascii=False, indent=2))

        console.print(f"\n\n🎉 [bold green]Success! Final output saved to {output_file}[/bold green]")
    else:
        console.print("\n\n ⚠️  No best products were selected.", style="yellow")


if __name__ == "__main__":
    main()