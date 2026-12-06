from copy import deepcopy
from io import BytesIO
from pathlib import Path
import hashlib
import json
import re
import sys
import zipfile
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from app.config import Settings
from app.domain import Problem
from app.experiment import Experiments, fingerprint, raster_box
from app.main import create_app
from app.service import Service

ACTOR = {'name': 'Experiment curator', 'openreview_id': '~Experiment_Curator1'}


def decision(options, reason='Independent visual interpretation.', kind='choices'):
    return {'kind': kind, 'options': options, 'reason': reason}


def test_fractional_matched_boxes_have_equal_raster_footprints_and_keep_native_coordinates():
    active = {'box_id': 'active', 'x': 10.125, 'y': 15.875, 'width': 12.5, 'height': 13.75}
    neutral = {**active, 'box_id': 'neutral', 'x': 70.875, 'y': 40.125}
    a, n = raster_box(active, 100, 100), raster_box(neutral, 100, 100)
    assert (a['width'], a['height']) == (n['width'], n['height']) == (13, 14)
    assert active['x'] == 10.125 and neutral['x'] == 70.875
    edge = raster_box({**active, 'x': 87.5}, 100, 100)
    assert edge['x'] + edge['width'] == 100 and edge['width'] == a['width']


@pytest.fixture
def experiment_fixture(tmp_path):
    dataset, responses, exports, state = [tmp_path / name for name in ('dataset', 'responses', 'exports', 'state')]
    (dataset / 'images').mkdir(parents=True)
    (dataset / 'json').mkdir()
    responses.mkdir()
    data = {
        'question_id': 'question-one', 'image': {'path': 'images/shared.png', 'width': 300, 'height': 180, 'unknown': None},
        'problem': 'Which candidate has the diagnostic mark?', 'choices': {'A': 'First', '01': 'Second', '1': 'Third'},
        'answer': {'option': 'A', 'idea': 'The diagnostic mark.', 'bounding_boxes': [], 'source': {'type': None}, 'unknown': {'keep': True}},
        'ordered_deceptions': [
            {'id': 7, 'intended_option': '01', 'deceptive_idea': 'First plausible lure.', 'bounding_boxes': [], 'unknown': None},
            {'id': 'lure-stable', 'intended_option': '1', 'deceptive_idea': 'Second plausible lure.', 'bounding_boxes': []},
        ],
        'neutral_evidence': {'bounding_boxes': [], 'unknown': [None, 'keep']},
        'contributor': {'name': 'Original', 'openreview_id': None, 'unknown': 42}, 'added_date': None,
        'unknown': {'nested': [1, None, '01', '1']},
    }
    cfg = {'enabled': True, 'candidate_regions': {}, 'assignments': {}, 'content_pairs': []}
    image = Image.new('RGB', (300, 180), 'white')
    draw = ImageDraw.Draw(image)
    groups = [('solution', data['answer']['bounding_boxes'], 10.25, '#278044'),
              ('deception:7', data['ordered_deceptions'][0]['bounding_boxes'], 65.25, '#3366aa'),
              ('deception:lure-stable', data['ordered_deceptions'][1]['bounding_boxes'], 120.25, '#995522')]
    for index, key in enumerate(data['choices']):
        x = index * 100
        cfg['candidate_regions'][key] = {'box_id': 'candidate-' + key, 'x': x, 'y': 0, 'width': 100, 'height': 180}
        for group, boxes, y, color in groups:
            bid = group + '-' + key
            box = {'box_id': bid, 'x': x + 10.125, 'y': y, 'width': 12.5, 'height': 12.75, 'unknown': None}
            boxes.append(box)
            neutral = {**box, 'box_id': 'neutral-' + bid, 'x': x + 60.125}
            data['neutral_evidence']['bounding_boxes'].append(neutral)
            cfg['assignments'][bid] = {'candidate': key, 'feature': 'corresponding marks', 'neutral_box_id': neutral['box_id']}
            draw.rectangle((x + 11, int(y) + 1, x + 22, int(y) + 11), fill=color)
    image.save(dataset / 'images/shared.png')
    alternate = image.copy()
    ImageDraw.Draw(alternate).rectangle((11, 66, 22, 76), fill='white')
    alternate.save(dataset / 'images/neutralized.png')
    cfg['content_pairs'].append({'id': 'content-pair', 'lure_id': 'deception:7', 'neutralized_image_path': 'images/neutralized.png',
                                 'changed_region': {**data['ordered_deceptions'][0]['bounding_boxes'][0], 'box_id': 'changed-region'},
                                 'overlay_components': ['solution']})
    original_bytes = (json.dumps(data, ensure_ascii=False, indent=4) + '\n\n').encode()
    (dataset / 'json/one.json').write_bytes(original_bytes)
    other = deepcopy(data)
    other['question_id'] = 'question-two'
    other['problem'] = 'A separate question about the same image?'
    other['answer']['option'] = '01'
    (dataset / 'json/two.json').write_text(json.dumps(other, indent=2))
    settings = Settings(dataset, responses, exports, state)
    svc = Service(settings)
    ws = svc.open_workspace('.', '.', ACTOR)
    items = svc.list_items(ws['id'])['items']
    for draft in items:
        if draft['sourceStatus'] == 'missing-json':
            svc.save_item(ws['id'], draft['id'], draft['data'], True, draft['version'], ACTOR)
    item = next(i for i in items if i['key'] == 'one.json')
    item = svc.save_item(ws['id'], item['id'], item['data'], False, item['version'], ACTOR, experiment=cfg)
    return settings, svc, ws['id'], item, cfg


