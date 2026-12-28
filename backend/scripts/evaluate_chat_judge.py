"""Run a small synthetic evidence-support smoke evaluation against LM Studio."""

import asyncio
import json
import time

from podflow.chat.evidence import EvidenceCitation, EvidenceClip
from podflow.chat.flow import assess
from podflow.chat.local_judge import LocalJudge

CASES = [
    ("direct_fact", "What color is the container?", "The container is blue.", True),
    ("missing_fact", "What color is the container?", "The container weighs five kilograms.", False),
    ("overview", "what is there in the resource?",
     "The study describes cooperation in groups.", True),
    ("unrelated", "What is the water temperature?", "The report discusses urban traffic.", False),
    ("partial_fact", "When and where was the meeting?", "The meeting was in Paris.", False),
]


async def main():
    provider = LocalJudge(1234, "podflow-phi-judge", 90)
    results = []
    for name, question, excerpt, expected in CASES:
        citation = EvidenceCitation("artifact", "Fixture", "source", "Fixture", excerpt, ())
        clip = EvidenceClip("fixture", "artifact", "Fixture", "source", None, excerpt, (citation,))
        start = time.perf_counter()
        try:
            result = await assess(question, [clip], provider)
            passed = result.supported and result.score >= 0.7
            results.append({"case": name, "expected": expected, "actual": passed,
                            "score": result.score,
                            "seconds": round(time.perf_counter() - start, 2)})
        except Exception as exc:
            results.append({"case": name, "expected": expected, "error": type(exc).__name__,
                            "seconds": round(time.perf_counter() - start, 2)})
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
