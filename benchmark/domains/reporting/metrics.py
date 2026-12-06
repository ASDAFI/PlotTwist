"""Compute controlled-study outcomes, paired effects, and token usage."""

import random
import statistics
from collections import Counter, defaultdict


def outcome(name, answer, gold, target):
    if answer is None:
        return "invalid"
    if answer == gold:
        return "correct"
    if name.startswith("misleading:") and answer == target:
        return "target"
    return "other"


def paired_observations(items, result_rows, ratings, *, include_all_neutrals=False):
    """Keep paired outcomes and the eligibility that supports each interpretation."""
    complete = {}
    for row in result_rows:
        if row["status"] == "completed":
            key = row["item_id"], row["model"], row["trial"], row["condition"]
            if key in complete:
                raise ValueError(f"Multiple completed responses for {key}")
            complete[key] = row
    disputed = set(ratings.get("gold_disputed_ids", []))
    accepted = ratings.get("accepted_targets", {})
    baseline_rows, observations = [], []
    for (item_id, model, trial, condition), first in sorted(complete.items()):
        if condition != "baseline" or item_id in disputed:
            continue
        item = items[item_id]
        gold, first_choice = item["gold"], first["answer"]
        # A named lure can be scored on the clean image even when it has no renderable box.
        targets = {clue.get("target") for name, clue in item["comparisons"].items()
                   if name.startswith("misleading:")}
        baseline_rows.append({"item_id": item_id, "model": model, "trial": trial,
                              "outcome": outcome("misleading:baseline", first_choice, gold,
                                                 first_choice if first_choice in targets - {None} else None)})
        for active, comparison in item["comparisons"].items():
            pair_name = comparison.get("neutral", "neutral")
            target = comparison.get("target")
            at_risk = first_choice == gold if active.startswith("misleading:") else first_choice not in (None, gold)
            validated = accepted.get(f"{item_id}:{active.split(':', 1)[-1]}") == target and target is not None
            for neutral_name, contrast, included in (
                (pair_name, "matched", comparison["eligible"]),
                (pair_name, "geometry", comparison.get("geometrically_matched", comparison["eligible"])),
                (pair_name, "first-trial-neutral", include_all_neutrals and trial == 1
                 and (active == "diagnostic" or target is not None)),
                ("repeat", "active-versus-repeat", True),
            ):
                if not included or (contrast == "matched" and active.startswith("misleading:") and not validated):
                    continue
                treated = complete.get((item_id, model, trial, active))
                control = complete.get((item_id, model, trial, neutral_name))
                if treated is None or control is None:
                    continue
                event = "target" if active.startswith("misleading:") else "correct"
                observations.append(make_pair(item, first, treated, control, active, contrast,
                                              target, event, at_risk, validated))
        for active, control in panel_comparisons(item):
            treated = complete.get((item_id, model, trial, active))
            comparison_row = complete.get((item_id, model, trial, control))
            if treated and comparison_row:
                annotation = item["conditions"].get(active, {})
                target = annotation.get("target")
                observations.append(make_pair(item, first, treated, comparison_row, active,
                                              "panel-versus-outline", target, "correct", True, False))
        neutral = complete.get((item_id, model, trial, "neutral"))
        repeat = complete.get((item_id, model, trial, "repeat"))
        if repeat:
            observations.append(make_pair(item, first, repeat, first, "repeat", "repeat-versus-first",
                                          None, "correct", True, False))
        if neutral and repeat:
            observations.append(make_pair(item, first, neutral, repeat, "neutral", "neutral-versus-repeat",
                                          None, "correct", True, False))
    return baseline_rows, observations


def panel_comparisons(item):
    """Pair a magnification render with the same canvas and source outlines."""
    conditions = item["conditions"]
    for condition in conditions:
        if condition.endswith(":panel"):
            control = condition.removesuffix(":panel") + ":panel-control"
            if control in conditions:
                yield condition, control


def make_pair(item, first, treated, control, active, contrast, target, event, at_risk, validated):
    if treated["history_id"] != first["history_id"] or control["history_id"] != first["history_id"]:
        raise ValueError(f"History mismatch for {first['item_id']} {first['model']} {first['trial']}")
    treated_outcome = outcome(active, treated["answer"], item["gold"], target)
    control_outcome = outcome(active, control["answer"], item["gold"], target)
    return {
        "item_id": first["item_id"], "model": first["model"], "trial": first["trial"],
        "family": item.get("source_family") or first["item_id"], "condition": active,
        "endpoint": "lure" if active.startswith("misleading:") else "diagnostic",
        "contrast": contrast, "baseline_correct": first["answer"] == item["gold"],
        "at_risk": at_risk, "treated": treated_outcome, "control": control_outcome, "event": event,
        "baseline_choice": first["answer"], "active_choice": treated["answer"], "control_choice": control["answer"],
        "difference": int(at_risk and treated_outcome == event) - int(at_risk and control_outcome == event),
        "target_validated": bool(validated),
    }


