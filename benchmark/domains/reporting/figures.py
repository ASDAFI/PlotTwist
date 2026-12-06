"""Render annotation counts, treatment examples, and archived outcomes."""

import os
import shutil
from collections import Counter

from benchmark.storage import load


def render_annotation_distributions(path, data_dir, manifest, annotations=None):
    os.environ.setdefault("MPLCONFIGDIR", str(path.parent / ".matplotlib-cache"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    groups = {"Online riddles": [], "Human-designed scenarios": []}
    for item in manifest["items"]:
        source = "Online riddles" if item["source"] == "online" else "Human-designed scenarios"
        record = annotations[item["item_id"]] if annotations is not None else load(
            data_dir / "json" / f"{item['item_id']}.json", {})
        groups[source].append(record)

    fig, axes = plt.subplots(2, 3, figsize=(9, 4.5), layout="constrained", sharex="col", sharey="col")
    titles = ("Misleading clues per riddle", "Boxes per misleading clue", "Diagnostic boxes per riddle")
    omitted, maxima = [], [0, 0, 0]
    for axes_row, (source, records) in zip(axes, groups.items()):
        values = (
            [len(record["ordered_deceptions"]) for record in records],
            [len(clue["bounding_boxes"]) for record in records for clue in record["ordered_deceptions"]],
            [len(record["answer"]["bounding_boxes"]) for record in records],
        )
        for column, (ax, counts) in enumerate(zip(axes_row, values)):
            frequency = Counter(counts)
            zero = frequency.pop(0, 0)
            if zero:
                detail = ("had no misleading clue", "had no annotated box", "had no diagnostic box")[column]
                unit = "misleading clue" if column == 1 else "riddle"
                group = "online" if source == "Online riddles" else "human-designed"
                noun = unit if zero == 1 else unit + "s"
                number = "One" if zero == 1 else str(zero)
                omitted.append(f"{number} {group} {noun} {detail}")
            maxima[column] = max(maxima[column], max(frequency, default=0))
            positions = sorted(frequency)
            ax.bar(positions, [frequency[x] for x in positions], color="#007873")
            ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
            ax.spines[["top", "right"]].set_visible(False)
        axes_row[0].set_ylabel(f"{source} ({len(records)})", fontsize=9)
    for ax, title, largest in zip(axes[0], titles, maxima):
        ax.set_title(title, fontsize=10)
        ax.set_xlim(0.5, max(largest, 1) + 0.5)
        ax.set_xticks(range(1, largest + 1, max(1, largest // 10)))
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return ("Only positive counts are plotted. " + ". ".join(omitted) + ".") if omitted else ""


def render_panel_example(output_dir, run_dir, manifest):
    item = next((record for record in manifest.get("items", []) if record["item_id"] == "6"), None)
    if not item or not item.get("panel_pairs"):
        return False
    pair = item["panel_pairs"][0]
    manifest_dir = run_dir / "stimuli" if (run_dir / "stimuli" / "stimuli-manifest.json").is_file() else run_dir
    for role in ("control", "active"):
        src = manifest_dir / item["conditions"][pair[role]]["path"]
        shutil.copyfile(src, output_dir / f"riddle-6-panel-{role}.png")
    return True


def legacy_chart(counts, path):
    """Show the original follow-up outcomes within their distinct starting groups."""
    os.environ.setdefault("MPLCONFIGDIR", str(path.parent / ".matplotlib-cache"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    prior_correct = counts["prior_correct"]
    prior_wrong = counts["pairs"] - prior_correct
    figure, axis = plt.subplots(figsize=(6.4, 2.12), layout="constrained")
    rows = (
        (f"Initially incorrect\nDiagnostic assignment (n={prior_wrong:,})",
         (counts["corrections"], "corrected"), (prior_wrong - counts["corrections"], "still incorrect")),
        (f"Initially correct\nMisleading assignment (n={prior_correct:,})",
         (prior_correct - counts["regressions"], "still correct"), (counts["regressions"], "regressed")),
    )
    for y, (label, correct, incorrect) in enumerate(rows):
        total = correct[0] + incorrect[0]
        left = 0.0
        for (count, name), color in zip((correct, incorrect), ("#006A66", "#9A452D")):
            share = count / total
            axis.barh(y, share, left=left, height=0.48, color=color)
            axis.text(left + share / 2, y, f"{count:,} {name}", color="white",
                      va="center", ha="center", fontsize=9, fontweight="semibold")
            left += share
    axis.set(xlim=(0, 1), ylim=(1.58, -0.58), yticks=range(len(rows)),
             yticklabels=[row[0] for row in rows], xlabel="Share of completed pairs within each starting group")
    axis.xaxis.set_major_formatter(PercentFormatter(1))
    axis.set_xticks((0, 0.25, 0.5, 0.75, 1))
    axis.tick_params(axis="y", length=0)
    axis.tick_params(axis="both", labelsize=9)
    axis.spines[["top", "right", "left"]].set_visible(False)
    figure.savefig(path, metadata={"CreationDate": None, "ModDate": None})
    plt.close(figure)
