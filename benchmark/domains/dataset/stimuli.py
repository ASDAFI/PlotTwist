"""Render clean, marked, neutral, and panel stimulus images."""

import itertools
import math
from pathlib import Path

from PIL import Image, ImageDraw

from benchmark.storage import stable_json, write_json
from benchmark.domains.dataset.annotations import digest

Box = tuple[int, int, int, int]
OUTLINE = "#d92424"
STROKE = 3
ZOOM_IDS = ("1", "2", "6", "9", "20", "37", "39", "44", "48", "49", "77", "78")
LAYOUT_REVIEW_FIELDS = ("neutral", "candidate_coverage", "cue_preserved")


def pixel_boxes(boxes, size):
    width, height = size
    return [
        (math.floor(box["x"]), math.floor(box["y"]),
         min(width, math.ceil(box["x"] + box["width"])),
         min(height, math.ceil(box["y"] + box["height"])))
        for box in boxes
    ]


def cue_groups(record, size):
    groups = {"diagnostic": (record["answer"]["bounding_boxes"], None)}
    for clue in record["ordered_deceptions"]:
        groups[f"misleading:{clue['id']}"] = clue["bounding_boxes"], clue["intended_option"]
    return {condition: (pixel_boxes(boxes, size), target) for condition, (boxes, target) in groups.items()}


def box_size(box):
    return box[2] - box[0], box[3] - box[1]


