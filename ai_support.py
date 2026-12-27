"""
AI support endpoint — powered by Google Gemini 2.5 Flash.

POST /api/support/chat  → customer sends a message; the assistant answers
                          using the Gemini generateContent REST API.

Requires GEMINI_API_KEY in .env.
If the key is absent the endpoint returns 503; the rest of the API is unaffected.
"""

import os

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import get_current_user

load_dotenv()

router = APIRouter()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

SYSTEM_PROMPT = (
    "You are a helpful customer support agent for Tomato Live, a food delivery "
    "service. You assist customers with questions about their orders, delivery "
    "status, payments, and general service queries. "
    "Be concise and friendly. "
    "If asked about a specific order status, remind the customer to check the "
    "order detail endpoint or the app. "
    "Never reveal internal implementation details or secrets. "
    "If you cannot help, suggest the customer contact human support."
)


class SupportMessage(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    # Optional prior turns for multi-turn conversation.
    # Each item: {"role": "user"|"model", "content": "..."}
    history: list[dict] = Field(default_factory=list, max_length=20)


@router.post("/api/support/chat")
def chat_with_support(
    request: SupportMessage,
    current_user: dict = Depends(get_current_user)
):
    """
    Send a support message; receive a Gemini-generated reply.

    History items use Gemini's role names: "user" and "model".
    """
    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail=(
                "AI support is not configured. "
                "Set GEMINI_API_KEY in .env to enable it."
            )
        )

    # Build the contents array for Gemini's API format.
    # Gemini uses {"role": "user"|"model", "parts": [{"text": "..."}]}
    contents = []

    for turn in request.history:
        role = turn.get("role", "")
        content = turn.get("content", "")
        if role in ("user", "model") and isinstance(content, str) and content:
            contents.append({
                "role": role,
                "parts": [{"text": content[:2000]}]
            })

    contents.append({
        "role": "user",
        "parts": [{"text": request.message}]
    })

    payload = {
        "system_instruction": {
            "parts": [{"text": SYSTEM_PROMPT}]
        },
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": 512,
            "temperature": 0.7
        }
    }

    try:
        response = httpx.post(
            GEMINI_URL,
            params={"key": GEMINI_API_KEY},
            json=payload,
            timeout=30.0
        )
        response.raise_for_status()
        data = response.json()
        reply = data["candidates"][0]["content"]["parts"][0]["text"]

        return {
            "reply": reply,
            "user_id": current_user["id"],
            "model": GEMINI_MODEL
        }

    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Gemini API error: {exc.response.status_code}"
        )
    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="Could not reach Gemini API"
        )
    except (KeyError, IndexError):
        raise HTTPException(
            status_code=502,
            detail="Unexpected response format from Gemini API"
        )