def common_pairs(observations, scheduled_models):
    """Retain matching item, clue, and trial cells across the scheduled models."""
    models_by_cell = defaultdict(set)
    for row in observations:
        cell = row["item_id"], row["condition"], row["trial"]
        models_by_cell[cell].add(row["model"])
    common = {cell for cell, models in models_by_cell.items() if models.issuperset(scheduled_models)}
    return [row for row in observations if (row["item_id"], row["condition"], row["trial"]) in common]


def summarize_pairs(observations, scheduled_models, *, uncertainty=True):
    """Average trials within clues, clues within model and item, then weight models equally."""
    clue_values, model_values, item_values = defaultdict(list), defaultdict(list), defaultdict(list)
    used = common_pairs(observations, scheduled_models)
    families = {row["item_id"]: row["family"] for row in used}
    for row in used:
        clue_values[row["item_id"], row["model"], row["condition"]].append(row["difference"])
    for (item, model, _), values in clue_values.items():
        model_values[item, model].append(statistics.mean(values))
    for (item, _), values in model_values.items():
        item_values[item].append(statistics.mean(values))
    clusters = defaultdict(list)
    for item, values in item_values.items():
        clusters[families[item]].append(statistics.mean(values))
    counts = {
        "items": len(item_values), "pairs": len(used), "at_risk": sum(r["at_risk"] for r in used),
        "observed_items": len({row["item_id"] for row in observations}),
        "observed_pairs": len(observations), "families": len(clusters),
    }
    for branch in ("treated", "control"):
        counts[f"{branch}_events"] = sum(r["at_risk"] and r.get("event") == r.get(branch) for r in used)
    if not clusters:
        return {**counts, "value": None, "interval": None}
    values = [clusters[family] for family in sorted(clusters)]
    total = len(item_values)
    avg = 100 * sum(map(sum, values)) / total
    rng = random.Random(20261119)
    interval = None
    if uncertainty and len(values) > 1:
        replicates = []
        for _ in range(10_000):
            draw = rng.choices(values, k=len(values))
            replicates.append(100 * sum(map(sum, draw)) / sum(map(len, draw)))
        replicates.sort()
        interval = [replicates[249], replicates[9749]]
    return {**counts, "value": avg, "interval": interval}


def paired_trial_coverage(planned, responses):
    """Count fresh first-answer histories and complete branch sets by trial."""
    scheduled, completed = defaultdict(set), defaultdict(set)
    for row in planned:
        scheduled[row["trial"], row["model"], row["item_id"]].add(row["condition"])
    for row in responses:
        if row["status"] == "completed":
            completed[row["trial"], row["model"], row["item_id"]].add(row["condition"])
    report = defaultdict(Counter)
    for key, conditions in scheduled.items():
        trial = report[key[0]]
        answered = completed[key]
        trial["scheduled_histories"] += "baseline" in conditions
        trial["first_answers"] += "baseline" in answered
        trial["completed_histories"] += "baseline" in conditions and conditions <= answered
        trial["both_hint_directions"] += (
            {"baseline", "diagnostic"} <= answered and any(arm.startswith("misleading:") for arm in answered)
        )
    return dict(report)


