import re


def normalize(p: str) -> str:
    """Return E.164. Accepts 0712345678, 254712345678, 712345678 or +<country><number>."""
    d = re.sub(r"[^\d+]", "", p or "")
    if d.startswith("+"):
        num = d
    elif d.startswith("254"):
        num = "+" + d
    elif d.startswith("0") and len(d) == 10:
        num = "+254" + d[1:]
    elif len(d) == 9 and d[0] in "71":
        num = "+254" + d
    else:
        raise ValueError("enter a number like 0712345678 or +254712345678")
    if not re.fullmatch(r"\+\d{10,15}", num):
        raise ValueError("enter a number like 0712345678 or +254712345678")
    return num
