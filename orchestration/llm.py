import json
import os
import re


def available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def ask(system: str, question: str, snapshot: dict) -> dict:
    import anthropic
    msg = anthropic.Anthropic().messages.create(
        model=os.getenv("MODEL", "claude-sonnet-5-5"),
        max_tokens=1000,
        system=system,
        messages=[{"role": "user", "content":
                   f"HOUSE SNAPSHOT:\n{json.dumps(snapshot, default=str)}\n\nQUESTION: {question}"}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {"answer": text, "proposals": []}
    return {"answer": str(data.get("answer", "")), "proposals": data.get("proposals") or []}
