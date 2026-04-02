import os
from playwright.sync_api import sync_playwright, Page

class BrowserAutomation:
    def __init__(self, headless: bool = False):
        self.headless = headless
        self.playwright = None
        self.browser = None

    def __enter__(self):
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(
            headless=self.headless, 
            args=['--start-maximized', '--disable-blink-features=AutomationControlled']
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # Only close if it was the Ghost (Headless)
        if self.headless:
            if self.browser: self.browser.close()
            if self.playwright: self.playwright.stop()
        else:
            print(" 🔓 Browser kept open for user.")

    def create_page(self):
        context = self.browser.new_context(no_viewport=True)
        page = context.new_page()
        return page

    def find_add_to_cart_button(self, page: Page, platform: str):
        return None # Not used in Pure AI mode

    def take_screenshot(self, page: Page, filename: str):
        return None