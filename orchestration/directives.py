from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "directives"


def load(name: str) -> str:
    return (DIR / f"{name}.md").read_text()
