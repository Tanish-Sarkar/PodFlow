"""Extract readable text from HTML fetched by PodFlow."""

import trafilatura


def extract_html_text(html: bytes, url: str) -> str | None:
    """Extract the page body without fetching external content."""
    text = trafilatura.extract(html, url=url, include_comments=False)
    return text.strip() or None if text else None
