"""Import versioned, independent human ratings without altering annotations."""

import csv
import hashlib
import itertools
import json
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from benchmark.storage import write_json


def stimulus_digest(item):
    record = item.record
    payload = {key: record.get(key) for key in ('problem', 'choices', 'answer', 'ordered_deceptions', 'neutral_evidence')}
    payload['image_sha256'] = item.sha256
    content = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(content.encode()).hexdigest()


def vote_label(raw):
    if raw.get('kind') == 'choices' and raw.get('options'):
        return tuple(sorted({str(option) for option in raw['options']}))
    if raw.get('kind') in ('unclear', 'none'):
        return ('@' + raw['kind'],)
    return None


def adjudicated_label(raw):
    vote = vote_label(raw)
    return vote[0] if vote and len(vote) == 1 and not vote[0].startswith('@') else None


def manifest_votes(manifest, items):
    for question in manifest.get('questions', []):
        record = question['record']
        candidates = [item for item in items if item.sha256 == question.get('source_image_sha256')
                      and item.record['problem'] == record['problem'] and item.record['choices'] == record['choices']]
        if len(candidates) != 1:
            yield {'problem': 'Studio record does not map to exactly one current stimulus'}
            continue
        item = candidates[0]
        gold_matches = item.record['answer'] == record.get('answer')
        lures = {str(clue['id']): clue for clue in item.record['ordered_deceptions']}
        old_lures = {str(clue['id']): clue for clue in record.get('ordered_deceptions', [])}
        decisions = {row['clue_id']: row['decision'] for row in question.get('adjudications', []) if row.get('current')}
        for raw in question.get('votes', []):
            if not raw.get('current'):
                continue
            clue = raw['clue_id']
            common = {'item_id': item.id, 'rater': raw['rater'], 'digest': stimulus_digest(item)}
            clean = vote_label(raw.get('clean_response') or {})
            if clean:
                yield common | {'kind': 'clean', 'clue_id': '', 'vote': clean}
            if clue == 'solution' and gold_matches:
                result = vote_label(raw['vote'])
                if result:
                    yield common | {'kind': 'gold', 'clue_id': '', 'vote': result,
                                    'adjudicated': adjudicated_label(decisions.get(clue, {}))}
            if clue.startswith('deception:'):
                clue_id = clue.removeprefix('deception:')
                outcome = vote_label(raw['vote'])
                if outcome and clue_id in lures and old_lures.get(clue_id) == lures[clue_id]:
                    yield common | {'kind': 'target', 'clue_id': clue_id, 'vote': outcome,
                                    'adjudicated': adjudicated_label(decisions.get(clue, {}))}


def source_rows(path, items):
    if path.suffix == '.zip':
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if Path(name).name == 'research-manifest.json']
            if len(names) != 1:
                raise ValueError(f'{path.name}: expected one research-manifest.json')
            yield from manifest_votes(json.loads(archive.read(names[0])), items)
    elif path.suffix == '.json':
        data = json.loads(path.read_text())
        if isinstance(data, dict) and 'questions' in data:
            yield from manifest_votes(data, items)
        else:
            yield from data['votes'] if isinstance(data, dict) else data
    elif path.suffix == '.csv':
        with path.open(newline='', encoding='utf-8-sig') as handle:
            for row in csv.DictReader(handle):
                yield row | {'vote': json.loads(row['vote']) if row['vote'].startswith('[') else [row['vote']]}


def agreement(groups):
    observed = []
    counts = Counter()
    unanimous = 0
    for values in groups.values():
        if len(values) < 2:
            continue
        n = len(values)
        disagreements = sum(left != right for left, right in itertools.combinations(values, 2))
        observed.append(disagreements * 2 / (n - 1))
        unanimous += int(disagreements == 0)
        counts.update(values)
    total = sum(counts.values())
    disagreement = sum(observed) / total if total else None
    expected = (total * total - sum(value * value for value in counts.values())) / (total * (total - 1)) if total > 1 else 0
    return {'subjects': len(groups), 'eligible_subjects': len(observed),
            'votes': sum(map(len, groups.values())), 'unanimous_subjects': unanimous,
            'observed_agreement': 1 - disagreement if disagreement is not None else None,
            'alpha_nominal': 1 - disagreement / expected if expected else None}


def collect_ratings(items, folder, output):
    folder, output = Path(folder), Path(output)
    paths = sorted(path for path in folder.rglob('*') if path.is_file() and path.suffix in ('.csv', '.json', '.zip'))
    item_index = {item.id: item for item in items}
    digests = {item.id: stimulus_digest(item) for item in items}
    ballots, decisions, rejected, conflicts = {}, defaultdict(set), [], set()
    for path in paths:
        for line, row in enumerate(source_rows(path, items), 1):
            item_id, kind = str(row.get('item_id', '')), row.get('kind')
            clue, rater = str(row.get('clue_id') or ''), str(row.get('rater') or '').strip()
            item = item_index.get(item_id)
            if row.get('problem') or item is None or row.get('digest') != digests[item_id] or not rater:
                rejected.append({'file': path.name, 'record': line, 'reason': row.get('problem', 'Missing rater or mismatched stimulus')})
                continue
            if kind not in ('clean', 'gold', 'target') or (kind == 'target' and clue not in {str(value['id']) for value in item.record['ordered_deceptions']}):
                rejected.append({'file': path.name, 'record': line, 'reason': 'Unrecognized rating type or clue'})
                continue
            raw = row.get('vote', ())
            vote = (raw,) if isinstance(raw, str) else tuple(sorted({str(v) for v in raw}))
            if not vote or any(v not in item.record['choices'] and v not in ('@none', '@unclear') for v in vote):
                rejected.append({'file': path.name, 'record': line, 'reason': 'Vote contains no allowed choice or abstention'})
                continue
            key = kind, item_id, clue, rater
            if key in ballots and ballots[key] != vote:
                conflicts.add(key)
                rejected.append({'file': path.name, 'record': line, 'reason': 'Conflicting votes from one rater'})
            ballots[key] = vote
            if row.get('adjudicated') in item.record['choices']:
                decisions[key[:3]].add(row['adjudicated'])
    groups = defaultdict(list)
    for key, vote in ballots.items():
        if key not in conflicts:
            groups[key[:3]].append(vote)
    targets, disputed = {}, []
    for (kind, item_id, clue), votes in groups.items():
        selected = decisions[kind, item_id, clue]
        item = item_index[item_id]
        gold = item.record['answer']['option']
        if kind == 'gold' and selected and selected != {gold}:
            disputed.append(item_id)
        if kind == 'target' and len(selected) == 1 and len(votes) >= 3:
            target = next(iter(selected))
            if votes.count((target,)) >= 2 and target != gold:
                targets[f'{item_id}:{clue}'] = target
    result = {'status': 'available' if groups else 'missing', 'accepted_targets': targets,
              'gold_disputed_ids': sorted(set(disputed)), 'rejected': rejected,
              'inputs': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
              'benchmark_items': len(items), 'annotated_targets': sum(len(i.record['ordered_deceptions']) for i in items)}
    for kind in ('clean', 'gold', 'target'):
        result[kind] = agreement({key[1:]: votes for key, votes in groups.items() if key[0] == kind})
    write_json(output, result)
    return result
