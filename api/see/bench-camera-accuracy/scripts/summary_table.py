"""One picture of the camera accuracy comparison for people (Slack): horizontal error per method and target,
read from results/summary.csv-equivalent numbers in REPORT.md (2026-12-16 run). Green <= 5 mm, yellow 5-20, red > 20."""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

ROWS = [("Fixed front + side cameras", [182.8,182.0,87.8,163.0,85.0,168.2]),
        ("Fixed front + known height", [175.0,185.1,100.2,162.2,114.3,183.7]),
        ("Orbbec depth (fixed)", [None,None,614.0,None,681.5,None]),
        ("Wrist D405 depth, ~25 cm", [4.5,3.7,15.4,27.9,2.0,3.7]),
        ("Wrist D405 depth, ~12 cm", [2.1,5.6,11.7,51.8,3.2,1.7]),
        ("Wrist D405 colour, 2 views", [7.0,2.2,15.4,4.7,2.5,2.7]),
        ("Wrist module2 + known height", [1.1,1.2,16.8,11.7,6.0,3.3])]
COLS = ["Rack hole A","Rack hole B","Blue cap","Clear flask\n(see-through)","Pink cap","Table mark"]


def colour(v):
    return "#d9d9d9" if v is None else "#8fd19e" if v <= 5 else "#f6d77a" if v <= 20 else "#f19a8f"


def draw(out: Path, rows=ROWS, cols=COLS, fixed_rows=3):
    fig, ax = plt.subplots(figsize=(11, 4.6), dpi=130)
    ax.set_xlim(0, len(cols)); ax.set_ylim(0, len(rows)); ax.invert_yaxis(); ax.axis("off")
    for i, (name, vals) in enumerate(rows):
        ax.text(-0.05, i + 0.5, name, ha="right", va="center", fontsize=11)
        for j, v in enumerate(vals):
            ax.add_patch(plt.Rectangle((j + 0.03, i + 0.06), 0.94, 0.88, color=colour(v)))
            ax.text(j + 0.5, i + 0.5, "no depth" if v is None else f"{v:.0f}" if v >= 20 else f"{v:.1f}",
                    ha="center", va="center", fontsize=12, weight="bold" if v is not None and v <= 5 else None)
    for j, c in enumerate(cols):
        ax.text(j + 0.5, -0.15, c, ha="center", va="bottom", fontsize=10.5)
    ax.add_patch(plt.Rectangle((0, fixed_rows - 0.03), len(cols), 0.06, color="#444"))
    fig.suptitle("arm4 (left table): horizontal error in mm vs. the arm's own fingertip touch, mean of 5 frames",
                 fontsize=12, y=0.99)
    fig.text(0.5, 0.01, "green <= 5 mm   yellow 5-20 mm   red > 20 mm   grey: no estimate.   "
             "Fixed cameras (above the line) used their stored calibrations.", ha="center", fontsize=9.5, color="#333")
    plt.subplots_adjust(left=0.24, right=0.99, top=0.86, bottom=0.07)
    fig.savefig(out)


if __name__ == "__main__":
    draw(Path(__file__).resolve().parents[1] / "results/summary_post/accuracy_table.png")
