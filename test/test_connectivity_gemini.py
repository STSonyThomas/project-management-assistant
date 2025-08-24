import os
import requests
import sys
from dotenv import load_dotenv
load_dotenv()
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
API_KEY = os.getenv("GOOGLE_API_KEY")


def test_gemini_connectivity():
    if not API_KEY:
        print("GOOGLE_API_KEY environment variable not set.")
        sys.exit(1)
    headers = {"Content-Type": "application/json"}
    payload = {
        "contents": [
            {"parts": [{"text": "Hello Gemini!"}]}
        ]
    }
    url = f"{GEMINI_API_URL}?key={API_KEY}"
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        print("Gemini API response:", data)
        assert "candidates" in data, "No candidates in response"
        print("Test passed: Gemini API connectivity OK.")
    except Exception as e:
        print("Test failed:", e)
        sys.exit(1)

if __name__ == "__main__":
    test_gemini_connectivity()
