import os
from dotenv import load_dotenv
from .agent import ProductSearchAgent
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
import json, sys, requests
from pathlib import Path

def display_results(results, console):
    """Display ranked results in a beautiful table"""
    
    for keyword, ranked_result in results.items():
        # Create header panel
        console.print(Panel(
            f"[bold cyan]Search Results for: {keyword}[/bold cyan]\n"
            f"Total Products Evaluated: {ranked_result.total_evaluated} | "
            f"Top Products Shown: {len(ranked_result.ranked_products)}",
            title="🎯 Product Search Results",
            border_style="cyan"
        ))
        
        if not ranked_result.ranked_products:
            console.print("[yellow]No products found![/yellow]\n")
            continue
        
        # Create results table
        table = Table(show_header=True, header_style="bold magenta", title=f"Top {len(ranked_result.ranked_products)} Products")
        
        table.add_column("Rank", style="cyan", width=6)
        table.add_column("Score", style="green", width=6)
        table.add_column("Product", style="white", width=30)
        table.add_column("Price", style="yellow", width=10)
        table.add_column("Rating", style="blue", width=8)
        table.add_column("Platform", style="magenta", width=10)
        table.add_column("Reasoning", style="dim", width=40)

        for rp in ranked_result.ranked_products:
            p = rp.product
            display_text = (p.url[:25] + "...") if len(p.url) > 28 else p.url
            table.add_row(
                f"#{rp.rank}",
                f"{rp.relevance_score:.1f}/10",
                p.title[:40] + "..." if len(p.title) > 40 else p.title,
                f"₹{p.price:,.0f}",
                f"⭐ {p.rating:.1f}" if p.rating else "N/A",
                p.platform.value.upper(),
                rp.reasoning[:40] + "..." if len(rp.reasoning) > 40 else rp.reasoning,
            )
        
        console.print(table)
        console.print()


def main():
    """Main CLI application"""
    
    # Load environment variables
    load_dotenv()
    rapidapi_key = os.getenv("RAPIDAPI_KEY")
    gemini_api_key = os.getenv("GEMINI_API_KEY")
    amazon_api_host = os.getenv("AMAZON_API_HOST")
    flipkart_api_host = os.getenv("FLIPKART_API_HOST")
    # rapidapi_key = os.getenv("RAPIDAPI_KEY")
    # gemini_api_key = os.getenv("GEMINI_API_KEY")
    
    if not rapidapi_key or not gemini_api_key:
        print("❌ Error: Missing API keys in .env file")
        print("Required: RAPIDAPI_KEY, GEMINI_API_KEY, AMAZON_API_HOST, FLIPKART_API_HOST")
        return
    
    console = Console()
    
    # Welcome banner
    console.print(Panel(
        "[bold blue]🛍️  AI-Powered Multi-Platform Product Search[/bold blue]\n"
        "[dim]Powered by LangChain + Gemini 2.0 Flash[/dim]",
        border_style="blue"
    ))
    
    # Initialize agent
    console.print("\n[yellow]🔧 Initializing AI Agent...[/yellow]")
    agent = ProductSearchAgent(rapidapi_key, gemini_api_key,amazon_api_host, 
        flipkart_api_host)
    console.print("[green]✅ Agent ready![/green]\n")
    
    # Keywords (will be replaced with module integration later)
    # keywords_input = "red flower pot, wall painting, study table"
    default_keywords = "red flower pot, wall painting, study table"  # CHANGE
    keywords_input = sys.argv[1] if len(sys.argv) > 1 else default_keywords
    keywords = [k.strip() for k in keywords_input.split(",")]
    
    console.print(f"[cyan]📋 Keywords to search:[/cyan] {', '.join(keywords)}\n")
    
    # Execute search with progress indicator
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console
    ) as progress:
        task = progress.add_task("[cyan]Searching and ranking products...", total=None)
        
        results = agent.search_and_rank(
            keywords=keywords,
            top_n=15  # Get top 15 products per keyword
        )
        
        progress.update(task, completed=True)
    
    # Display results
    console.print("\n" + "="*100 + "\n")
    display_results(results, console)

    # scrapper works here
    out_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "out"))  # CHANGE
    os.makedirs(out_dir, exist_ok=True)  # CHANGE
    for keyword, ranked in results.items():  # CHANGE
        payload = {  # CHANGE
            "query": keyword,  # CHANGE
            "items": [rp.product.model_dump() for rp in ranked.ranked_products]  # CHANGE
        }
        fname = os.path.join(out_dir, f"{keyword.replace(' ', '_')}.json")  # CHANGE
        with open(fname, "w", encoding="utf-8") as f:  # CHANGE
            json.dump(payload, f, ensure_ascii=False, indent=2)  # CHANGE
        console.print(f"[green]Saved for scrapper:[/green] {fname}")  # CHANGE


    # Summary
    total_products = sum(len(r.ranked_products) for r in results.values())
    console.print(Panel(
        f"[bold green]Search Complete![/bold green]\n"
        f"Keywords processed: {len(keywords)} | Total top products: {total_products}",
        border_style="green"
    ))
    
    # Summary
    # total_products = sum(len(r.ranked_products) for r in results.values())
    # console.print(Panel(
    #     f"[bold green]Search Complete![/bold green]\n"
    #     f"Keywords processed: {len(keywords)} | Total top products: {total_products}",
    #     border_style="green"
    # ))


if __name__ == "__main__":
    # Manual keywords for testing (will be replaced with module integration)
    main()