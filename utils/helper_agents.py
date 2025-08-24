import os
from typing import List
from pydantic import BaseModel, Field
from google import genai
from google.genai import types as gat
from dotenv import load_dotenv
load_dotenv()

# ---------- Structured output schema (avoid unions/optionals for Gemini) ----------
class ConversationSummary(BaseModel):
    mode: str = Field(description="Either 'qa' if the conversation contains answers to specific questions, or 'other' otherwise.")
    list_options: List[str] = Field(
        default_factory=list,
        description="If mode=='qa', ordered list of answers to the questions, in the order the questions were asked. Otherwise, leave empty."
    )
    response: str = Field(
        default="",
        description="If mode=='other', a concise one-sentence summary of what the user is asking. Otherwise, leave empty."
    )


_SYSTEM_INSTRUCTIONS = """\
You are a converter that outputs ONLY structured JSON (no prose).

Task:
1) Detect if the conversation contains explicit QUESTIONS and their ANSWERS.
   - QUESTIONS are interrogatives like “What…?”, “How…?”, “Which…?”, “Do you…?”, etc.
   - Consider questions asked by ANY participant.
   - Extract only those answers that are actually given in the conversation (not inferred).

2) If such Q&A occurs, set:
   - mode = "qa"
   - list_options = a list of JUST THE ANSWERS, in the exact order the QUESTIONS were asked.
   - response = "" (empty string)

3) Otherwise (conversation is not primarily Q&A), set:
   - mode = "other"
   - list_options = [] (empty list)
   - response = a single concise sentence summarizing what the user is asking.

Rules:
- Keep answers short and literal (no extra commentary).
- If multiple questions are asked, return answers in the same order.
- If a question is unanswered, skip it (do NOT invent).
- Output must match the provided JSON schema exactly.
"""


def summarize_conversation_with_gemini(conversation_text: str) -> dict:
    """
    Summarize a conversation with Gemini 2.5 Flash and return a structured dict:
      Q&A mode: {"mode":"qa","list_options":[...],"response":""}
      Other   : {"mode":"other","list_options":[],"response":"..."}
    
    Args:
        conversation_text: The full conversation as a single string. You can
                           preformat as:
                           "User: ...\\nAssistant: ...\\nUser: ...\\n..."
    Env:
        GOOGLE_API_KEY: your Gemini API key.
    """
    api_key = os.environ["GOOGLE_API_KEY"]  # raises KeyError if missing (intentional)
    client = genai.Client(api_key=api_key)

    # Build the prompt (system + user content)
    contents = [
        gat.Content(
            role="user",
            parts=[
                gat.Part(
                    text=_SYSTEM_INSTRUCTIONS
                    + "\n---\nCONVERSATION:\n"
                    + conversation_text.strip()
                )
            ],
        )
    ]

    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=contents,
        config=gat.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ConversationSummary,  # Pydantic schema -> enforced JSON
        ),
    )

    # The SDK returns JSON-as-text when response_mime_type is application/json
    # client normalizes it so resp.text is valid JSON string; the SDK also
    # provides .parsed for Pydantic, but we keep it generic:
    try:
        # If available, prefer parsed (already validated as ConversationSummary)
        parsed = getattr(resp, "parsed", None)
        if parsed is not None:
            out = parsed.model_dump()
        else:
            import json
            out = json.loads(resp.text)
    except Exception:
        # Extremely defensive fallback to always return one of the shapes
        out = {"mode": "other", "list_options": [], "response": ""}

    # Final guardrails: enforce the mutually-exclusive shape
    mode = out.get("mode")
    if mode == "qa":
        out["response"] = ""
        out["list_options"] = out.get("list_options", [])
    else:
        out["mode"] = "other"
        out["list_options"] = []
        out["response"] = out.get("response", "")

    return out


# -------------------- Example --------------------
if __name__ == "__main__":
    demo = """\
User: Which plan should I choose, Basic or Pro?
Assistant: Pro is better if you need advanced analytics.
User: And what's the monthly price?
Assistant: $19 per month.
"""
    print(summarize_conversation_with_gemini(demo))
