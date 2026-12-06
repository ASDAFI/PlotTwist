"""OpenRouter model discovery, pricing, and chat completions."""

import math
import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
import os
from pathlib import Path

import requests
from urllib3.exceptions import NewConnectionError

from benchmark.domains.experiment.ledger import TOKEN_UNIT, _is_finished, _is_transient, _response_status, _units
from benchmark.domains.experiment.protocol import _answer_text, _message_parts, _response_message, _sanitize_messages, parse_answer
from benchmark.domains.experiment.transport import RequestNotSent
from benchmark.paths import ROOT
from benchmark.storage import utc_now, write_json

@dataclass(frozen=True)
class RetryPolicy:
    """Retry and timeout settings for Chat Completions requests."""

    max_attempts: int = 5
    connect_timeout: float = 30.0
    read_timeout: float = 300.0
    backoff_base: float = 1.0
    backoff_cap: float = 60.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError('max_attempts must be at least 1')
        if min(self.connect_timeout, self.read_timeout, self.backoff_base, self.backoff_cap) < 0:
            raise ValueError('Timeouts and backoff values cannot be negative')


def _retry_after(response):
    value = response.headers.get('Retry-After')
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError):
            return None


def _is_retryable(status_code, raw):
    if status_code in {408, 429} or status_code >= 500:
        return True
    metadata = ((raw.get('error') or {}).get('metadata') or {}) if isinstance(raw, dict) else {}
    return status_code == 402 and metadata.get('reason') == 'in_flight_budget_exhausted'


API = 'https://openrouter.ai/api/v1'
# Original prompt token means and maxima for one image (archived online split).
# Estimates scale up for larger/multiple images and include retained reasoning.
ORIGINAL_IMAGE_USAGE = {
    'anthropic/claude-sonnet-5': (932, 1448), 'google/gemini-2.5-flash': (1849, 2486),
    'google/gemini-2.5-pro': (1849, 2486), 'google/gemma-3-27b-it': (434, 471),
    'meta-llama/llama-4-maverick': (1385, 2054), 'meta-llama/llama-4-scout': (1385, 2054),
    'mistralai/mistral-small-3.2-24b-instruct': (864, 1389),
    'openai/gpt-4o-mini': (25209, 36999), 'openai/gpt-4o': (907, 1269),
    'openai/gpt-5.6-sol': (795, 1250), 'qwen/qwen2.5-vl-72b-instruct': (834, 1299),
    'qwen/qwen3-vl-235b-a22b-instruct': (673, 1071),
    'qwen/qwen3-vl-32b-instruct': (673, 1071), 'qwen/qwen3-vl-8b-instruct': (673, 1071),
}
ORIGINAL_OUTPUT_USAGE = {'openai/gpt-5.6-sol': 395, 'anthropic/claude-sonnet-5': 125,
                         'google/gemini-2.5-pro': 830, 'google/gemini-2.5-flash': 498}


def read_key(path):
    key = Path(path).read_text().strip()
    if not key or len(key.split()) != 1:
        raise ValueError(f'Expected one credential in {Path(path).name}')
    return key


def model_catalog(data):
    rows = data.get('data') if isinstance(data, dict) else data
    if isinstance(rows, list):
        return {row['id']: row for row in rows if row.get('id')}
    if isinstance(data, dict) and data and all('/' in model for model in data):
        return data
    raise ValueError('Expected an OpenRouter model listing')


def fetch_models(management_key, session=None):
    response = (session or requests).get(f'{API}/models', timeout=25,
                                         headers={'Authorization': f'Bearer {management_key}'})
    if response.status_code != 200:
        raise RuntimeError(f'OpenRouter model listing returned HTTP {response.status_code}')
    return model_catalog(response.json())


def key_preflight(key, session=None):
    """Read account-side restrictions before sending any paid request."""
    response = (session or requests).get(f'{API}/key', timeout=25,
                                         headers={'Authorization': f'Bearer {key}'})
    if response.status_code != 200:
        raise RuntimeError(f'OpenRouter key check returned HTTP {response.status_code}')
    info = response.json().get('data') or {}
    return {field: info.get(field) for field in ('limit', 'limit_remaining', 'limit_reset', 'usage',
                                                'is_free_tier', 'is_management_key')}


def _rate_table(row, input_tokens):
    pricing = row.get('pricing', row)
    if 'prompt' not in pricing or 'completion' not in pricing:
        raise ValueError('Model lacks published prompt/completion prices')
    active = [pricing, *(tier for tier in pricing.get('overrides', [])
                          if int(tier.get('min_prompt_tokens', 0)) <= input_tokens)]
    rates = {}
    for field in ('prompt', 'completion', 'request', 'image', 'internal_reasoning', 'input_cache_write',
                  'input_cache_write_1h'):
        rates[field] = max(float(tier.get(field) or 0) for tier in active)
        if not math.isfinite(rates[field]) or rates[field] < 0:
            raise ValueError(f'Invalid {field} price')
    return rates


