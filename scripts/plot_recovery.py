"""Plot verified per-model first-look scores before and after recovery."""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

data, output = map(Path, sys.argv[1:])
with data.open(newline="") as stream:
    rows = [row for row in csv.DictReader(stream) if row["scope"] == "first look"]
rows.sort(key=lambda row: int(row["recovered_correct"]) / int(row["replies"]))
primary = [100 * int(row["primary_correct"]) / int(row["replies"]) for row in rows]
recovered = [100 * int(row["recovered_correct"]) / int(row["replies"]) for row in rows]
labels = [row["model"].split("/", 1)[-1] for row in rows]
levels = range(len(rows))

fig, ax = plt.subplots(figsize=(8, 4.8), layout="constrained")
ax.hlines(levels, primary, recovered, color="#7C8393", linewidth=2)
ax.scatter(recovered, levels, color="#007873", s=50, label="After choice recovery", zorder=3)
changed = [(x, y) for x, y, end in zip(primary, levels, recovered) if x != end]
if changed:
    xs, ys = zip(*changed)
    ax.scatter(xs, ys, facecolors="white", edgecolors="#273F64", s=38,
               label="Primary score where changed", zorder=4)
ax.set(yticks=list(levels), yticklabels=labels, xlabel="Correct first-look replies (%)",
       xlim=(0, 100), title="First-look accuracy by model")
ax.grid(axis="x", color="#E4E7ED")
ax.spines[["top", "right", "left"]].set_visible(False)
ax.tick_params(axis="y", length=0)
ax.legend(loc="lower right", frameon=False)
fig.savefig(output)
