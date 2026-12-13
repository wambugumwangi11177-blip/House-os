import json
import os
import re


def available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def ask(system: str, question: str, snapshot: dict) -> dict:
    import anthropic

    msg = anthropic.Anthropic(timeout=25, max_retries=0).messages.create(
        model=os.getenv("MODEL", "claude-haiku-5-5"),
        max_tokens=1000,
        system=system,
        messages=[
            {
                "role": "user",
                "content": f"HOUSE SNAPSHOT:\n{json.dumps(snapshot, default=str)}\n\nQUESTION: {question}",
            }
        ],
    )
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {"answer": text, "proposals": []}
    return {
        "answer": str(data.get("answer", "")),
        "proposals": data.get("proposals") or [],
    }


def enabled_for(db):
    if db.info.get("demo") or not available():
        return False
    return not db.info.get("home") or os.getenv("ALLOW_INVITED_AI") == "1"
