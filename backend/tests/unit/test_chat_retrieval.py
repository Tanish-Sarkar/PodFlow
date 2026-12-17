import pytest

from podflow.chat.evidence import EvidenceClip
from podflow.chat.retrieval import MAX_QUERY_CHARS, rank_clips, rank_lexical_clips


def clip(identifier: str, text: str) -> EvidenceClip:
    return EvidenceClip(identifier, "version", "artifact", "finding", None, text, ())


def test_rank_fuses_lexical_and_semantic_ranks():
    clips = [clip("cpu", "CPU scheduling selects a process"),
             clip("memory", "Virtual memory maps addresses"),
             clip("disk", "A disk stores files")]

    result = rank_clips("How does process scheduling work?", clips,
                        [1.0, 0.0], [[0.7, 0.7], [0.0, 1.0], [0.1, 0.0]])

    assert [item.clip.id for item in result][0] == "cpu"


def test_rank_rejects_oversized_query_and_invalid_embedding_count():
    with pytest.raises(ValueError, match="query exceeds"):
        rank_clips("x" * (MAX_QUERY_CHARS + 1), [], [], [])
    with pytest.raises(ValueError, match="invalid evidence"):
        rank_clips("question", [clip("one", "text")], [], [])


def test_empty_scope_returns_no_evidence():
    assert rank_clips("question", [], [], []) == []


def test_keyword_fallback_returns_only_clips_with_query_overlap():
    clips = [clip("unrelated", "Solar systems orbit stars"),
             clip("relevant", "A process scheduler selects the next process")]

    result = rank_lexical_clips("How does the process scheduler work?", clips)

    assert [item.clip.id for item in result] == ["relevant"]
    assert rank_lexical_clips("ocean chemistry", clips) == []


def test_keyword_fallback_ignores_generic_words_in_question():
    unrelated = clip("water", "The water is blue and calm.")

    assert rank_lexical_clips("What is the ocean temperature?", [unrelated]) == []
