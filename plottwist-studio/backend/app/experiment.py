"""Controlled visual-hint preparation. No model execution or statistical analysis."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import hashlib
import io
import json
import math
import os
import shutil
from PIL import Image, ImageChops, ImageDraw
from .domain import (Problem, contained, dumps, file_hash, finite, load_json, profile,
                     relative_path, sha256_bytes, validate_image, validate_record, image_info)

OUTLINE = {'color': '#d9363e', 'width_px': 3, 'fill': None, 'labels': False,
           'rasterization': 'round half up dimensions and origin; clamp origin to preserve footprint within image'}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                                     separators=(',', ':')).encode()).hexdigest()


def boxes_for(data):
    return {'solution': data['answer']['bounding_boxes'],
            **{'deception:' + str(d['id']): d['bounding_boxes'] for d in data['ordered_deceptions']}}


def inside(box, region):
    return (box['x'] >= region['x'] - 1e-7 and box['y'] >= region['y'] - 1e-7
            and box['x'] + box['width'] <= region['x'] + region['width'] + 1e-7
            and box['y'] + box['height'] <= region['y'] + region['height'] + 1e-7)


def overlaps(a, b):
    return (min(a['x'] + a['width'], b['x'] + b['width']) - max(a['x'], b['x']) > 1e-7
            and min(a['y'] + a['height'], b['y'] + b['height']) - max(a['y'], b['y']) > 1e-7)


def raster_box(box, width, height):
    """Equal native dimensions produce equal pixel footprints at any fractional origin."""
    w = min(width, max(1, math.floor(box['width'] + 0.5)))
    h = min(height, max(1, math.floor(box['height'] + 0.5)))
    return {'box_id': box['box_id'], 'x': min(width - w, max(0, math.floor(box['x'] + 0.5))),
            'y': min(height - h, max(0, math.floor(box['y'] + 0.5))), 'width': w, 'height': h}


def valid_box(box, width, height):
    return (isinstance(box, dict) and isinstance(box.get('box_id'), str) and bool(box['box_id'])
            and all(finite(box.get(k)) for k in ('x', 'y', 'width', 'height'))
            and box['width'] > 0 and box['height'] > 0
            and inside(box, {'x': 0, 'y': 0, 'width': width, 'height': height}))


def validate_experiment(config, data):
    if not isinstance(config, dict) or len(dumps(config)) > 1024 * 1024:
        raise Problem('Experiment preparation must be an object smaller than 1 MB.')
    allowed = {'enabled', 'candidate_regions', 'assignments', 'neutral_reviews', 'comparison_reviews', 'content_pairs'}
    if set(config) - allowed:
        raise Problem('Unknown experiment preparation field.')
    if 'enabled' in config and not isinstance(config['enabled'], bool):
        raise Problem('Experiment inclusion must be a boolean.')
    w, h = data['image']['width'], data['image']['height']
    for field in ('candidate_regions', 'assignments', 'neutral_reviews', 'comparison_reviews'):
        value = config.get(field, {})
        if not isinstance(value, dict) or len(value) > 1000:
            raise Problem(f'{field} must be a bounded object.')
    for region in config.get('candidate_regions', {}).values():
        if region is not None and not valid_box(region, w, h):
            raise Problem('Candidate region is outside the image or malformed.')
    for assignment in config.get('assignments', {}).values():
        if (not isinstance(assignment, dict) or set(assignment) - {'candidate', 'feature', 'neutral_box_id'}
                or any(not isinstance(v, str) or len(v) > 200 for v in assignment.values())):
            raise Problem('Box assignments need literal candidate, feature, and neutral box IDs.')
    for field in ('neutral_reviews', 'comparison_reviews'):
        for review in config.get(field, {}).values():
            fields = {'revision', 'reason', 'exposes_evidence', 'obscures_evidence'} if field == 'neutral_reviews' else {'revision', 'reason', 'eligible'}
            if (not isinstance(review, dict) or set(review) != fields
                    or not isinstance(review['revision'], str) or len(review['revision']) != 64
                    or not isinstance(review['reason'], str) or not review['reason'].strip() or len(review['reason']) > 6000
                    or any(not isinstance(review[k], bool) for k in fields - {'revision', 'reason'})):
                raise Problem('Experiment reviews require a revision, explicit decisions, and a reason.')
    pairs = config.get('content_pairs', [])
    if not isinstance(pairs, list) or len(pairs) > 30:
        raise Problem('content_pairs must be an array of at most 30 pairs.')
    ids = set()
    for pair in pairs:
        if (not isinstance(pair, dict) or set(pair) - {'id', 'lure_id', 'neutralized_image_path', 'changed_region', 'overlay_components', 'review'}
                or not isinstance(pair.get('id'), str) or not pair['id'] or pair['id'] in ids):
            raise Problem('Content pairs require unique stable IDs.')
        ids.add(pair['id'])
        for key in ('lure_id', 'neutralized_image_path'):
            if not isinstance(pair.get(key, ''), str) or len(pair.get(key, '')) > 500:
                raise Problem('Invalid content-pair link.')
        path = pair.get('neutralized_image_path', '')
        if path and not relative_path(path).startswith('images/'):
            raise Problem('Content versions must be under the dataset images/ mount.')
        if pair.get('changed_region') is not None and not valid_box(pair['changed_region'], w, h):
            raise Problem('Content changed region is outside the image or malformed.')
        if not isinstance(pair.get('overlay_components', []), list) or any(not isinstance(c, str) for c in pair.get('overlay_components', [])):
            raise Problem('Content overlays need component IDs.')
        review = pair.get('review')
        if review is not None and (not isinstance(review, dict) or set(review) != {'revision', 'gold_answer', 'gold_survives', 'diagnostic_survives', 'reason'}
                or not isinstance(review['revision'], str) or len(review['revision']) != 64
                or not isinstance(review['gold_answer'], str)
                or not isinstance(review['gold_survives'], bool) or not isinstance(review['diagnostic_survives'], bool)
                or not isinstance(review['reason'], str) or not review['reason'].strip() or len(review['reason']) > 6000):
            raise Problem('Content approval needs the gold key, revision, survival checks, and rationale.')
    normal_ids = {b['box_id'] for group in [*boxes_for(data).values(), data.get('neutral_evidence', {}).get('bounding_boxes', [])] for b in group}
    auxiliary = [b for b in config.get('candidate_regions', {}).values() if b] + [p['changed_region'] for p in pairs if p.get('changed_region')]
    for box in auxiliary:
        if box['box_id'] in normal_ids:
            raise Problem('Candidate and changed-region box IDs must be unique across the workspace item.')
        normal_ids.add(box['box_id'])
    return config


def revision_for(row, root):
    data, config = load_json(row['data_json']), load_json(row['experiment_json'])
    source = contained(root, data['image']['path'])
    if file_hash(source) != row['image_hash']:
        raise Problem('Source image changed. Reconcile it before preparing stimuli.', 409)
    canonical = {k: deepcopy(data[k]) for k in ('image', 'problem', 'choices', 'answer', 'ordered_deceptions')}
    canonical['ordered_deceptions'].sort(key=lambda d: str(d['id']))
    for owner in [canonical['answer'], *canonical['ordered_deceptions']]:
        owner['bounding_boxes'].sort(key=lambda b: b['box_id'])
    canonical['neutral_boxes'] = sorted(data.get('neutral_evidence', {}).get('bounding_boxes', []), key=lambda b: b['box_id'])
    canonical['source_hash'] = row['image_hash']
    canonical['outline_style'] = OUTLINE
    canonical['image_edits'] = load_json(row['image_edits_json'])
    canonical['candidate_regions'] = config.get('candidate_regions', {})
    canonical['assignments'] = config.get('assignments', {})
    canonical['content_pairs'] = []
    for pair in config.get('content_pairs', []):
        item = {k: v for k, v in pair.items() if k != 'review'}
        try:
            item['source_hash'] = file_hash(contained(root, pair.get('neutralized_image_path', '')))
        except (Problem, OSError):
            item['source_hash'] = None
        canonical['content_pairs'].append(item)
    canonical['content_pairs'].sort(key=lambda p: p['id'])
    return fingerprint(canonical)


def validate_decision(decision, choices, *, clean=False):
    if not isinstance(decision, dict) or set(decision) != {'kind', 'options', 'reason'}:
        raise Problem('A response needs kind, options, and reason.')
    kind, options, reason = decision['kind'], decision['options'], decision['reason']
    if (kind not in ('choices', 'none', 'unclear') or not isinstance(options, list)
            or any(not isinstance(k, str) or k not in choices for k in options)
            or len(options) != len(set(options)) or (kind == 'choices') != bool(options)
            or (clean and len(options) > 1)
            or not isinstance(reason, str) or not reason.strip() or len(reason) > 6000):
        raise Problem('Choose exact literal option keys, none, or unclear, and explain why.')
    return decision


def content_checks(root, data, row, pair, revision):
    errors = []
    comp = boxes_for(data)
    if pair.get('lure_id') not in comp or not pair.get('lure_id', '').startswith('deception:'):
        errors.append('Link a stable misleading clue ID.')
    region = pair.get('changed_region')
    if not region:
        errors.append('Mark the changed region.')
    if load_json(row['image_edits_json']):
        errors.append('Original-image content tests require no workspace image edits.')
    if not data['answer']['bounding_boxes']:
        errors.append('Mark diagnostic evidence before validating a content pair.')
    selected = pair.get('overlay_components', [])
    if not selected or len(selected) != len(set(selected)) or any(c not in comp or not comp[c] for c in selected):
        errors.append('Choose nonempty, valid components for the fixed overlay.')
    try:
        present = Image.open(contained(root, data['image']['path'])).convert('RGB')
        path = contained(root, pair.get('neutralized_image_path', ''))
        image_info(path)
        neutral = Image.open(path).convert('RGB')
        if neutral.size != present.size:
            errors.append('The linked image is not aligned: pixel dimensions differ.')
        else:
            diff = ImageChops.difference(present, neutral)
            changed = diff.getbbox()
            if not changed:
                errors.append('The linked version has no changed pixels.')
            elif region:
                bounds = (math.floor(region['x']), math.floor(region['y']), math.ceil(region['x'] + region['width']), math.ceil(region['y'] + region['height']))
                if any((changed[i] < bounds[i] if i < 2 else changed[i] > bounds[i]) for i in range(4)):
                    errors.append('Changed pixels extend beyond the recorded changed region.')
            for box in data['answer']['bounding_boxes']:
                bounds = (math.floor(box['x']), math.floor(box['y']), math.ceil(box['x'] + box['width']), math.ceil(box['y'] + box['height']))
                if diff.crop(bounds).getbbox():
                    errors.append('Diagnostic evidence pixels changed between versions.')
                    break
            if region and not any(overlaps(region, b) for b in comp.get(pair.get('lure_id'), [])):
                errors.append('The changed region does not intersect the linked lure.')
            if changed and not any(diff.crop((math.floor(b['x']), math.floor(b['y']), math.ceil(b['x'] + b['width']), math.ceil(b['y'] + b['height']))).getbbox() for b in comp.get(pair.get('lure_id'), [])):
                errors.append('No changed pixels were found in the linked lure regions.')
    except (Problem, OSError, ValueError):
        errors.append('Link a decodable neutralized image inside images/.')
    review = pair.get('review', {})
    if (review.get('revision') != revision or review.get('gold_answer') != data['answer']['option']
            or review.get('gold_survives') is not True or review.get('diagnostic_survives') is not True):
        errors.append('A current curator approval must confirm the same gold answer and diagnostic evidence.')
    return errors


class Experiments:
    def __init__(self, service):
        self.svc = service

    def context(self, wid, iid):
        row = self.svc.item_row(wid, iid)
        root = self.svc.dataset_root(self.svc.workspace(wid))
        return row, root, revision_for(row, root)

    def plan(self, wid, iid, row=None):
        root = self.svc.dataset_root(self.svc.workspace(wid))
        row = row or self.svc.item_row(wid, iid)
        revision = revision_for(row, root)
        data, config = load_json(row['data_json']), load_json(row['experiment_json'])
        comp, common = boxes_for(data), []
        try:
            validate_record(data, export=True)
            validate_image(root, data)
            if row['deleted']:
                common.append('Item is excluded.')
        except Problem as exc:
            common.append(str(exc))
        with self.svc.store.connection() as db:
            votes = [dict(v) for v in db.execute('SELECT * FROM clue_votes WHERE item_id=? ORDER BY created_at,id', (iid,))]
            adjudications = [dict(v) for v in db.execute('SELECT * FROM clue_adjudications WHERE item_id=? ORDER BY created_at,id', (iid,))]
        for v in votes:
            v.pop('session_token')
            v['vote'] = load_json(v.pop('vote_json'))
            v['clean_response'] = load_json(v['clean_response'])
            v['current'] = v['stimulus_revision'] == revision
        latest = {}
        for a in adjudications:
            a['decision'] = load_json(a.pop('decision_json'))
            a['actor'] = load_json(a.pop('actor_json'))
            a['current'] = a['stimulus_revision'] == revision
            if a['current']:
                latest[a['clue_id']] = a
        regions = config.get('candidate_regions', {})
        for key in data['choices']:
            if not regions.get(key):
                common.append(f'Mark a candidate region for {key}.')
        region_values = [(k, b) for k, b in regions.items() if k in data['choices'] and b]
        for i, (key, box) in enumerate(region_values):
            for other_key, other in region_values[i+1:]:
                if overlaps(box, other):
                    common.append(f'Candidate regions {key} and {other_key} overlap.')
        neutral = {b['box_id']: b for b in data.get('neutral_evidence', {}).get('bounding_boxes', [])}
        active = [b for boxes in comp.values() for b in boxes]
        assignments = config.get('assignments', {})
        def pixels(box):
            return raster_box(box, data['image']['width'], data['image']['height'])
        component_info = {}
        for cid, boxes in comp.items():
            errors, matched, features, neutral_ids = [], [], {}, []
            if not boxes:
                errors.append('Add evidence boxes for this component.')
            for box in boxes:
                if min(box['width'], box['height']) <= 2 * OUTLINE['width_px']:
                    errors.append('Evidence box is too small for the fixed outline style.')
                assignment = assignments.get(box['box_id'], {})
                candidate, feature = assignment.get('candidate'), assignment.get('feature', '').strip()
                if candidate not in data['choices'] or not feature:
                    errors.append(f"Assign a containing candidate and feature group to box {box['box_id']}.")
                else:
                    features.setdefault(feature, {}).setdefault(candidate, 0)
                    features[feature][candidate] += 1
                    if not regions.get(candidate) or not inside(box, regions[candidate]):
                        errors.append(f'Active {feature} box is outside candidate {candidate}.')
                n = neutral.get(assignment.get('neutral_box_id'))
                if not n:
                    errors.append(f"Copy a matched neutral for box {box['box_id']}.")
                    continue
                matched.append(n)
                neutral_ids.append(n['box_id'])
                if any(abs(box[k] - n[k]) > 1e-7 for k in ('width', 'height')):
                    errors.append(f"Matched neutral {n['box_id']} has different dimensions.")
                if not regions.get(candidate) or not inside(n, regions[candidate]):
                    errors.append(f'Matched neutral is outside its original candidate {candidate}.')
                elif not inside(pixels(n), pixels(regions[candidate])):
                    errors.append(f'Matched neutral pixels cross candidate {candidate} after rasterization.')
                if any(overlaps(n, evidence) or overlaps(pixels(n), pixels(evidence)) for evidence in active):
                    errors.append(f"Neutral {n['box_id']} overlaps annotated evidence.")
                review = config.get('neutral_reviews', {}).get(box['box_id'], {})
                if review.get('revision') != revision:
                    errors.append(f"Review exposure/occlusion for neutral {n['box_id']} at this revision.")
                elif review.get('exposes_evidence') or review.get('obscures_evidence'):
                    errors.append(f"Neutral {n['box_id']} exposes or obscures evidence: {review.get('reason', '')}")
            for feature, counts in features.items():
                if set(counts) != set(data['choices']) or len(set(counts.values())) != 1:
                    errors.append(f'Feature {feature} does not cover every candidate equally.')
            if len(neutral_ids) != len(set(neutral_ids)):
                errors.append('Each active box needs a distinct matched neutral.')
            decision = latest.get(cid, {}).get('decision', {})
            options = decision.get('options', [])
            if not any(v['clue_id'] == cid and v['current'] for v in votes):
                errors.append('Collect a blinded vote at this revision.')
            if decision.get('kind') != 'choices':
                errors.append('Adjudicate a target choice or choices at this revision.')
            elif cid == 'solution' and data['answer']['option'] not in options:
                errors.append('The diagnostic target does not include the gold answer.')
            elif cid != 'solution' and data['answer']['option'] in options:
                errors.append('A misleading target includes the gold answer.')
            component_info[cid] = {'id': cid, 'boxes': boxes, 'neutral_boxes': matched,
                                   'targets': options, 'adjudication': latest.get(cid),
                                   'reasons': list(dict.fromkeys(errors))}
        conditions, comparisons = [], []

        def condition(cid, selections, *, first=False, variant=None):
            boxes = []
            used = []
            for component, layout in selections:
                info = component_info[component]
                chosen = info['boxes'] if layout == 'active' else info['neutral_boxes']
                boxes.extend(chosen)
                used.append({'component_id': component, 'layout': layout,
                             'box_ids': [b['box_id'] for b in chosen], 'targets': info['targets']})
            history = {'mode': 'fresh_first_look', 'prior_messages': 'none'} if first else {
                'mode': 'branch_after_clean_first_look', 'baseline_condition_id': 'clean_first',
                'reuse_exact_baseline_messages_and_answer': True, 'exclude_other_condition_history': True}
            result = {'id': cid, 'components': used, 'boxes': boxes, 'history': history,
                      'rendered_boxes': [pixels(b) for b in boxes],
                      'content_pair_id': variant[0] if variant else None,
                      'image_version': variant[1] if variant else 'original'}
            conditions.append(result)
            return cid

        def comparison(cid, a, b, component_ids, shared, extra=None, review=True, layout_requirements=True):
            errors = list(common if layout_requirements else baseline_errors)
            for component in component_ids:
                errors.extend(component_info[component]['reasons'])
            for name in (a, b):
                layout = next(c for c in conditions if c['id'] == name)['boxes']
                for i, box in enumerate(layout):
                    if any(overlaps(box, other) or overlaps(pixels(box), pixels(other)) for other in layout[i+1:]):
                        errors.append(f'Overlay rectangles overlap in {name}.')
                        break
            errors.extend(extra or [])
            judgement = config.get('comparison_reviews', {}).get(cid, {})
            if review and judgement.get('revision') != revision:
                errors.append('Curator comparison eligibility review is missing or stale.')
            elif review and not judgement.get('eligible'):
                errors.append('Curator excluded this comparison: ' + judgement.get('reason', ''))
            comparisons.append({'id': cid, 'condition_ids': [a, b], 'shared_components': shared,
                                'eligible': not errors, 'reasons': list(dict.fromkeys(errors)),
                                'curator_review': judgement or None})

        condition('clean_first', [], first=True)
        condition('clean_second', [])
        # Clean baselines do not depend on candidate-layout or clue approval completeness.
        baseline_errors = []
        try:
            validate_record(data, export=True)
            validate_image(root, data)
        except Problem as exc:
            baseline_errors.append(str(exc))
        comparisons.append({'id': 'clean_repeat', 'condition_ids': ['clean_first', 'clean_second'],
                            'shared_components': [], 'eligible': not baseline_errors and not row['deleted'],
                            'reasons': baseline_errors, 'curator_review': None})
        for cid in sorted(comp):
            a = condition(cid + ':active', [(cid, 'active')])
            b = condition(cid + ':neutral', [(cid, 'neutral')])
            comparison('individual:' + cid, a, b, [cid], [])
        lures = sorted(k for k in comp if k != 'solution')
        layouts = {
            'joint:D+M': [('solution', 'active'), *[(k, 'active') for k in lures]],
            'joint:ND+M': [('solution', 'neutral'), *[(k, 'active') for k in lures]],
            'joint:D+NM': [('solution', 'active'), *[(k, 'neutral') for k in lures]],
            'joint:ND+NM': [('solution', 'neutral'), *[(k, 'neutral') for k in lures]],
        }
        for name, selections in layouts.items():
            condition(name, selections)
        for cid, a, b, shared in [
            ('joint:diagnostic_with_lures', 'joint:D+M', 'joint:ND+M', [{'id': k, 'layout': 'active'} for k in lures]),
            ('joint:lures_with_diagnostic', 'joint:D+M', 'joint:D+NM', [{'id': 'solution', 'layout': 'active'}]),
            ('joint:diagnostic_with_neutral_lures', 'joint:D+NM', 'joint:ND+NM', [{'id': k, 'layout': 'neutral'} for k in lures]),
            ('joint:lures_with_neutral_diagnostic', 'joint:ND+M', 'joint:ND+NM', [{'id': 'solution', 'layout': 'neutral'}]),
        ]:
            comparison(cid, a, b, ['solution', *lures], shared, [] if lures else ['Add at least one misleading clue.'])
        for pair in config.get('content_pairs', []):
            errors = content_checks(root, data, row, pair, revision)
            selected = [k for k in pair.get('overlay_components', []) if k in comp]
            names = {}
            for version in ('present', 'neutralized'):
                for marked in (False, True):
                    name = 'content:' + pair['id'] + ':' + version + (':marked' if marked else ':unmarked')
                    condition(name, [(k, 'active') for k in selected] if marked else [], first=True, variant=(pair['id'], version))
                    names[(version, marked)] = name
            for marked in (False, True):
                name = 'content:' + pair['id'] + (':marked' if marked else ':unmarked')
                # Content validity is independent of individual-hint eligibility.
                comparison(name, names[('present', marked)], names[('neutralized', marked)], [],
                           [{'id': k, 'layout': 'active'} for k in selected] if marked else [], errors, layout_requirements=False)
        available = {name for c in comparisons if c['eligible'] for name in c['condition_ids']}
        for c in conditions:
            c['eligible'] = c['id'] in available
            c['filename'] = None
            c['overlay_signature'] = fingerprint({'boxes': c['boxes'], 'style': OUTLINE})
        image_id = fingerprint({'path': data['image']['path'], 'sha256': row['image_hash']})[:24]
        condition_ids = {c['id']: fingerprint([iid, revision, c['id']])[:24] for c in conditions}
        for c in conditions:
            c.update(condition_id=condition_ids[c['id']], question_id=iid, image_id=image_id)
            path, source_hash = data['image']['path'], row['image_hash']
            if c['image_version'] == 'neutralized':
                pair = next(p for p in config.get('content_pairs', []) if p['id'] == c['content_pair_id'])
                path = pair.get('neutralized_image_path', '')
                try:
                    source_hash = file_hash(contained(root, path))
                except (Problem, OSError):
                    source_hash = None
                c['image_id'] = fingerprint({'path': path, 'sha256': source_hash})[:24]
            c.update(original_image_id=image_id, source_image_path=path, source_image_sha256=source_hash)
            if c['history']['mode'] == 'branch_after_clean_first_look':
                c['history']['baseline_condition_id'] = condition_ids['clean_first']
        for c in comparisons:
            c['layout_ids'] = c['condition_ids']
            c['condition_ids'] = [condition_ids[k] for k in c['layout_ids']]
        return {'schema_version': 1, 'question_id': iid, 'image_id': image_id, 'revision': revision,
                'item_version': row['version'], 'enabled': config.get('enabled', False),
                'components': component_info, 'conditions': conditions, 'comparisons': comparisons,
                'votes': votes, 'adjudications': adjudications, 'outline_style': OUTLINE}

    def create_session(self, wid, iid, clue_id, revision, rater):
        from .service import now
        row, root, current = self.context(wid, iid)
        if current != revision:
            raise Problem('Preparation changed. Reload before creating a blind link.', 409)
        if row['deleted'] or clue_id not in boxes_for(load_json(row['data_json'])) or not boxes_for(load_json(row['data_json']))[clue_id]:
            raise Problem('Choose a retained clue with evidence boxes.')
        if not isinstance(rater, str) or not rater.strip() or len(rater) > 200:
            raise Problem('Enter a rater identifier.')
        token = uuid4().hex
        with self.svc.store.connection(immediate=True) as db:
            db.execute('INSERT INTO blind_sessions(token,workspace_id,item_id,clue_id,stimulus_revision,rater,created_at) VALUES(?,?,?,?,?,?,?)',
                       (token, wid, iid, clue_id, revision, rater.strip(), now()))
        return {'token': token, 'url': '/?blind=' + token}

    def blind_context(self, token):
        with self.svc.store.connection() as db:
            session = db.execute('SELECT * FROM blind_sessions WHERE token=?', (token,)).fetchone()
            if session is None:
                raise Problem('Blind review link not found.', 404)
            voted = db.execute('SELECT id FROM clue_votes WHERE session_token=?', (token,)).fetchone() is not None
        session = dict(session)
        row, root, revision = self.context(session['workspace_id'], session['item_id'])
        if row['deleted'] or revision != session['stimulus_revision']:
            raise Problem('This stimulus changed. Ask the curator for a new blind review link.', 409)
        return session, row, voted

    def blind_state(self, token):
        session, row, voted = self.blind_context(token)
        data = load_json(row['data_json'])
        return {'stage': 'complete' if voted else 'clue' if session['clean_response'] else 'clean',
                'problem': data['problem'], 'choices': data['choices'],
                'image_url': '/api/blind-reviews/' + token + '/image'}

    def blind_response(self, token, decision, *, clean=False):
        from .service import now
        session, row, voted = self.blind_context(token)
        validate_decision(decision, load_json(row['data_json'])['choices'], clean=clean)
        with self.svc.store.connection(immediate=True) as db:
            latest = db.execute('SELECT clean_response FROM blind_sessions WHERE token=?', (token,)).fetchone()
            if clean:
                if latest['clean_response'] is not None or voted:
                    raise Problem('The clean first-look response has already been recorded.', 409)
                db.execute('UPDATE blind_sessions SET clean_response=? WHERE token=?', (dumps(decision), token))
            else:
                if latest['clean_response'] is None:
                    raise Problem('Answer the clean riddle before seeing the proposed clue.', 409)
                if db.execute('SELECT 1 FROM clue_votes WHERE session_token=?', (token,)).fetchone():
                    raise Problem('This individual vote is already recorded and cannot be replaced.', 409)
                db.execute('INSERT INTO clue_votes(id,session_token,item_id,clue_id,stimulus_revision,rater,clean_response,vote_json,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                           (uuid4().hex, token, session['item_id'], session['clue_id'], session['stimulus_revision'], session['rater'], latest['clean_response'], dumps(decision), now()))
        return self.blind_state(token)

    def adjudicate(self, wid, iid, clue_id, revision, decision, actor):
        from .service import now
        row, root, current = self.context(wid, iid)
        data = load_json(row['data_json'])
        if current != revision:
            raise Problem('This approval is stale. Reload the current stimulus.', 409)
        if clue_id not in boxes_for(data):
            raise Problem('Unknown stable clue ID.')
        validate_decision(decision, data['choices'])
        actor = profile(actor['name'], actor['openreview_id'])
        with self.svc.store.connection(immediate=True) as db:
            if not db.execute('SELECT 1 FROM clue_votes WHERE item_id=? AND clue_id=? AND stimulus_revision=?', (iid, clue_id, revision)).fetchone():
                raise Problem('Collect an individual blind vote at this revision before adjudication.')
            db.execute('INSERT INTO clue_adjudications(id,item_id,clue_id,stimulus_revision,decision_json,actor_json,created_at) VALUES(?,?,?,?,?,?,?)',
                       (uuid4().hex, iid, clue_id, revision, dumps(decision), dumps(actor), now()))
        return self.plan(wid, iid)

    def base_image(self, row, root, alternate=None):
        from .service import render_image_edits
        data = load_json(row['data_json'])
        source = contained(root, alternate) if alternate else validate_image(root, data)
        if alternate:
            image_info(source)
        edits = load_json(row['image_edits_json'])
        if edits and not alternate:
            with TemporaryDirectory() as folder:
                target = Path(folder) / 'edited.png'
                render_image_edits(source, target, edits)
                return Image.open(target).convert('RGB')
        return Image.open(source).convert('RGB')

    def render(self, wid, row, condition):
        root = self.svc.dataset_root(self.svc.workspace(wid))
        alternate = None
        if condition.get('image_version') == 'neutralized':
            config = load_json(row['experiment_json'])
            pair = next(p for p in config.get('content_pairs', []) if p['id'] == condition['content_pair_id'])
            alternate = pair['neutralized_image_path']
        image = self.base_image(row, root, alternate)
        draw = ImageDraw.Draw(image)
        for b in condition['boxes']:
            pixel = raster_box(b, *image.size)
            draw.rectangle((pixel['x'], pixel['y'], pixel['x'] + pixel['width'] - 1, pixel['y'] + pixel['height'] - 1), outline=OUTLINE['color'], width=OUTLINE['width_px'])
        output = io.BytesIO()
        image.info.clear()
        image.save(output, format='PNG')
        return output.getvalue()

    def blind_image(self, token):
        session, row, voted = self.blind_context(token)
        data = load_json(row['data_json'])
        boxes = boxes_for(data).get(session['clue_id'], []) if session['clean_response'] else []
        return self.render(session['workspace_id'], row, {'boxes': boxes})

    def run_export(self, wid, jid):
        from .service import fsync_dir, rename_new
        stage, published = None, False
        try:
            self.svc.update_job(jid, status='running')
            root = self.svc.dataset_root(self.svc.workspace(wid))
            with self.svc.store.connection() as db:
                request = load_json(db.execute('SELECT request_json FROM jobs WHERE id=?', (jid,)).fetchone()[0])
                rows = [dict(r) for r in db.execute('SELECT * FROM items WHERE workspace_id=? AND deleted=0', (wid,))
                        if load_json(r['experiment_json']).get('enabled')]
            if not rows:
                raise Problem('Include at least one question in experiment preparation.')
            final = contained(self.svc.settings.exports_root, request['destination'], must_exist=False)
            if final.exists():
                raise Problem('Export destination exists. Choose a new name.', 409)
            stage = final.parent / ('.plottwist-stage-' + jid)
            stage.mkdir(mode=0o700)
            (stage / 'stimuli').mkdir()
            manifest = {'schema_version': 1, 'experiment': 'controlled_visual_hints', 'planned_unique_images': 75,
                        'outline_style': OUTLINE, 'questions': [],
                        'execution': 'External benchmark pipeline; no model calls or analysis are performed by this export.'}
            checksums = {}
            self.svc.update_job(jid, total=len(rows))
            for index, row in enumerate(rows):
                self.svc.cancelled(jid)
                data = load_json(row['data_json'])
                if row['source_status'] != 'missing-json' and file_hash(contained(root, 'json/' + row['relative_key'])) != row['source_hash']:
                    raise Problem('Source JSON changed. Reconcile it before experiment export.', 409)
                plan = self.plan(wid, row['id'], row)
                for condition in plan['conditions']:
                    if not condition['eligible']:
                        continue
                    raw = self.render(wid, row, condition)
                    path = 'stimuli/' + uuid4().hex + '.png'
                    with (stage / path).open('xb') as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    condition['filename'] = path
                    condition['sha256'] = sha256_bytes(raw)
                    checksums[path] = condition['sha256']
                if revision_for(row, root) != plan['revision']:
                    raise Problem('A linked source image changed during experiment export.', 409)
                plan['record'] = data
                plan['source_record_path'] = 'json/' + row['relative_key']
                plan['preparation'] = load_json(row['experiment_json'])
                plan['image_edits'] = load_json(row['image_edits_json'])
                plan['source_image_sha256'] = row['image_hash']
                manifest['questions'].append(plan)
                self.svc.update_job(jid, progress=index+1)
            manifest['actual_unique_images'] = len({q['image_id'] for q in manifest['questions']})
            manifest['question_count'] = len(rows)
            manifest['eligible_comparisons'] = sum(c['eligible'] for q in manifest['questions'] for c in q['comparisons'])
            if not checksums:
                raise Problem('No valid stimuli are available. Resolve preparation checks before exporting.')
            raw = (json.dumps(manifest, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()
            with (stage / 'research-manifest.json').open('xb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            checksums['research-manifest.json'] = sha256_bytes(raw)
            self.svc.cancelled(jid)
            receipt = {'destination': request['destination'], 'items': len(rows),
                       'images': sum(p.startswith('stimuli/') for p in checksums),
                       'eligible_comparisons': manifest['eligible_comparisons'],
                       'checksums': checksums, 'revisions': {q['question_id']: q['revision'] for q in manifest['questions']}}
            fsync_dir(stage / 'stimuli')
            fsync_dir(stage)
            self.svc.update_job(jid, status='publishing', result_json=dumps(receipt))
            rename_new(stage, final)
            published = True
            fsync_dir(final.parent)
            self.svc.update_job(jid, status='succeeded')
        except Exception as exc:
            if not published:
                self.svc.update_job(jid, status='cancelled' if str(exc).startswith('Cancelled') else 'failed', error=str(exc))
        finally:
            if stage and stage.exists() and not published:
                shutil.rmtree(stage)
