from __future__ import annotations

import re

_SPACE_CHARS = ["\u00a0", "\u202f", "\u2009"]  # nbsp, narrow nbsp, thin space


def normalize_spaces(s: str) -> str:
    for ch in _SPACE_CHARS:
        s = s.replace(ch, " ")
    return re.sub(r"\s+", " ", s).strip()


def parse_price_to_float(price_text: str) -> float | None:
    """Extract a numeric price from messy marketplace text.

    Supports:
      - spaces as thousand separators: "100 000 руб."
      - currency symbols / words: "₽", "руб", "RUB"
      - prefixes: "от", "примерно", "≈"
      - mixed separators: "99,990.50" or "99.990,50"
    """
    if not price_text:
        return None

    s = normalize_spaces(price_text.lower())
    s = (
        s.replace("₽", "")
        .replace("руб.", "")
        .replace("руб", "")
        .replace("rur", "")
        .replace("rub", "")
    )
    s = s.replace("от", " ").replace("примерно", " ").replace("≈", " ")
    s = normalize_spaces(s)

    candidates = re.findall(r"\d[\d\s.,]*\d|\d+", s)
    if not candidates:
        return None
    token = max(candidates, key=len).replace(" ", "")

    has_comma = "," in token
    has_dot = "." in token

    if has_comma and has_dot:
        if token.rfind(",") > token.rfind("."):
            dec, thou = ",", "."
        else:
            dec, thou = ".", ","
        token = token.replace(thou, "").replace(dec, ".")
    elif has_comma:
        last = token.rfind(",")
        digits_after = len(token) - last - 1
        if 1 <= digits_after <= 2:
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif has_dot:
        last = token.rfind(".")
        digits_after = len(token) - last - 1
        if 1 <= digits_after <= 2:
            token = token.replace(",", "")
        else:
            token = token.replace(".", "")

    if token.count(".") > 1:
        parts = token.split(".")
        token = "".join(parts[:-1]) + "." + parts[-1]

    try:
        value = float(token)
    except Exception:
        return None

    if value <= 0:
        return None
    return value


def looks_like_out_of_stock(text: str) -> bool:
    t = normalize_spaces(text.lower())
    keywords = [
        "нет в наличии",
        "товара нет",
        "распродано",
        "закончился",
        "нет на складе",
        "нет в продаже",
        "нет товара",
    ]
    return any(k in t for k in keywords)
