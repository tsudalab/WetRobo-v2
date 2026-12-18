"""Score find_api on fixed questions: is a right entry first, in the top five, in the top ten?

    python3 admin/find_api_eval/run.py              # the search as it is
    python3 admin/find_api_eval/run.py --show       # and each question's first answer

questions.json: "en" (requests a member would type, in English), "rare" (units no entry page lists under
"Start here"), "hook" (the first paragraph of scripts that duplicated an existing unit on 2026-12-02), "neg"
(nothing in the lab does it). "accept" lists the entries that count as right. The questions were written on
2026-12-02 by the operator's session after it had read the entry pages, so they favour words those pages use;
real queries are in state/find_api.jsonl since that day. Results and the comparison with embeddings and with an
LLM choosing: docs/FIND_API.md."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hub import apis  # noqa: E402


def norm(s: str) -> str:
    return s.replace("-", "_").lower()


def right(hit: dict, accept: list) -> bool:
    name, path = norm(hit["name"]), hit.get("path", "")
    return any(norm(a) == name or f"/{a}/" in path or path.endswith(f"/{a}.py") for a in accept)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    entries = apis.build()
    questions = json.loads((Path(__file__).parent / "questions.json").read_text())
    ranks, tops = {}, {"pos": [], "neg": []}
    for q in questions:
        hits = apis.search(q["query"], limit=10, entries=entries)["results"]
        top = hits[0]["score"] if hits else 0.0
        if q["lang"] == "neg":
            tops["neg"].append(top)
            continue
        tops["pos"].append(top) if q["lang"] == "en" else None
        rank = next((i + 1 for i, h in enumerate(hits) if right(h, q["accept"])), None)
        ranks.setdefault(q["lang"], []).append(rank)
        if args.show:
            print(f"{q['id']:6} rank {rank or '-':>2}  first: {hits[0]['name'] if hits else '-':40} | {q['query'][:70]}")
    for lang, rs in ranks.items():
        n = len(rs)
        print(f"{lang:5} n={n:2}  first {sum(r == 1 for r in rs) / n:.2f}  top5 {sum(bool(r) and r <= 5 for r in rs) / n:.2f}  "
              f"top10 {sum(bool(r) for r in rs) / n:.2f}")
    pos, neg = tops["pos"], tops["neg"]
    auc = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))
    print(f"telling 'nothing exists' apart by the top score (AUC): {auc:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
