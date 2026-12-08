from pathlib import Path

import pytest
import trafilatura
from lxml import html

from podflow.extraction.html_parser import extract_html_text

FIXTURES = Path(__file__).parent / "fixtures" / "html"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("article.html", "Volunteers restored the river bank"),
        ("article_sections.html", "The first harvest supplied fresh vegetables"),
        ("navigation.html", "Researchers measured the water quality"),
        ("boilerplate.html", "The public library opened a new reading room"),
        ("short.html", "The museum is closed on Mondays."),
    ],
)
def test_parser_modes_and_semantic_baseline_retain_content(name, expected):
    source = (FIXTURES / name).read_bytes()
    document = html.fromstring(source)
    for element in document.xpath("//nav|//header|//footer|//aside|//script|//style"):
        element.drop_tree()
    baseline = " ".join(document.xpath("//body//text()"))
    assert expected in baseline
    for precision in (False, True):
        result = trafilatura.extract(source, favor_precision=precision, include_comments=False)
        assert result and expected in result
        assert "Subscriptions Home Login" not in result
        assert "Advertisement sponsored links" not in result
    assert expected in extract_html_text(source, "https://example.com/article")


def test_empty_page_has_no_readable_text():
    source = (FIXTURES / "empty.html").read_bytes()
    assert extract_html_text(source, "https://example.com/empty") is None


def test_section_order_is_preserved():
    source = (FIXTURES / "article_sections.html").read_bytes()
    result = extract_html_text(source, "https://example.com/article")
    assert result
    assert result.index("Community garden") < result.index("Harvest")
    assert result.index("Harvest") < result.index("The first harvest")