def box_center(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def overlap(left, right):
    return left[0] < right[2] and right[0] < left[2] and left[1] < right[3] and right[1] < left[3]


def contains(outer, inner):
    return outer[0] <= inner[0] and outer[1] <= inner[1] and outer[2] >= inner[2] and outer[3] >= inner[3]


def resize_box(box, size, image_size):
    cx, cy = box_center(box)
    width, height = size
    x = min(max(0, math.floor(cx - width / 2)), image_size[0] - width)
    y = min(max(0, math.floor(cy - height / 2)), image_size[1] - height)
    return x, y, x + width, y + height


def linked_boxes(active, neutral, image_size, forbidden):
    """Match spatially, expanding around existing human sites. No new sites are chosen."""
    if len(active) != len(neutral):
        return None
    # Match the nearest available pair first. Refuse expansion that adds a different cue.
    nearest = sorted(
        (math.dist(box_center(a), box_center(n)), i, j)
        for (i, a), (j, n) in itertools.product(enumerate(active), enumerate(neutral))
    )
    unused_active, unused_neutral = set(range(len(active))), set(range(len(neutral)))
    pairs = {}
    for _, i, j in nearest:
        if i in unused_active and j in unused_neutral:
            pairs[j] = active[i]
            unused_active.remove(i)
            unused_neutral.remove(j)
    fitted_active, fitted_neutral = [], []
    for j, neutral_box in enumerate(neutral):
        active_box = pairs[j]
        footprint = tuple(map(max, zip(box_size(active_box), box_size(neutral_box))))
        fitted_active.append(resize_box(active_box, footprint, image_size))
        fitted_neutral.append(resize_box(neutral_box, footprint, image_size))
    if any(overlap(n, cue) for n in fitted_neutral for cue in forbidden):
        return None
    if any(overlap(a, cue) and not overlap(pairs[j], cue)
           for j, a in enumerate(fitted_active) for cue in forbidden):
        return None
    if any(not contains(a, pairs[j]) or not contains(n, neutral[j])
           for j, (a, n) in enumerate(zip(fitted_active, fitted_neutral))):
        return None
    return fitted_active, fitted_neutral


def standardized_layouts(groups, neutral, image_size):
    """Choose one common neutral layout, retaining unmatched treatments as curated."""
    if not neutral:
        return {}, []
    all_cues = [box for boxes, _ in groups.values() for box in boxes]
    candidates = {}
    for name, (boxes, _) in groups.items():
        if boxes and len(boxes) == len(neutral):
            fitted = linked_boxes(boxes, neutral, image_size, all_cues)
            if fitted is not None:
                candidates[name] = fitted
    if not candidates:
        return {}, neutral
    # Try the neutral footprints actually obtained. A comparison may reuse that exact
    # neutral if its active windows can be brought to those footprints safely.
    ranked = []
    for preferred, (_, common_neutral) in candidates.items():
        matched = {}
        for case, (case_boxes, _) in groups.items():
            if not case_boxes or len(case_boxes) != len(common_neutral):
                continue
            fit = linked_boxes(case_boxes, common_neutral, image_size, all_cues)
            if fit and fit[1] == common_neutral:
                matched[case] = fit[0]
        area = sum(math.prod(box_size(b)) for b in common_neutral)
        ranked.append((len(matched), preferred == "diagnostic", -area, matched, common_neutral))
    _, _, _, matched, common_neutral = max(ranked, key=lambda row: row[:3])
    return matched, common_neutral


def render_outline(image, boxes):
    outlined = image.copy()
    draw = ImageDraw.Draw(outlined)
    for left, top, right, bottom in boxes:
        draw.rectangle((left, top, right - 1, bottom - 1), outline=OUTLINE, width=STROKE)
    return outlined


def render_panels(image, boxes):
    """Put crops in white margins with a same-size, same-outline placebo."""
    outlines = render_outline(image, boxes)
    width, height = image.size
    gap = max(1, min(12, min(width, height) // 10))
    panel = max(8, min(160, round(min(width, height) / 4), max(width, height) - 2 * gap))
    slot = panel + gap
    horizontal, vertical = (width - gap) // slot, (height - gap) // slot
    capacities = [max(horizontal, 1), vertical, horizontal, vertical]
    origin = slot + gap
    layers = max(1, math.ceil(len(boxes) / sum(capacities)))
    margin = origin * layers
    placebo = Image.new("RGB", (width + margin * 2, height + margin * 2), "white")
    placebo.paste(outlines, (margin, margin))
    active = placebo.copy()
    draw = ImageDraw.Draw(active)
    assignments = [[] for _ in capacities]
    for box in sorted(boxes, key=box_center):
        x, y = box_center(box)
        by_distance = sorted(range(4), key=lambda edge: ((y, width - x, height - y, x)[edge], edge))
        side = next(edge for edge in by_distance if len(assignments[edge]) < capacities[edge] * layers)
        assignments[side].append(box)
    for side, members in enumerate(assignments):
        axis = 0 if side in (0, 2) else 1
        for index, box in enumerate(sorted(members, key=lambda b: box_center(b)[axis])):
            layer, position = divmod(index, capacities[side])
            offset = gap + position * slot
            level = gap + layer * origin
            x, y = (
                (margin + offset, margin - panel - level),
                (margin + width + level, margin + offset),
                (margin + offset, margin + height + level),
                (margin - panel - level, margin + offset),
            )[side]
            bw, bh = box_size(box)
            expanded = resize_box(box, (min(width, 2 * bw), min(height, 2 * bh)), image.size)
            interior = max(1, panel - 8)
            crop = image.crop(expanded)
            scale = interior / max(crop.size)
            crop = crop.resize(tuple(max(1, round(side * scale)) for side in crop.size), Image.Resampling.LANCZOS)
            active.paste(crop, (x + (panel - crop.width) // 2, y + (panel - crop.height) // 2))
            draw.rectangle((x, y, x + panel - 1, y + panel - 1), outline=OUTLINE, width=STROKE)
    return active, placebo


def save_stimulus(image, output, item_id, condition, boxes, target):
    image.info.clear()
    identity = digest(f"{item_id}/{condition}".encode())[:24]
    temporary = output / "stimuli" / f".{identity}.tmp"
    image.save(temporary, format="PNG", compress_level=3)
    sha256 = digest(temporary.read_bytes())
    relative = Path("stimuli") / f"{sha256}.png"
    target_path = output / relative
    temporary.replace(target_path)
    return {"path": relative.as_posix(), "sha256": sha256, "target": target, "boxes": boxes}


def layout_approval(decision, layout_sha256):
    return (
        isinstance(decision, dict)
        and decision.get("layout_sha256") == layout_sha256
        and all(decision.get(field) is True for field in LAYOUT_REVIEW_FIELDS)
    )


def comparison_record(name, groups, neutral, matched, cases, decision, annotation_hash):
    original, target = groups[name]
    reasons = []
    key = None
    if not original:
        reasons.append("missing_active_boxes")
    if not neutral:
        reasons.append("missing_neutral_boxes")
    elif len(original) != len(neutral):
        reasons.append("box_count_mismatch")
    if not reasons and name not in matched:
        reasons.append("one_shared_neutral_could_not_be_standardized_safely")
    if not reasons:
        key = digest(stable_json([annotation_hash, name, cases[name]["sha256"], cases["neutral"]["sha256"]]).encode())
        if not layout_approval(decision, key):
            reasons.append("human_layout_validation_unavailable")
    return {"eligible": not reasons, "geometrically_matched": name in matched, "reasons": reasons,
            "neutral": "neutral", "target": target, "layout_sha256": key}


def prepare_item_stimuli(item, output, reviews):
    record = item.record
    with Image.open(item.image) as source:
        image = source.convert("RGB")
    groups = cue_groups(record, image.size)
    neutral = pixel_boxes((record.get("neutral_evidence") or {}).get("bounding_boxes", []), image.size)
    matched, common_neutral = standardized_layouts(groups, neutral, image.size)
    cases = {"clean": save_stimulus(image.copy(), output, item.id, "clean", [], None)}
    if neutral:
        cases["neutral"] = save_stimulus(render_outline(image, common_neutral), output, item.id, "neutral", common_neutral, None)
    for name, (original, target) in groups.items():
        if original:
            boxes = matched.get(name, original)
            cases[name] = save_stimulus(render_outline(image, boxes), output, item.id, name, boxes, target)
    annotation_hash = digest(stable_json(record).encode())
    comparisons = {
        name: comparison_record(name, groups, neutral, matched, cases, reviews.get(name), annotation_hash)
        for name in groups
    }
    panel_pairs = []
    if item.id in ZOOM_IDS and "diagnostic" in cases:
        active, control = render_panels(image, cases["diagnostic"]["boxes"])
        panel_pair = {"active": "diagnostic:panel", "control": "diagnostic:panel-control"}
        for label, edited in ((panel_pair["active"], active), (panel_pair["control"], control)):
            cases[label] = save_stimulus(edited, output, item.id, label, cases["diagnostic"]["boxes"], None)
        panel_pairs.append(panel_pair)
    family = (record.get("source") or {}).get("family") or item.sha256
    return {"item_id": item.id, "source": item.source, "source_family": family, "source_image_sha256": item.sha256,
            "question": record["problem"], "choices": record["choices"], "gold": record["answer"]["option"],
            "conditions": cases, "comparisons": comparisons, "panel_pairs": panel_pairs}


def prepare_stimuli(items, output_dir, reviews=None):
    output = Path(output_dir)
    (output / "stimuli").mkdir(parents=True, exist_ok=True)
    reviews = reviews or {}
    manifest = {"schema_version": 1, "items": [
        prepare_item_stimuli(item, output, reviews.get(item.id, {})) for item in items
    ]}
    write_json(output / "stimuli-manifest.json", manifest)
    return manifest