def approve(fixture, *, include_content=True):
    settings, svc, wid, item, config = fixture
    exp = Experiments(svc)
    plan = exp.plan(wid, item['id'])
    revision = plan['revision']
    gold = item['data']['answer']['option']
    wrong = [key for key in item['data']['choices'] if key != gold]
    for index, (clue, target) in enumerate([('solution', gold), ('deception:7', wrong[0]), ('deception:lure-stable', wrong[1])]):
        link = exp.create_session(wid, item['id'], clue, revision, 'Rater ' + str(index))
        exp.blind_response(link['token'], decision(['1']), clean=True)
        exp.blind_response(link['token'], decision([target]))
        exp.adjudicate(wid, item['id'], clue, revision, decision([target], 'Curator adjudication retains individual responses.'), ACTOR)
    row = svc.public_item(svc.item_row(wid, item['id']))
    config = deepcopy(row['experiment'])
    config['neutral_reviews'] = {bid: {'revision': revision, 'exposes_evidence': False, 'obscures_evidence': False,
                                       'reason': 'Matched location is neutral and its outline avoids evidence.'} for bid in config['assignments']}
    if include_content:
        config['content_pairs'][0]['review'] = {'revision': revision, 'gold_answer': gold, 'gold_survives': True,
                                               'diagnostic_survives': True, 'reason': 'Only the lure mark changed; the gold and diagnostic pixels survive.'}
    config['comparison_reviews'] = {c['id']: {'revision': revision, 'eligible': True, 'reason': 'Reviewed matched coverage and held-fixed components.'}
                                     for c in plan['comparisons'] if c['id'] != 'clean_repeat'}
    saved = svc.save_item(wid, item['id'], row['data'], False, row['version'], ACTOR, experiment=config)
    return exp, saved, exp.plan(wid, item['id'])


def run_export(exp, wid, name='experiment'):
    job = exp.svc.export_request(wid, '.', name, kind='experiment-export')
    exp.run_export(wid, job['id'])
    return exp.svc.job(wid, job['id'])


def test_blind_projection_clean_first_multiple_none_unclear_and_immutable_votes(experiment_fixture):
    settings, svc, wid, item, cfg = experiment_fixture
    exp = Experiments(svc)
    revision = exp.plan(wid, item['id'])['revision']
    with TestClient(create_app(settings)) as client:
        for index, vote in enumerate([decision(['01', '1']), decision([], kind='none'), decision([], kind='unclear')]):
            link = exp.create_session(wid, item['id'], 'deception:7', revision, 'Blind rater ' + str(index))
            base = '/api/blind-reviews/' + link['token']
            state = client.get(base).json()
            assert set(state) == {'stage', 'problem', 'choices', 'image_url'}
            assert state['stage'] == 'clean'
            assert '01' in state['choices'] and '1' in state['choices']
            clean = client.get(state['image_url']).content
            assert Image.open(BytesIO(clean)).getpixel((10, 65)) == (255, 255, 255)
            assert client.post(base + '/vote', json=vote).status_code == 409
            result = client.post(base + '/clean', json=decision(['A']))
            assert result.status_code == 200 and result.json()['stage'] == 'clue'
            highlighted = client.get(state['image_url']).content
            assert Image.open(BytesIO(highlighted)).getpixel((10, 65)) == (217, 54, 62)
            assert client.post(base + '/clean', json=decision(['1'])).status_code == 409
            assert client.post(base + '/vote', json=vote).json()['stage'] == 'complete'
            assert client.post(base + '/vote', json=decision(['A'])).status_code == 409
            assert set(client.get(base).json()) == {'stage', 'problem', 'choices', 'image_url'}
    votes = exp.plan(wid, item['id'])['votes']
    assert len(votes) == 3
    assert votes[0]['clue_id'] == 'deception:7'
    assert votes[0]['item_id'] == item['id']
    assert votes[0]['stimulus_revision'] == revision
    assert votes[0]['vote']['options'] == ['01', '1']
    other = next(i for i in svc.list_items(wid)['items'] if i['key'] == 'two.json')
    assert exp.plan(wid, other['id'])['votes'] == []


