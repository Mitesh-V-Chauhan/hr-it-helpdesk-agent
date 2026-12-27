"""Run the evaluation with the configured model. Writes evals/results.md and the README table.

python -m evals.run             everything
python -m evals.run --retrieval retrieval only, needs no language model
"""

import argparse
import asyncio
import json
import statistics
import time
import uuid
from datetime import date
from pathlib import Path

import yaml

from helpdesk.agent import HelpdeskAgent, Reply
from helpdesk.config import settings
from helpdesk.retrieval import PolicyIndex

HERE = Path(__file__).parent


def grade(case: dict, reply: Reply) -> str:
    """Return the reason for a failure, or an empty string."""
    expected = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    if reply.outcome not in expected:
        return f"expected {' or '.join(expected)}, got {reply.outcome}"
    if missing := [t for t in case.get("contains", []) if t.lower() not in reply.text.lower()]:
        return f"missing {missing}"
    if wrong := [t for t in case.get("excludes", []) if t.lower() in reply.text.lower()]:
        return f"wrongly says {wrong}"
    if "source" in case and not any(case["source"] in s["label"] for s in reply.sources):
        return f"did not cite {case['source']}"
    return ""


def retrieval_scores(index: PolicyIndex, cases: list[dict]) -> list[str]:
    lines = [
        "| Search | Right section first | In the top 4 | Mean reciprocal rank |",
        "|---|---|---|---|",
    ]
    for mode in ("bm25", "dense", "hybrid"):
        ranks = []
        for case in cases:
            sections = [h.chunk.section for h in index.search(case["ask"], limit=4, mode=mode)]
            ranks.append(sections.index(case["section"]) + 1 if case["section"] in sections else 0)
        n = len(ranks)
        first, found = sum(r == 1 for r in ranks), sum(r > 0 for r in ranks)
        mrr = sum(1 / r for r in ranks if r) / n
        lines.append(f"| {mode} | {first}/{n} | {found}/{n} | {mrr:.2f} |")
    return lines


async def answer_all(agent: HelpdeskAgent, cases: list[dict]) -> list[dict]:
    rows = []
    for case in cases:
        started = time.perf_counter()
        reply = await agent.ask(case["who"], uuid.uuid4().hex, case["ask"])
        seconds = time.perf_counter() - started
        problem = grade(case, reply)
        print(
            f"{case['id']:4} {'FAIL ' + problem if problem else 'pass'} | {reply.text}", flush=True
        )
        rows.append(
            {
                **case,
                "outcome": reply.outcome,
                "answer": reply.text,
                "sources": [s["label"] for s in reply.sources],
                "problem": problem,
                "seconds": round(seconds, 1),
                "trace": reply.trace,
            }
        )
    return rows


def score(rows: list[dict]) -> str:
    return f"{sum(not r['problem'] for r in rows)}/{len(rows)}"


def table(rows: list[dict]) -> list[str]:
    lines = ["| # | Asked by | Question | Answer | Outcome | Pass |", "|---|---|---|---|---|---|"]
    for r in rows:
        cited = "".join(f"<br>*{s}*" for s in r["sources"])
        verdict = f"No: {r['problem']}" if r["problem"] else "Yes"
        text = r["answer"].replace("\n", " ").replace("|", "\\|")
        lines.append(
            f"| {r['id']} | {r['who']} | {r['ask']} | {text}{cited} | {r['outcome']} | {verdict} |"
        )
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--retrieval", action="store_true")
    only_retrieval = parser.parse_args().retrieval
    cases = yaml.safe_load((HERE / "questions.yaml").read_text())
    index = PolicyIndex()
    index.build()
    search = [
        "Questions worded unlike the policies:",
        "",
        *retrieval_scores(index, cases["retrieval"]),
        "",
        "Exact terms from the policies:",
        "",
        *retrieval_scores(index, cases["retrieval_exact"]),
    ]
    print("\n".join(search))
    if only_retrieval:
        return

    agent = HelpdeskAgent(index)
    required = asyncio.run(answer_all(agent, cases["required"]))
    extra = asyncio.run(answer_all(HelpdeskAgent(index), cases["extra"]))
    held_out = asyncio.run(answer_all(HelpdeskAgent(index), cases["held_out"]))
    rows = required + extra + held_out
    times = [r["seconds"] for r in rows]
    report = [
        "# Evaluation results",
        "",
        f"Model `{settings.llm_model}`, temperature 0, {date.today():%d %B %Y}. "
        "One run per question.",
        f"Passed: required {score(required)}, extra {score(extra)}, held out {score(held_out)}. "
        f"Median {statistics.median(times):.1f} s per question, "
        f"slowest {max(times):.1f} s.",
        "",
        "## Required questions",
        "",
        *table(required),
        "",
        "## Extra questions",
        "",
        *table(extra),
        "",
        "## Held-out questions",
        "",
        "Written before tuning. One code rule was added after seeing H11; nothing else was changed "
        "because of these.",
        "",
        *table(held_out),
        "",
        "## Retrieval",
        "",
        *search,
        "",
    ]
    (HERE / "results.md").write_text("\n".join(report))
    (HERE / "results.json").write_text(json.dumps(rows, indent=2))
    readme = HERE.parent / "README.md"
    before, _, rest = readme.read_text().partition("<!-- results -->\n")
    after = rest.partition("<!-- end results -->")[2]
    summary = "\n".join([*report[2:4], "", *table(required)])
    readme.write_text(f"{before}<!-- results -->\n{summary}\n<!-- end results -->{after}")
    print(f"\nrequired {score(required)}, extra {score(extra)}, held out {score(held_out)}")


if __name__ == "__main__":
    main()
