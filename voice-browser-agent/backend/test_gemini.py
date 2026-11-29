import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("GEMINI_API_KEY missing in .env")

client = genai.Client(api_key=api_key)

try:
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents="Reply with only: API working"
    )
    print("SUCCESS:", response.text)
except Exception as e:
    print("FAILED:", type(e).__name__, str(e).replace(api_key, "[REDACTED]"))