"""Optional hand-off to a network-enabled curl process on a restricted runner."""

import argparse
import json as wire_json
import os
import time
import uuid
from pathlib import Path

import requests


HOST = 'https://openrouter.ai/api/v1/'


class RequestNotSent(requests.ConnectionError):
    """The transport ended before sending any request body."""


class Http2Session:
    """Share a multiplexed HTTP/2 connection across Python worker threads."""

    def __init__(self):
        import httpx

        self.httpx = httpx
        self.client = httpx.Client(http2=True, limits=httpx.Limits(max_connections=8,
                                                                max_keepalive_connections=8))

    def request(self, method, url, *, timeout=180, **kwargs):
        connect, read = timeout if isinstance(timeout, tuple) else (30, timeout)
        limits = self.httpx.Timeout(connect=connect, read=read, write=60, pool=read)
        try:
            return self.client.request(method, url, timeout=limits, **kwargs)
        except (self.httpx.ConnectError, self.httpx.ConnectTimeout, self.httpx.PoolTimeout) as error:
            raise RequestNotSent(str(error)) from error
        except self.httpx.TimeoutException as error:
            raise requests.Timeout(str(error)) from error
        except self.httpx.HTTPError as error:
            raise requests.ConnectionError(str(error)) from error

    def get(self, url, **kwargs):
        return self.request('GET', url, **kwargs)

    def post(self, url, **kwargs):
        return self.request('POST', url, **kwargs)


def private_write(path, text):
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8'
    ) as stream:
        stream.write(text)


def write_job(folder, method, url, payload, timeout, headers):
    if not url.startswith(HOST):
        raise ValueError('The curl hand-off only supports the configured OpenRouter API')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    job = folder / uuid.uuid4().hex
    job.mkdir(mode=0o700)
    if isinstance(timeout, tuple):
        timeout = sum(timeout)
    timeout = min(float(timeout or 180), 330)
    options = [
        ('url', url), ('request', method), ('output', str(job / 'body.json')),
        ('dump-header', str(job / 'headers')), ('max-time', str(timeout)),
        ('connect-timeout', '12'), ('proto', '=https'), ('max-redirs', '0'),
        ('write-out', f"%output{{{job / 'transfer-end'}}}%{{exitcode}} %{{size_upload}}\n"),
    ]
    options.extend(('header', f'{k}: {v}') for k, v in (headers or {}).items())
    if payload is not None:
        private_write(job / 'input.json', wire_json.dumps(payload, ensure_ascii=False))
        options.extend([('header', 'Content-Type: application/json'), ('header', 'Expect:'),
                        ('data-binary', '@' + str(job / 'input.json'))])
    config = 'no-location\nhttp1.1\nsilent\nshow-error\n' + ''.join(
        f'{key} = {wire_json.dumps(value)}\n' for key, value in options
    )
    private_write(job / 'draft', config)
    (job / 'draft').rename(job / 'pending')
    return job


def load_response(job):
    response = requests.Response()
    response.encoding = 'utf-8'
    headers = job / 'headers'
    marker = job / 'transfer-end'
    transfer = marker.read_text().split() if marker.exists() else []
    transfer_status = transfer[0] if transfer else ''
    if len(transfer) == 2 and transfer_status != '0' and transfer[1] == '0' and (job / 'input.json').exists():
        raise RequestNotSent('OpenRouter request body was not sent')
    if transfer_status == '28':
        raise requests.Timeout('OpenRouter transfer timed out')
    if not headers.exists():
        raise requests.ConnectionError('OpenRouter connection ended before response headers')
    for line in headers.read_text(errors='replace').splitlines():
        if line.startswith('HTTP/'):
            response.status_code = int(line.split()[1])
            response.headers.clear()
        elif ':' in line:
            key, value = line.split(':', 1)
            response.headers[key] = value.strip()
    if response.status_code is None or response.status_code < 200 or transfer_status not in ('', '0'):
        raise requests.ConnectionError('OpenRouter did not send HTTP response headers')
    body = job / 'body.json'
    response._content = body.read_bytes() if body.exists() else b''
    return response


class CurlSession:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.headers = {}

    def request(self, method, url, *, json=None, headers=None, timeout=180):
        job = write_job(self.folder, method, url, json, timeout, self.headers | (headers or {}))
        deadline = time.monotonic() + 480
        try:
            while not (job / 'done').exists():
                marker = job / 'transfer-end'
                if marker.exists() and marker.read_bytes().endswith(b'\n'):
                    break
                if time.monotonic() >= deadline:
                    try:
                        (job / 'pending').rename(job / 'unsent')
                    except FileNotFoundError:
                        raise requests.Timeout('Network worker did not finish the curl hand-off') from None
                    raise RequestNotSent('Network worker never claimed the request')
                time.sleep(0.2)
            return load_response(job)
        finally:
            for name in ('pending', 'claimed', 'unsent', 'input.json', 'body.json', 'headers', 'done', 'transfer-end'):
                (job / name).unlink(missing_ok=True)
            try:
                job.rmdir()
            except OSError:
                pass

    def get(self, url, **kwargs):
        return self.request('GET', url, **kwargs)

    def post(self, url, **kwargs):
        return self.request('POST', url, **kwargs)


def claim_batch(folder, config, limit=24):
    jobs = []
    for pending in sorted(Path(folder).glob('*/pending'), key=lambda p: p.parent.name):
        if len(jobs) == limit:
            break
        try:
            claimed = pending.rename(pending.with_name('claimed'))
        except FileNotFoundError:
            continue
        jobs.append(claimed)
    if jobs:
        private_write(config, '\nnext\n'.join(path.read_text() for path in jobs))
    return [str(job.parent) for job in jobs]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['claim', 'finish'])
    parser.add_argument('folder', type=Path)
    parser.add_argument('files', nargs='+')
    parser.add_argument('--limit', type=int, default=24)
    args = parser.parse_args()
    if args.action == 'claim':
        print(wire_json.dumps(claim_batch(args.folder, Path(args.files[0]), args.limit)))
        return
    for path in args.files:
        job = Path(path)
        if job.parent == args.folder:
            try:
                (job / 'done').touch()
            except FileNotFoundError:
                continue


if __name__ == '__main__':
    main()
