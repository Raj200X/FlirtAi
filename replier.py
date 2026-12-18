"""Gemini-powered Hinglish reply generator for natural, flirty Instagram DMs."""

from __future__ import annotations

import os
from typing import Any

from openai import OpenAI

from ig_browser import ChatMessage

GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def build_client() -> OpenAI:
    api_key = (
        os.getenv("GEMINI_API_KEY", "").strip()
        or os.getenv("OPENAI_API_KEY", "").strip()
    )
    if not api_key or api_key in ("your_gemini_api_key_here", "your_api_key_here"):
        raise RuntimeError(
            "GEMINI_API_KEY is not set in .env. Get a key from Google AI Studio and add it to .env."
        )
    base_url = os.getenv("OPENAI_BASE_URL", "").strip() or GEMINI_OPENAI_BASE_URL
    return OpenAI(api_key=api_key, base_url=base_url)


def generate_reply(
    target: dict[str, Any],
    persona: dict[str, Any],
    messages: list[ChatMessage],
    mode: str,
) -> str:
    """Generate a short, flirty, humanlike Hinglish DM reply or conversation reviver.

    mode:
      - 'reply': they sent the last message; respond to keep banter going.
      - 'revive': you sent the last message a while ago; send a light, low-pressure follow-up.
    """
    client = build_client()
    model = os.getenv("MODEL_NAME", "gemini-3.5-flash-lite").strip()

    style = persona.get("style", "flirty, playful, natural Hinglish")
    avoid = ", ".join(persona.get("avoid", []))
    name = target.get("name") or target["username"]
    vibe = target.get("vibe", "casual and playful")

    transcript_lines = [
        f"{'Me' if m.sender == 'me' else name}: {m.text}" for m in messages[-10:]
    ]
    transcript = (
        "\n".join(transcript_lines) if transcript_lines else "(no recent messages visible)"
    )

    if mode == "revive":
        task_instruction = (
            f"The chat with {name} went quiet after my last message. "
            "Write a super casual, playful, flirty Hinglish text to spark the conversation back up "
            "(e.g., a teasing callback, funny reel/meme vibe, or light observation). "
            "Do NOT complain that they didn't reply or sound needy."
        )
    else:
        task_instruction = (
            f"{name} sent the last message. Write a natural, charming, flirty Hinglish reply "
            "that builds on what they said, keeps the banter fun, and feels 100% like a real person texting."
        )

    system_prompt = (
        "You text like a real, charming person sliding into / keeping up an Instagram DM in Hinglish "
        "(natural mix of Hindi + English in Roman script, e.g. 'acha ji', 'zyada cute mat bano', 'scene kya hai', 'thoda bhaav toh de do').\n"
        f"Style: {style}\n"
        f"Avoid: {avoid}\n"
        "Rules:\n"
        "- Output ONLY the exact message text to send (no quotes, no explanations, no labels).\n"
        "- Keep it to 1-2 short, punchy lines in lowercase/casual texting style.\n"
        "- Mirror their energy and language mix (more Hindi or more English depending on how they text).\n"
        "- Sprinkle current Indian/Gen-Z memes, reels humor, or pop-culture trends ONLY if it fits naturally—never force a meme.\n"
        "- Never sound like an AI, never use formal grammar or stiff punctuation."
    )

    user_prompt = (
        f"Target: {name} (@{target['username']})\n"
        f"Context / Vibe: {vibe}\n\n"
        f"Recent DM history:\n{transcript}\n\n"
        f"Task: {task_instruction}"
    )

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.9,
        max_tokens=120,
    )
    reply = (resp.choices[0].message.content or "").strip()
    return reply.strip('"').strip("'")
