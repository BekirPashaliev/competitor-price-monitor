from __future__ import annotations

import re

from .price import normalize_spaces

_BLOCK_PATTERNS: list[tuple[str, str]] = [
    # Cloudflare / browser checks
    (r"/cdn-cgi/challenge-platform|cf-turnstile|cf-chl|challenge-form", "cloudflare-challenge"),
    (r"cloudflare", "cloudflare"),
    (r"just a moment|checking your browser", "cloudflare-check"),
    (r"почти готово", "js-check"),
    (r"please, enable javascript|включите javascript", "js-required"),
    # JS / bot checks
    (r"antibot captcha", "antibot-captcha"),
    (
        r"we need to make sure that you are not a robot|убедиться, что вы не робот|не робот",
        "robot-check",
    ),
    (r"captcha", "captcha"),
    # Generic blocks / limits
    (r"access denied|request blocked", "access-denied"),
    # IMPORTANT: do NOT match bare "403"/"429" digits — they often appear in SVG paths / JS bundles
    (r"403\s*forbidden|forbidden|ошибка\s*403|доступ\s*запрещен", "http-403"),
    (
        r"429\s*too\s*many\s*requests|too\s*many\s*requests|слишком\s*много\s*запросов|превышено\s*количество\s*запросов",
        "rate-limit",
    ),
    (r"enable cookies", "cookies-required"),
]


def detect_block_reason(html: str) -> str | None:
    if not html:
        return "empty-html"

    s = normalize_spaces(html.lower())

    for pat, name in _BLOCK_PATTERNS:
        if re.search(pat, s):
            return name

    return None
