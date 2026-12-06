"""Validate the supplied riddles, prepare visual treatments, and export the dataset."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from PIL import Image

from benchmark.storage import stable_json, write_json

TOKEN = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class Item:
    id: str
    record: dict[str, Any]
    image: Path
    sha256: str
    source: str
    record_path: Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def item_order(item):
    return (0, int(item.id)) if item.id.isdecimal() else (1, item.id)


def source_group(record, *, known_online=False):
    source = record.get("source") or {}
    group = source.get("group")
    if group is not None:
        if group not in {"online", "human_designed"}:
            raise ValueError(f"unknown source group {group!r}")
        return group
    url = source.get("url")
    online = isinstance(url, str) and urlparse(url).scheme in ("http", "https")
    return "online" if online or known_online else "human_designed"


def validate_group(boxes, size):
    if not isinstance(boxes, list):
        raise ValueError("expected a list of bounding boxes")
    seen = set()
    for box in boxes:
        if not isinstance(box, dict):
            raise ValueError("expected a bounding-box object")
        identifier = box.get("box_id")
        if not isinstance(identifier, str) or not identifier or identifier in seen:
            raise ValueError("missing or duplicate bounding-box ID within a clue")
        seen.add(identifier)
        x, y, width, height = (box[key] for key in ("x", "y", "width", "height"))
        if any(type(v) not in (float, int) or not math.isfinite(v) for v in (x, y, width, height)):
            raise ValueError("nonfinite or nonnumeric box coordinates")
        if not (width > 0 and height > 0 and x >= 0 and y >= 0
                and x + width <= size[0] + 1e-7 and y + height <= size[1] + 1e-7):
            raise ValueError("bounding box falls outside the image")


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate field or choice label in JSON")
    return fields


def read_item(root, record_path):
    try:
        item_id = record_path.stem
        if not TOKEN.fullmatch(item_id):
            raise ValueError("invalid item ID")
        record = json.loads(record_path.read_text(), object_pairs_hook=unique_fields)
        image_info = record["image"]
        relative_image = Path(image_info["path"])
        if relative_image.is_absolute() or relative_image.parts[:1] != ("images",) or ".." in relative_image.parts:
            raise ValueError("image path must be under images/")
        image = root / relative_image
        if not image.resolve().is_relative_to((root / "images").resolve()):
            raise ValueError("image path escapes dataset")
        size = image_info["width"], image_info["height"]
        if any(type(n) is not int or n <= 0 for n in size):
            raise ValueError("image dimensions must be positive integers")
        with Image.open(image) as opened:
            if opened.size != size or opened.getexif().get(274, 1) != 1:
                raise ValueError("dimensions or image orientation do not match annotation coordinates")
            opened.load()
        question = record["problem"]
        choices = record["choices"]
        answer = record["answer"]
        if not isinstance(question, str) or not question.strip() or not isinstance(choices, dict) or len(choices) < 2:
            raise ValueError("invalid question or choices")
        if any(not key.strip() or not isinstance(text, str) or not text.strip() for key, text in choices.items()):
            raise ValueError("empty choice label or description")
        if answer["option"] not in choices or not isinstance(answer["idea"], str) or not answer["idea"].strip():
            raise ValueError("missing or invalid gold answer and rationale")
        validate_group(answer["bounding_boxes"], size)
        lures = record["ordered_deceptions"]
        if not isinstance(lures, list) or not lures:
            raise ValueError("expected at least one annotated misleading clue")
        clue_ids = set()
        for clue in lures:
            clue_id = str(clue["id"])
            if not TOKEN.fullmatch(clue_id) or clue_id in clue_ids:
                raise ValueError("invalid or duplicate clue ID")
            clue_ids.add(clue_id)
            if clue["intended_option"] not in choices or clue["intended_option"] == answer["option"]:
                raise ValueError("misleading target must be a different listed choice")
            if not isinstance(clue["deceptive_idea"], str) or not clue["deceptive_idea"].strip():
                raise ValueError("missing misleading clue rationale")
            validate_group(clue["bounding_boxes"], size)
        validate_group((record.get("neutral_evidence") or {}).get("bounding_boxes", []), size)
        known_online = item_id == "1" and question.strip().lower().rstrip("?") == "who is the killer"
        return Item(item_id, record, image, digest(image.read_bytes()), source_group(record, known_online=known_online), record_path)
    except (KeyError, ValueError, TypeError, OSError, AttributeError) as exc:
        raise ValueError(f"{record_path}: {exc}") from exc


def load_dataset(base="dataset", additions=()):
    items = {}
    for root in (Path(base), *(Path(path) for path in additions)):
        paths = sorted((root / "json").glob("*.json"))
        if not paths:
            raise ValueError(f"no annotation files under {root / 'json'}")
        for path in paths:
            item = read_item(root, path)
            if item.id in items:
                raise ValueError(f"duplicate item ID {item.id}: {items[item.id].record_path} and {path}")
            items[item.id] = item
    return sorted(items.values(), key=item_order)


def import_items(destination, incoming):
    """Validate a whole incoming directory before committing its immutable records."""
    destination = Path(destination)
    incoming = Path(incoming)
    existing = {item.id: item for item in load_dataset(destination)} if any((destination / "json").glob("*.json")) else {}
    new = load_dataset(incoming)
    result = []
    for item in new:
        previous = existing.get(item.id)
        if previous and (item.sha256 != previous.sha256 or item.record != previous.record):
            raise ValueError(f"item {item.id} already exists with different content")
        target = destination / item.record["image"]["path"]
        if target.exists() and digest(target.read_bytes()) != item.sha256:
            raise ValueError(f"image collision: {target}")
        if not previous:
            result.append(item)
    image_digests = {}
    for item in result:
        path = item.record["image"]["path"]
        if path in image_digests and item.sha256 != image_digests[path]:
            raise ValueError(f"image collision inside import: {path}")
        image_digests[path] = item.sha256
    for item in result:
        target = destination / item.record["image"]["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            temporary = target.with_name(target.name + ".tmp")
            shutil.copyfile(item.image, temporary)
            temporary.replace(target)
        record = destination / "json" / item.record_path.name
        record.parent.mkdir(parents=True, exist_ok=True)
        write_json(record, item.record)
    return [item.id for item in result]


def export_record(item):
    record = item.record
    source = record.get("source") or {}
    neutral = record.get("neutral_evidence")
    return {
        "id": item.id,
        "image": {"bytes": item.image.read_bytes(), "path": item.image.name},
        "image_width": record["image"]["width"],
        "image_height": record["image"]["height"],
        "image_sha256": item.sha256,
        "question": record["problem"],
        "choices": [{"label": label, "text": text} for label, text in record["choices"].items()],
        "answer": {"option": record["answer"]["option"], "rationale": record["answer"]["idea"],
                   "boxes": record["answer"]["bounding_boxes"]},
        "misleading_clues": [{"id": str(c["id"]), "target": c["intended_option"],
                              "rationale": c["deceptive_idea"], "boxes": c["bounding_boxes"]}
                             for c in record["ordered_deceptions"]],
        "neutral_boxes": neutral["bounding_boxes"] if neutral else None,
        "source_group": item.source,
        "source_url": source.get("url"),
        "source_family": source.get("family"),
        "source_license": source.get("license"),
        "redistribution_status": source.get("redistribution_status") or "unverified",
        "is_ai_generated": record.get("is_ai_generated"),
        "annotation_json": stable_json(record),
    }


def export_hf(items, output_dir):
    """Write one evaluation Parquet file with a native Hugging Face Image field."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    text = pa.string()
    int32 = pa.int32()
    box = pa.struct({"box_id": text, **{key: pa.float64() for key in ("x", "y", "width", "height")}})
    fields = {
        "id": text,
        "image": pa.struct({"bytes": pa.binary(), "path": text}),
        "image_width": int32,
        "image_height": int32,
        "image_sha256": text,
        "question": text,
        "choices": pa.list_(pa.struct({"label": text, "text": text})),
        "answer": pa.struct({"option": text, "rationale": text, "boxes": pa.list_(box)}),
        "misleading_clues": pa.list_(pa.struct({"id": text, "target": text, "rationale": text, "boxes": pa.list_(box)})),
        "neutral_boxes": pa.list_(box),
        "source_group": text,
        "source_url": text,
        "source_family": text,
        "source_license": text,
        "redistribution_status": text,
        "is_ai_generated": pa.bool_(),
        "annotation_json": text,
    }
    schema = pa.schema(fields).with_metadata({"huggingface": stable_json({"info": {"features": {
        name: {"_type": "Image"} if name == "image" else hf_feature(field)
        for name, field in fields.items()
    }}})})
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    final_path = output / "test-00000-of-00001.parquet"
    pending = final_path.with_suffix(".tmp")
    items = tuple(items)
    records = []
    with pq.ParquetWriter(pending, schema, compression="zstd") as writer:
        for start in range(0, len(items), 8):
            rows = [export_record(item) for item in items[start:start + 8]]
            writer.write_table(pa.Table.from_pylist(rows, schema=schema))
            records.extend({key: row[key] for key in
                            ("id", "source_group", "source_url", "source_license", "redistribution_status")}
                           for row in rows)
    pending.replace(final_path)
    status = (output.parent if output.name == "data" else output) / "redistribution.csv"
    pending = status.with_suffix(".tmp")
    with pending.open("w", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=("id", "source_group", "source_url", "source_license", "redistribution_status"))
        writer.writeheader()
        writer.writerows(records)
    pending.replace(status)
    return final_path


def hf_feature(field):
    """Construct standard Datasets feature metadata from an Arrow type."""
    import pyarrow as pa

    if pa.types.is_list(field):
        return {"_type": "List", "feature": hf_feature(field.value_type)}
    if pa.types.is_struct(field):
        return {entry.name: hf_feature(entry.type) for entry in field}
    return {"_type": "Value", "dtype": "bool" if pa.types.is_boolean(field) else str(field)}
