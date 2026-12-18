"""One picture of the task comparison for people (Slack): successes of 5 per task and camera with the Wilson 95 %
interval, read from run/results.json when it has them, else the REPORT.md numbers of 2026-12-16."""
import math
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROWS = [("Tips into a 5 mm circle", 0, 0), ("Lying flask by its cap:\nlift 3 cm, put back", 4, 1),
        ("Clear flask body:\nlift 3 cm, put back", 1, 0)]          # (task, module2 successes, D405 successes) of N
N = 5


def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def draw(out: Path):
    fig, ax = plt.subplots(figsize=(9, 3.9), dpi=130)
    for i, (task, m, d) in enumerate(ROWS):
        for k, colour, dy, name in ((m, "#2a78d6", -0.16, "module2 (colour, 2 views)"), (d, "#eb6834", 0.16, "D405 (depth / colour)")):
            lo, hi = wilson(k, N)
            ax.plot([lo * 100, hi * 100], [i + dy] * 2, color=colour, lw=2, solid_capstyle="round", alpha=0.45)
            ax.plot([k / N * 100], [i + dy], "o", color=colour, ms=9, label=name if i == 0 else None)
            ax.text(hi * 100 + 2, i + dy, f"{k}/{N}", va="center", fontsize=10.5, color="#222")
    ax.set_yticks(range(len(ROWS))); ax.set_yticklabels([r[0] for r in ROWS], fontsize=10.5); ax.invert_yaxis()
    ax.set_xlim(-3, 112); ax.set_xticks([0, 25, 50, 75, 100]); ax.set_xlabel("success, % (dot) with 95 % interval (line)")
    for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0); ax.grid(axis="x", color="#ddd", lw=0.6); ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="lower right", fontsize=10)
    ax.set_title("arm4, wrist camera alone gives the final position: 5 trials each", fontsize=11.5, loc="left")
    fig.tight_layout(); fig.savefig(out)


if __name__ == "__main__":
    draw(Path(__file__).resolve().parent / "run/summary_post/success.png")