def test_joint_layouts_coverage_stable_clue_reordering_and_stale_approvals(experiment_fixture):
    settings, svc, wid, item, cfg = experiment_fixture
    exp, saved, plan = approve(experiment_fixture)
    assert all(c['eligible'] for c in plan['comparisons']), [(c['id'], c['reasons']) for c in plan['comparisons']]
    layouts = {c['id']: c for c in plan['conditions']}
    assert len(layouts['joint:D+M']['boxes']) == 9
    assert {c['id'] for c in plan['conditions'] if c['id'].startswith('joint:')} == {'joint:D+M', 'joint:ND+M', 'joint:D+NM', 'joint:ND+NM'}
    for comparison in plan['comparisons']:
        if comparison['id'].startswith('joint:'):
            first, second = [layouts[name] for name in comparison['layout_ids']]
            for shared in comparison['shared_components']:
                assert next(c for c in first['components'] if c['component_id'] == shared['id']) == next(c for c in second['components'] if c['component_id'] == shared['id'])
    assert saved['experiment']['assignments']['deception:7-A']['candidate'] == 'A'
    assert plan['components']['deception:7']['targets'] == ['01'], 'Containing candidate must not determine the suggested answer'
    before = plan['revision']
    changed = deepcopy(saved['data'])
    changed['ordered_deceptions'].reverse()
    reordered = svc.save_item(wid, saved['id'], changed, False, saved['version'], ACTOR, experiment=saved['experiment'])
    plan = exp.plan(wid, saved['id'])
    assert plan['revision'] == before
    assert all(v['current'] for v in plan['votes'])
    assert all(c['eligible'] for c in plan['comparisons'])
    link = exp.create_session(wid, saved['id'], 'deception:7', before, 'Pending rater')
    changed['problem'] += ' Edited.'
    svc.save_item(wid, saved['id'], changed, False, reordered['version'], ACTOR, experiment=saved['experiment'])
    stale = exp.plan(wid, saved['id'])
    assert stale['revision'] != before
    assert len(stale['votes']) == 3 and not any(v['current'] for v in stale['votes'])
    assert all(not c['eligible'] for c in stale['comparisons'] if c['id'] != 'clean_repeat')
    assert not any(a['current'] for a in stale['adjudications'])
    with pytest.raises(Problem):
        exp.adjudicate(wid, saved['id'], 'deception:7', before, decision(['01']), ACTOR)
    with pytest.raises(Problem):
        exp.blind_state(link['token'])


def test_invalid_geometry_checks_and_component_eligibility_are_explicit(experiment_fixture):
    settings, svc, wid, item, cfg = experiment_fixture
    exp, saved, plan = approve(experiment_fixture)
    changed = deepcopy(saved['data'])
    changed['neutral_evidence']['bounding_boxes'][0]['width'] += 0.125
    saved = svc.save_item(wid, saved['id'], changed, False, saved['version'], ACTOR, experiment=saved['experiment'])
    plan = exp.plan(wid, saved['id'])
    assert any('different dimensions' in r for r in plan['components']['solution']['reasons'])
    config = deepcopy(saved['experiment'])
    config['assignments']['solution-1']['candidate'] = '01'
    saved = svc.save_item(wid, saved['id'], changed, False, saved['version'], ACTOR, experiment=config)
    reasons = exp.plan(wid, saved['id'])['components']['solution']['reasons']
    assert any('cover every candidate equally' in r for r in reasons)
    assert any('outside candidate 01' in r for r in reasons)
    config['assignments']['solution-1']['neutral_box_id'] = 'neutral-solution-01'
    saved = svc.save_item(wid, saved['id'], changed, False, saved['version'], ACTOR, experiment=config)
    assert any('distinct matched neutral' in r for r in exp.plan(wid, saved['id'])['components']['solution']['reasons'])