def study_metrics(manifest, rows, ratings, plan):
    items = {item["item_id"]: item for item in manifest.get("items", [])}
    baseline, pairs = paired_observations(items, rows, ratings, include_all_neutrals=True) if items else ([], [])
    planned = plan.get("tasks", [])
    planned_by_arm = Counter(row["condition"] for row in planned)
    completed_by_arm = Counter(row["condition"] for row in rows if row["status"] == "completed")
    plan_models = [model for model in plan.get("models", []) if isinstance(model, str)]
    scheduled_models = set(plan_models) or {row["model"] for row in planned or rows}
    by_model = defaultdict(Counter)
    baseline_trials = defaultdict(lambda: defaultdict(Counter))
    for row in baseline:
        by_model[row["model"]][row["outcome"]] += 1
        baseline_trials[row["trial"]][row["model"]][row["outcome"]] += 1
    all_neutrals = [row for row in pairs if row["contrast"] == "first-trial-neutral"]
    repeat_pairs = common_pairs(
        [row for row in pairs if row["contrast"] == "repeat-versus-first" and row["trial"] == 1
         and row["baseline_choice"] is not None and row["active_choice"] is not None], scheduled_models
    )
    clean_repeat = {"pairs": len(repeat_pairs), "items": len({row["item_id"] for row in repeat_pairs}),
                    "switched": sum(row["baseline_choice"] != row["active_choice"] for row in repeat_pairs)}
    pooled_neutral = {
        endpoint: conditional_hint_rates(common_pairs(
            [row for row in all_neutrals if row["endpoint"] == endpoint], scheduled_models
        ))
        for endpoint in ("diagnostic", "lure")
    }
    effects, destinations, model_effects = {}, {}, defaultdict(lambda: defaultdict(dict))
    labels = ("matched", "geometry", "active-versus-repeat", "panel-versus-outline",
              "neutral-versus-repeat", "repeat-versus-first")
    for label in labels:
        effects[label] = {}
        destinations[label] = {}
        for endpoint in ("diagnostic", "lure"):
            data = [r for r in pairs if r["contrast"] == label and r["endpoint"] == endpoint]
            effects[label][endpoint] = summarize_pairs(data, scheduled_models)
            model_pairs = defaultdict(list)
            for row in data:
                model_pairs[row["model"]].append(row)
            for model, own in model_pairs.items():
                estimate = summarize_pairs(own, {model}, uncertainty=False)
                model_effects[model][label][endpoint] = estimate
            common = common_pairs(data, scheduled_models)
            if label == "geometry":
                # Count paired events on the same at-risk histories as the marginal totals.
                outcomes = {(True, False): "active_only", (False, True): "neutral_only",
                            (True, True): "both", (False, False): "neither"}
                effects[label][endpoint]["joint_events"] = Counter(
                    outcomes[r["treated"] == r["event"], r["control"] == r["event"]]
                    for r in common if r["at_risk"]
                )
            destinations[label][endpoint] = {
                arm: dict(Counter(r[arm] for r in common if r["at_risk"])) for arm in ("treated", "control")
            }
    validated_effect = effects["matched"]["lure"]
    geometry = Counter()
    for item in items.values():
        for condition, comparison in item["comparisons"].items():
            effect_name = "lure" if condition.startswith("misleading:") else "diagnostic"
            geometry[f"{effect_name}_proposed"] += 1
            geometry[f"{effect_name}_eligible"] += bool(comparison["eligible"])
            geometry[f"{effect_name}_geometry"] += bool(comparison.get("geometrically_matched", comparison["eligible"]))
    invalid = Counter(row["condition"] for row in rows
                      if row["status"] == "completed" and row["answer"] is None)
    failed = Counter(row["condition"] for row in rows if row["status"] in {"missing", "blocked"})
    coverage = defaultdict(Counter)
    for row in planned:
        coverage[row["model"]]["planned"] += 1
    for row in rows:
        state = row["status"]
        if state in {"completed", "missing", "blocked"}:
            coverage[row["model"]]["completed" if state == "completed" else "failed"] += 1
    for model, count in coverage.items():
        count["pending"] = max(0, count["planned"] - count["completed"] - count["failed"])
    transitions = Counter((r["contrast"], r["endpoint"], r["baseline_choice"], r["active_choice"], r["control_choice"])
                          for r in pairs)
    transition_rows = [
        {"contrast": contrast, "endpoint": endpoint, "baseline_choice": first,
         "active_choice": active, "control_choice": control, "count": count}
        for (contrast, endpoint, first, active, control), count in sorted(transitions.items(), key=lambda row: str(row[0]))
    ]
    return {"baseline": dict(by_model), "baseline_trials": baseline_trials, "pooled_neutral": pooled_neutral,
            "first_trial_clean_repeat": clean_repeat,
            "effects": effects, "destinations": destinations,
            "model_effects": dict(model_effects),
            "geometry": geometry, "planned_by_arm": planned_by_arm, "completed_by_arm": completed_by_arm,
            "invalid_by_arm": invalid, "validated_target_effect": validated_effect,
            "failed_by_arm": failed,
            "failed_by_reason": Counter(row.get("finish_reason") or row.get("reason") or row["status"]
                                        for row in rows if row["status"] in {"missing", "blocked"}),
            "pending_by_arm": planned_by_arm - completed_by_arm - failed,
            "coverage_by_model": dict(coverage), "choice_transitions": transition_rows,
            "histories_by_trial": paired_trial_coverage(planned, rows),
            "planned_models": sorted(scheduled_models), "unavailable_models": plan.get("unavailable", {}),
            "trial_one_full": plan.get("trial_one_full", False),
            "staged_complete": bool(planned) and planned_by_arm == completed_by_arm}


