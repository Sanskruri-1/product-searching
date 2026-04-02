# check_ai.py only for testing not imp
import os
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")

# 🔴 UPDATED MODEL NAME
MODEL_NAME = "gemini-2.0-flash"

print(f"Testing Model: {MODEL_NAME}")

try:
    llm = ChatGoogleGenerativeAI(model=MODEL_NAME, google_api_key=api_key)
    res = llm.invoke("In one word, what is the color of the sky?")
    print(f"🤖 Success! Response: {res.content}")
except Exception as e:
    print(f"❌ Failed: {e}")