def test_joint_failure_keeps_individual_comparisons_and_all_votes(experiment_fixture):
    settings, svc, wid, item, cfg = experiment_fixture
    changed = deepcopy(item['data'])
    for box, diagnostic in zip(changed['ordered_deceptions'][0]['bounding_boxes'], changed['answer']['bounding_boxes']):
        box['y'] = diagnostic['y']
    saved = svc.save_item(wid, item['id'], changed, False, item['version'], ACTOR, experiment=cfg)
    exp, saved, plan = approve((settings, svc, wid, saved, cfg))
    comparisons = {c['id']: c for c in plan['comparisons']}
    assert not comparisons['joint:diagnostic_with_lures']['eligible']
    assert any('overlap' in r for r in comparisons['joint:diagnostic_with_lures']['reasons'])
    assert all(c['eligible'] for c in plan['comparisons'] if c['id'].startswith('individual:'))
    assert comparisons['joint:diagnostic_with_neutral_lures']['eligible']
    assert comparisons['joint:lures_with_neutral_diagnostic']['eligible']
    assert len(plan['votes']) == 3
    if sys.platform.startswith('linux'):
        result = run_export(exp, wid, 'joint-failed-individual-valid')
        assert result['status'] == 'succeeded', result
        exported = json.loads((settings.exports_root / 'joint-failed-individual-valid/research-manifest.json').read_bytes())['questions'][0]
        conditions = {c['id']: c for c in exported['conditions']}
        assert conditions['joint:D+M']['filename'] is None
        assert conditions['solution:active']['filename'] is not None
        assert conditions['deception:7:active']['filename'] is not None


def test_content_checks_alignment_changed_region_diagnostic_survival_and_fresh_calls(experiment_fixture):
    settings, svc, wid, item, cfg = experiment_fixture
    exp, saved, plan = approve(experiment_fixture)
    conditions = [c for c in plan['conditions'] if c['id'].startswith('content:')]
    assert len(conditions) == 4 and all(c['eligible'] for c in conditions)
    assert all(c['history'] == {'mode': 'fresh_first_look', 'prior_messages': 'none'} for c in conditions)
    marked = [c for c in conditions if c['id'].endswith(':marked')]
    assert marked[0]['overlay_signature'] == marked[1]['overlay_signature']
    assert marked[0]['boxes'] == marked[1]['boxes']
    assert marked[0]['image_id'] != marked[1]['image_id']
    assert marked[0]['original_image_id'] == marked[1]['original_image_id']
    # Changing the linked source invalidates approvals, and actual diagnostic pixel loss is independently detected.
    path = settings.dataset_root / 'images/neutralized.png'
    image = Image.open(path).convert('RGB')
    image.putpixel((11, 11), (1, 2, 3))
    image.save(path)
    updated = exp.plan(wid, saved['id'])
    content = next(c for c in updated['comparisons'] if c['id'] == 'content:content-pair:unmarked')
    assert not content['eligible']
    assert any('Diagnostic evidence pixels changed' in r for r in content['reasons'])
    assert any('beyond the recorded changed region' in r for r in content['reasons'])
    assert updated['revision'] != plan['revision']


def test_sidecar_save_reopen_migration_and_ordinary_record_preservation(experiment_fixture):
    settings, svc, wid, item, cfg = experiment_fixture
    with svc.store.connection() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 3
    reopened = Service(settings)
    saved = reopened.public_item(reopened.item_row(wid, item['id']))
    assert saved['experiment'] == cfg
    assert saved['recordChanged'] is False
    assert saved['data'] == item['data']
    assert saved['data']['contributor']['name'] == 'Original'
    with reopened.store.connection() as db:
        history = db.execute('SELECT previous_experiment FROM history WHERE item_id=?', (item['id'],)).fetchone()
        assert json.loads(history['previous_experiment']) == {}
    with pytest.raises(Problem):
        bad = deepcopy(cfg)
        bad['content_pairs'][0]['neutralized_image_path'] = 'images/../../secret'
        reopened.save_item(wid, item['id'], item['data'], False, saved['version'], ACTOR, experiment=bad)
    with pytest.raises(Problem):
        bad = deepcopy(cfg)
        bad['candidate_regions']['A']['box_id'] = item['data']['answer']['bounding_boxes'][0]['box_id']
        reopened.save_item(wid, item['id'], item['data'], False, saved['version'], ACTOR, experiment=bad)