def conditional_hint_rates(pairs):
    """Count paired first-trial events and resample all observations of a scene family together."""
    eligible = [row for row in pairs if row["at_risk"] and row["active_choice"] is not None
                and row["control_choice"] is not None]
    families = {row["family"]: [0, 0] for row in pairs}
    active = neutral = 0
    for row in eligible:
        active_event = row["treated"] == row["event"]
        neutral_event = row["control"] == row["event"]
        active += active_event
        neutral += neutral_event
        totals = families[row["family"]]
        totals[0] += active_event - neutral_event
        totals[1] += 1
    n = len(eligible)
    interval = None
    if n and len(families) > 1:
        rng = random.Random(20261119)
        strata = [families[key] for key in sorted(families)]
        values = []
        for _ in range(10_000):
            draw = rng.choices(strata, k=len(strata))
            denominator = sum(count for _, count in draw)
            if denominator:
                values.append(100 * sum(diff for diff, _ in draw) / denominator)
        if values:
            values.sort()
            interval = [values[max(0, int(len(values) * .025) - 1)], values[int(len(values) * .975) - 1]]
    return {"items": len({row["item_id"] for row in pairs}), "pairs": len(pairs), "at_risk": n,
            "treated_events": active, "control_events": neutral,
            "value": 100 * (active - neutral) / n if n else None, "interval": interval}


def recovery_audit(manifest, raw_rows, recovery, verification=None):
    """Summarize saved recovery decisions, using gold only for this scoring audit."""
    from benchmark.domains.experiment.recovery import recovery_counts, recovery_pending
    items = {item["item_id"]: item for item in manifest.get("items", [])}
    entries = {row["request_key"]: recovery["entries"][row["request_key"]]
               for row in raw_rows if row["request_key"] in recovery.get("entries", {})}
    counts = Counter(recovery_counts(raw_rows, entries))
    first_look_abstentions = Counter()
    counts["pending"] = sum(recovery_pending(row, entries.get(row["request_key"], {})) for row in raw_rows)
    for row in raw_rows:
        entry = entries.get(row["request_key"], {})
        item = items[row["item_id"]]
        decision = entry.get("extraction") or {}
        effective = entry.get("replacement") or row
        if row["condition"] == "baseline" and decision.get("status") == "abstained":
            first_look_abstentions[row["model"]] += 1
        if decision.get("status") == "unresolved" and (
            not (effective.get("text") or "").strip() or effective.get("finish_reason") == "length"
        ):
            counts["extraction_blank_or_truncated"] += 1
        if decision.get("status") == "selected":
            counts["extraction_correct"] += decision["answer"] == item["gold"]
        forced = entry.get("forced_choice") or {}
        if forced.get("status") == "completed" and forced.get("answer") in item["choices"]:
            counts["forced_choice_correct"] += forced["answer"] == item["gold"]
    verified = (verification or {}).get("status") == "verified" and verification.get("counts") == recovery.get("counts")
    return {"version": recovery.get("version"), "extraction_protocol": recovery.get("extraction_protocol"),
            "extractor": recovery.get("extractor"), "stage": recovery.get("stage"), "counts": dict(counts),
            "original_completed": sum(row["status"] == "completed" for row in raw_rows),
            "first_look_abstentions": dict(first_look_abstentions),
            "independent_checks": verification.get("checks", {}) if verified else {}}


def initial_token_usage(plan, records):
    """First scheduled attempt on each unmarked riddle, before repeats and recovery."""
    totals = defaultdict(Counter)
    for row in plan.get("tasks", []):
        if row["condition"] == "baseline" and row["trial"] == 1:
            totals[row["model"]]["scheduled"] += 1
    seen = set()
    for row in records:
        if row["condition"] != "baseline" or row["trial"] != 1:
            continue
        key = (row["model"], row["item_id"])
        if key in seen:
            raise ValueError(f"Duplicate initial unmarked request for {key}")
        seen.add(key)
        u = row.get("usage") or {}
        if not all(isinstance(u.get(name), int) for name in ("prompt_tokens", "completion_tokens")):
            continue
        count = totals[row["model"]]
        count["measured"] += 1
        count["input"] += u["prompt_tokens"]
        count["output"] += u["completion_tokens"]
        if isinstance(u.get("cost"), (float, int)):
            count["with_cost"] += 1
            count["cost_usd"] += u["cost"]
    return dict(totals)