def _cost(rates, input_tokens, output_tokens, images):
    prompt_rate = max(rates['prompt'], rates['input_cache_write'], rates['input_cache_write_1h'])
    output_rate = max(rates['completion'], rates['internal_reasoning'])
    return input_tokens * prompt_rate + output_tokens * output_rate + images * rates['image'] + rates['request']


def _provider_price_cap(rates):
    cap = {field: float(Decimal(str(rates[field])) * 1_000_000) for field in ('prompt', 'completion')}
    return {**cap, 'image': rates['image'], 'request': rates['request']}


def _token_bound(model, messages):
    count, image_tokens = 0, 0
    text_tokens = 32 * len(messages)
    for part in _message_parts(messages):
        if part.get('type') == 'image_url':
            count += 1
            width, height = part.get('image_url', {}).get('size', (1672, 1402))
            per_image = ORIGINAL_IMAGE_USAGE.get(model, (2400, 4800))[1]
            image_tokens += math.ceil(per_image * max(1, width * height / 1_575_000) * 1.25)
        else:
            text_tokens += len(str(part.get('text', '')).encode('utf-8'))
    return text_tokens + image_tokens, count


class OpenRouter:
    """Bounded individual chat completions for experiment and development roles."""

    def __init__(self, key, ledger, pricing, *, timeout=(20, 150), session_factory=requests.Session,
                 sleep=time.sleep, clock=time.monotonic, retry_policy=None, startup_grace=0):
        self.key, self.ledger, self.pricing = key, ledger, pricing
        self.timeout, self.session_factory, self.sleep = timeout, session_factory, sleep
        self.clock = clock
        self.startup_grace = startup_grace
        self.retry_policy = retry_policy or RetryPolicy(max_attempts=3)
        self.local = threading.local()
        self.stop = threading.Event()
        self.transport_lock = threading.Lock()
        self.transport_failures = 0
        self.last_http_response = None
        self.first_transport_failure = None
        self.pause_reason = None
        self.rate_limited_models = {}

    def _session(self):
        if not hasattr(self.local, 'session'):
            self.local.session = self.session_factory()
        return self.local.session

    def _attempt(self, wire):
        try:
            response = self._session().post(f'{API}/chat/completions', json=wire, timeout=self.timeout,
                                             headers={'Authorization': f'Bearer {self.key}'})
            status = response.status_code
            retry_after = _retry_after(response)
            try:
                raw = response.json()
            except ValueError:
                raw = {'error': {'message': 'Non-JSON response'}}
            if not isinstance(raw, dict):
                raw = {'error': {'message': 'Unexpected response shape'}}
            return status, raw, retry_after
        except requests.RequestException as error:
            cause = error
            unsent = isinstance(error, (RequestNotSent, requests.ConnectTimeout))
            seen = set()
            while isinstance(cause, BaseException) and id(cause) not in seen:
                seen.add(id(cause))
                unsent = unsent or isinstance(cause, NewConnectionError)
                cause = (getattr(cause, 'reason', None) or cause.__cause__ or cause.__context__
                         or next((arg for arg in cause.args if isinstance(arg, BaseException)), None))
            return None, {'error': {'message': type(error).__name__},
                          'transport_detail': str(error).replace(self.key, '[redacted]')[:1000],
                          'request_not_sent': unsent}, None

    def _set_transport_health(self, status):
        with self.transport_lock:
            now = self.clock()
            if status is not None:
                self.last_http_response = now
                self.first_transport_failure = None
                self.transport_failures = 0
                return
            self.transport_failures += 1
            if self.first_transport_failure is None:
                self.first_transport_failure = now
            outage = (now - self.first_transport_failure >= self.startup_grace if self.last_http_response is None
                      else now - self.last_http_response > sum(self.timeout) + 60)
            if self.transport_failures >= 3 and outage:
                self.pause_reason = 'transport_unavailable'
                self.stop.set()

    def _routing(self, provider, model, previous):
        now = time.monotonic()
        with self.transport_lock:
            limited_until = self.rate_limited_models.get(model, 0)
        if limited_until > now or (previous and previous.get('status_code') == 429):
            # Default routing considers availability while preserving the model and price caps.
            return {key: value for key, value in provider.items() if key != 'sort'}
        return provider

    def _model_cooldown(self, model):
        with self.transport_lock:
            return self.rate_limited_models.get(model, 0) > time.monotonic()

    def complete(self, request_key, payload, metadata=None, *, max_attempts=None):
        meta = dict(metadata or {})
        max_attempts = max_attempts or self.retry_policy.max_attempts
        model = payload['model']
        previous = self.ledger.latest(request_key)
        if _is_finished(previous):
            return previous
        if self.stop.is_set():
            return {**meta, 'request_key': request_key, 'status': 'blocked', 'reason': 'provider_access'}
        if self._model_cooldown(model):
            return {**meta, 'request_key': request_key, 'status': 'blocked', 'reason': 'upstream_cooldown'}
        request = meta.pop('request', None) or {**payload, 'messages': _sanitize_messages(payload['messages'])}
        input_tokens, images = _token_bound(model, request['messages'])
        max_output = payload.get('max_tokens') or payload.get('max_completion_tokens')
        if not isinstance(max_output, int) or max_output < 1:
            raise ValueError('Set an explicit output-token limit on every paid request')
        rates = _rate_table(self.pricing[model], input_tokens)
        provider = {'sort': 'throughput', **payload.get('provider', {}), 'require_parameters': True}
        if self.ledger.enforce_limit:
            provider['max_price'] = _provider_price_cap(rates)
        upper = _units(_cost(rates, input_tokens, max_output, images))
        for current_attempt in range(1, max_attempts + 1):
            if self.stop.is_set():
                break
            routing = self._routing(provider, model, previous)
            wire = {**payload, 'provider': routing}
            number, reason = self.ledger.reserve(request_key, upper, {
                **meta, 'request_key': request_key, 'model': model, 'status': 'pending',
                **({'answer': None} if 'choices' in meta else {}),
                'request': {**request, 'provider': routing},
            })
            if number is None:
                if reason == 'already_finished':
                    saved = self.ledger.latest(request_key)
                    if saved:
                        return saved
                return {**meta, 'request_key': request_key, 'status': 'blocked', 'reason': reason}
            status, raw, retry_after = self._attempt(wire)
            self._set_transport_health(status)
            response_status = _response_status(status, raw)
            message = _response_message(raw)
            text = _answer_text(message)
            choices = raw.get('choices') or [{}]
            finish = choices[0].get('finish_reason') if isinstance(choices[0], dict) else None
            if status == 200 and finish == 'length' and text is None:
                text = ''
            completed = status == 200 and text is not None and finish != 'error'
            access_block = response_status == 401 or (response_status == 402 and not
                                             _is_retryable(response_status, raw))
            retryable = not completed and (_is_transient(response_status) or
                                           (status == 200 and current_attempt < max_attempts))
            state = 'completed' if completed else 'retryable' if retryable else 'missing'
            usage = raw.get('usage') or {}
            cost = usage.get('cost') if isinstance(usage, dict) else None
            if cost is not None:
                try:
                    charged = _units(cost)
                except (ValueError, ArithmeticError):
                    charged = upper
            elif raw.get('request_not_sent') is True or status in {400, 401, 402, 403, 404, 405, 413, 422, 429}:
                charged = 0
            else:
                charged = upper
            record = {**meta, 'request_key': request_key, 'model': model,
                      'status': state, 'status_code': status, 'attempt': number,
                      'text': text, 'usage': usage, 'provider': raw.get('provider'),
                      'model_returned': raw.get('model'), 'finish_reason': finish,
                      'recorded_at': utc_now(), 'request': {**request, 'provider': routing},
                      'raw_response': raw,
                      'reserved_usd': upper / TOKEN_UNIT, 'accounted_usd': charged / TOKEN_UNIT}
            if 'choices' in meta:
                record['answer'] = parse_answer(text, meta['choices'], meta.get('parser_version')) if completed else None
            self.ledger.settle(request_key, number, charged, state, record)
            previous = record
            if access_block:
                self.pause_reason = 'provider_access'
                self.stop.set()
            if self.ledger.enforce_limit and charged > upper:
                self.pause_reason = 'provider_charge_above_reservation'
                self.stop.set()
            if response_status == 429 and (current_attempt == max_attempts or (retry_after or 0) > 25):
                with self.transport_lock:
                    self.rate_limited_models[model] = time.monotonic() + max(30, retry_after or 0)
            if state != 'retryable' or self.stop.is_set() or current_attempt == max_attempts:
                return record
            if retry_after is not None and retry_after > 25:
                return record
            policy = self.retry_policy
            backoff = min(policy.backoff_cap, policy.backoff_base * 2 ** (current_attempt - 1))
            self.sleep(retry_after if retry_after is not None else random.uniform(0, backoff))
        return {**meta, 'request_key': request_key, 'status': 'blocked', 'reason': 'provider_access'}


def resolve_key(key_file=None):
    env_key = os.environ.get('OPENROUTER_API_KEY', '').strip()
    if env_key:
        return env_key
    if key_file is not None:
        return read_key(key_file)
    raise ValueError('Set OPENROUTER_API_KEY or supply --api-key-file before dispatching requests')


def create_benchmark_client(ledger, path, models, *, key_file=None):
    key = resolve_key(key_file)
    catalog = fetch_models(key)
    unavailable = set(models) - catalog.keys()
    if unavailable:
        raise ValueError('Required models unavailable: ' + ', '.join(sorted(unavailable)))
    write_json(path / 'dispatch-catalog.json', {model: catalog[model] for model in sorted(models)})
    return OpenRouter(key, ledger, catalog)
