"""Extract readable text from HTML fetched by PodFlow."""

import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import trafilatura

from podflow.extraction.challenge import is_browser_verification_text
from podflow.extraction.service import ExtractionError

_HF_SPACE_PATH = re.compile(r"/spaces/([\w-]+)/([\w-]+)/?", re.ASCII)


class _SpaceEmbed(HTMLParser):
    def __init__(self, host: str):
        super().__init__()
        self.host = host
        self.url: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if not value or ".hf.space" not in value:
                continue
            try:
                if tag == "iframe" and name == "src":
                    embed = value
                elif name == "data-props":
                    embed = json.loads(value)["space"]["iframe"]["embedSrc"]
                else:
                    continue
                parts = urlsplit(embed)
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
            if (
                parts.scheme == "https" and parts.netloc.lower() == self.host
                and parts.path in {"", "/"} and not parts.query and not parts.fragment
            ):
                self.url = f"https://{self.host}/"
                return


def hugging_face_space_embed(html: bytes, url: str) -> str | None:
    """Resolve only the embed belonging to this Hugging Face Space landing page."""
    parts = urlsplit(url)
    match = _HF_SPACE_PATH.fullmatch(parts.path)
    if parts.scheme != "https" or parts.hostname != "huggingface.co" or not match:
        return None
    host = "-".join(match.groups()).lower().replace("_", "-") + ".hf.space"
    parser = _SpaceEmbed(host)
    parser.feed(html.decode("utf-8", errors="replace"))
    if parser.url is None:
        raise ExtractionError("space_embed_unavailable")
    return parser.url


def extract_html_text(html: bytes, url: str) -> str | None:
    """Extract the page body without fetching external content."""
    text = trafilatura.extract(html, url=url, include_comments=False)
    if text and is_browser_verification_text(text):
        raise ExtractionError("browser_verification_required")
    return text.strip() or None if text else None
