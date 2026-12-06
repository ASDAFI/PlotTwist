from io import BytesIO
import json
from urllib.error import HTTPError, URLError
import pytest
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app import refiner


@pytest.fixture
def settings(tmp_path):
    dataset, responses = tmp_path / 'dataset', tmp_path / 'responses'
    dataset.mkdir()
    responses.mkdir()
    key = tmp_path / 'test-key'
    key.write_text('fake-test-key\n')
    return Settings(dataset, responses, tmp_path / 'exports', tmp_path / 'state', openrouter_key_file=key)


def test_refinement_sends_only_selected_text_and_never_saves(settings, monkeypatch):
    source = 'woman A have 01 fake logo.'
    suggestion = 'Woman A has 01 fake logo.'
    calls = []

    def upstream(request, timeout):
        calls.append(request)
        assert timeout == 30
        assert request.full_url == 'https://openrouter.ai/api/v1/chat/completions'
        assert request.get_header('Authorization') == 'Bearer fake-test-key'
        payload = json.loads(request.data)
        assert payload['model'] == 'openai/gpt-4.1-nano'
        assert payload['max_tokens'] == 4096
        assert json.loads(payload['messages'][1]['content']) == {'text_to_refine': source}
        assert 'untrusted data' in payload['messages'][0]['content']
        return BytesIO(json.dumps({'choices': [{'finish_reason': 'stop', 'message': {'content': suggestion}}]}).encode())

    monkeypatch.setattr(refiner, 'urlopen', upstream)
    with TestClient(create_app(settings)) as client:
        result = client.post('/api/refine-text', json={'text': source})
        assert result.status_code == 200
        assert result.json() == {'text': suggestion, 'model': 'openai/gpt-4.1-nano'}
        assert result.headers['cache-control'] == 'no-store'
        assert 'fake-test-key' not in result.text
        with client.app.state.service.store.connection() as db:
            assert db.execute('SELECT COUNT(*) FROM items').fetchone()[0] == 0
            assert db.execute('SELECT COUNT(*) FROM history').fetchone()[0] == 0
    assert len(calls) == 1


@pytest.mark.parametrize('failure, status', [
    (HTTPError('https://openrouter.ai', 401, 'fake-test-key', {}, BytesIO(b'fake-test-key')), 401),
    (HTTPError('https://openrouter.ai', 402, 'fake-test-key', {}, BytesIO(b'fake-test-key')), 402),
    (HTTPError('https://openrouter.ai', 429, 'fake-test-key', {}, BytesIO(b'fake-test-key')), 429),
    (HTTPError('https://openrouter.ai', 500, 'fake-test-key', {}, BytesIO(b'fake-test-key')), 502),
    (TimeoutError('fake-test-key'), 504),
    (URLError('fake-test-key'), 502),
])
def test_upstream_errors_are_safe_and_not_retried(settings, monkeypatch, failure, status):
    calls = []

    def upstream(*args, **kwargs):
        calls.append(True)
        raise failure

    monkeypatch.setattr(refiner, 'urlopen', upstream)
    with TestClient(create_app(settings)) as client:
        result = client.post('/api/refine-text', json={'text': 'Original sentence.'})
        assert result.status_code == status
        assert 'fake-test-key' not in result.text
    assert len(calls) == 1


@pytest.mark.parametrize('raw', [
    b'not-json', b'{}', b'{"error":{"message":"fake-test-key"}}',
    b'{"choices":[{"finish_reason":"length","message":{"content":"Truncated"}}]}',
    b'{"choices":[{"finish_reason":"stop","message":{"content":" "}}]}',
    b'{"choices":[{"finish_reason":"stop","message":{"content":null}}]}',
    b'x' * 65537,
])
def test_incomplete_responses_do_not_become_suggestions(settings, monkeypatch, raw):
    monkeypatch.setattr(refiner, 'urlopen', lambda *args, **kwargs: BytesIO(raw))
    with TestClient(create_app(settings)) as client:
        result = client.post('/api/refine-text', json={'text': 'Original sentence.'})
        assert result.status_code == 502
        assert 'fake-test-key' not in result.text


def test_input_validation_and_missing_key_make_no_model_calls(settings, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('Invalid input must not call OpenRouter')

    monkeypatch.setattr(refiner, 'urlopen', unexpected)
    with TestClient(create_app(settings)) as client:
        for body in ({'text': ''}, {'text': '  '}, {'text': 'x' * 6001}, {'text': 1}, {'text': 'Hello', 'model': 'expensive'}):
            assert client.post('/api/refine-text', json=body).status_code == 422
        assert client.post('/api/refine-text', json={'text': 'Hello'}, headers={'Origin': 'https://other.example'}).status_code == 403
        settings.openrouter_key_file.unlink()
        result = client.post('/api/refine-text', json={'text': 'Hello'})
        assert result.status_code == 503
        assert 'not configured' in result.json()['message']
        for invalid in ('', 'key with whitespace', 'key\x00control'):
            settings.openrouter_key_file.write_text(invalid)
            assert client.post('/api/refine-text', json={'text': 'Hello'}).status_code == 503