@pytest.mark.skipif(not sys.platform.startswith('linux'), reason='Atomic no-replace publication is supported by the Linux Docker runtime.')
def test_separate_experiment_export_archive_shared_image_ids_and_source_hashes(experiment_fixture):
    settings, svc, wid, item, cfg = experiment_fixture
    before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in settings.dataset_root.rglob('*') if p.is_file()}
    exp, saved, plan = approve(experiment_fixture)
    other = next(i for i in svc.list_items(wid)['items'] if i['key'] == 'two.json')
    other = svc.save_item(wid, other['id'], other['data'], False, other['version'], ACTOR, experiment=cfg)
    approve((settings, svc, wid, other, cfg))
    result = run_export(exp, wid)
    assert result['status'] == 'succeeded', result
    manifest = json.loads((settings.exports_root / 'experiment/research-manifest.json').read_bytes())
    assert manifest['planned_unique_images'] == 75
    assert manifest['actual_unique_images'] == 1 and manifest['question_count'] == 2
    q1, q2 = [next(q for q in manifest['questions'] if q['source_record_path'] == key) for key in ('json/one.json', 'json/two.json')]
    assert q1['image_id'] == q2['image_id'] and q1['question_id'] != q2['question_id']
    assert set(q1['record']['choices']) == {'A', '01', '1'}
    assert q1['record']['unknown'] == item['data']['unknown']
    assert len(q1['votes']) == 3
    assert len(q2['votes']) == 3 and all(c['eligible'] for c in q2['comparisons'])
    assert q1['components']['solution']['targets'] == ['A']
    assert q2['components']['solution']['targets'] == ['01']
    assert len({c['condition_id'] for q in (q1, q2) for c in q['conditions']}) == len(q1['conditions']) + len(q2['conditions'])
    layouts = {c['id']: c for c in q1['conditions']}
    root = settings.exports_root / 'experiment'
    assert (root / layouts['clean_first']['filename']).read_bytes() == (root / layouts['clean_second']['filename']).read_bytes()
    for condition in q1['conditions']:
        assert condition['eligible'], condition
        assert re.fullmatch(r'stimuli/[a-f0-9]{32}\.png', condition['filename'])
        assert condition['boxes'] == plan['conditions'][next(i for i, c in enumerate(plan['conditions']) if c['id'] == condition['id'])]['boxes']
        assert not Image.open(root / condition['filename']).info
    assert layouts['solution:active']['history']['baseline_condition_id'] == layouts['clean_first']['condition_id']
    archive, name = svc.archive(wid, result['id'])
    with zipfile.ZipFile(archive) as bundle:
        assert 'experiment/research-manifest.json' in bundle.namelist()
        assert len([p for p in bundle.namelist() if p.endswith('.png')]) == 32
    ordinary = svc.export_request(wid, '.', 'ordinary')
    svc.run_export(wid, ordinary['id'])
    assert svc.job(wid, ordinary['id'])['status'] == 'succeeded'
    for name in ('one.json', 'two.json'):
        assert (settings.exports_root / 'ordinary/json' / name).read_bytes() == (settings.dataset_root / 'json' / name).read_bytes()
    assert {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in settings.dataset_root.rglob('*') if p.is_file()} == before


def test_experiment_http_endpoints_and_stale_preview(experiment_fixture):
    settings, svc, wid, item, cfg = experiment_fixture
    with TestClient(create_app(settings)) as client:
        base = f'/api/workspaces/{wid}/items/{item["id"]}'
        plan = client.get(base + '/experiment').json()
        preview = client.get(base + '/experiment/preview', params={'condition': 'joint:D+M', 'revision': plan['revision']})
        assert preview.status_code == 200 and preview.headers['content-type'] == 'image/png'
        assert client.get(base + '/experiment/preview', params={'condition': 'clean_first', 'revision': 'old'}).status_code == 409
        assert client.get(f'/api/workspaces/{wid}/experiment-cohort').json()['unique_image_count'] == 1
        assert client.post(base + '/blind-reviews', json={'clue_id': 'deception:7', 'revision': plan['revision'], 'rater': 'HTTP rater'}).status_code == 200
        assert client.post(base + '/adjudications', json={'clue_id': 'deception:7', 'revision': plan['revision'], 'decision': decision(['01']), 'actor': ACTOR}).status_code == 422


if __name__ == '__main__':
    target = Path(sys.argv[1]).resolve()
    target.mkdir(parents=True, exist_ok=True)
    fixture = experiment_fixture.__wrapped__(target)
    (target / 'browser-preparation.json').write_text(json.dumps(fixture[4], indent=2))
    print('Prepared controlled-experiment browser fixture at', target)
