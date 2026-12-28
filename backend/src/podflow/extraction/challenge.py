"""Recognize a known browser-verification page without bypassing it."""

import html


def is_browser_verification_text(text: str) -> bool:
    """Identify the short interstitial observed in web extractions and citations."""
    if len(text) > 5000:
        return False
    normalized = " ".join(html.unescape(text).casefold().replace("’", "'").split())
    heading = "a quick browser check, then you're on your way"
    indicators = (
        "measure against bots and malicious requests",
        "your browser is given a calculation task",
        "you are granted access to the website",
    )
    return heading in normalized[:200] and sum(part in normalized for part in indicators) >= 2
