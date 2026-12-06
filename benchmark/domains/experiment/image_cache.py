"""Prepare reusable, pixel-identical experiment image assets."""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import mimetypes
import os
import tempfile
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlsplit


try:
    from PIL import Image, features
except ImportError:  # Allow offline scoring without Pillow installed.
    Image = None
    features = None

def image_to_data_url(path):
    """Encode a supported local image as an OpenRouter-compatible data URL."""
    image_path = Path(path)
    mime_by_suffix = {
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.webp': 'image/webp',
    }
    try:
        mime = mime_by_suffix[image_path.suffix.lower()]
    except KeyError as error:
        raise ValueError(f'Unsupported image extension: {image_path.suffix}') from error
    encoded = base64.b64encode(image_path.read_bytes()).decode('ascii')
    return f'data:{mime};base64,{encoded}'


IMAGE_CACHE_BYTES = 192 * 1024 * 1024


def _condition_image(condition, base):
    path = (base / condition['path']).resolve()
    if hashlib.sha256(path.read_bytes()).hexdigest() != condition['sha256']:
        raise ValueError(f"Stimulus checksum changed for {path.name}")
    with Image.open(path) as image:
        size = list(image.size)
    return {'path': str(path), 'sha256': condition['sha256'], 'size': size}


def _image_text(text, image):
    return {'role': 'user', 'content': [{'type': 'text', 'text': text},
                                        {'type': 'image_url', 'image_url': image}]}


class _ImageDataCache:
    """Reuse original or pixel-identical encoded images within a fixed memory limit."""

    def __init__(self, capacity=IMAGE_CACHE_BYTES, *, lossless=False):
        self.capacity = capacity
        self.lossless = lossless and features.check('webp')
        self.entries = OrderedDict()
        self.size = 0
        self.lock = threading.Lock()

    def get(self, image):
        path = image['path']
        key = image.get('sha256'), Path(path).suffix.lower()
        if not key[0]:
            return image_to_data_url(path)
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
            raw = Path(path).read_bytes()
            if hashlib.sha256(raw).hexdigest() != key[0]:
                raise ValueError(f'Frozen stimulus checksum changed for {Path(path).name}')
            mime = mimetypes.guess_type(path)[0]
            if mime not in {'image/png', 'image/jpeg', 'image/webp'}:
                raise ValueError(f'Unsupported frozen stimulus type for {Path(path).name}')
            if self.lossless and mime == 'image/png':
                raw, mime = _lossless_webp(raw)
            value = f'data:{mime};base64,{base64.b64encode(raw).decode("ascii")}'
            if len(value) <= self.capacity:
                while self.size + len(value) > self.capacity:
                    _, discarded = self.entries.popitem(last=False)
                    self.size -= len(discarded)
                self.entries[key] = value
                self.size += len(value)
            return value


def _lossless_webp(raw):
    with Image.open(io.BytesIO(raw)) as image:
        if image.mode != 'RGB' or getattr(image, 'n_frames', 1) != 1:
            return raw, 'image/png'
        encoded = io.BytesIO()
        image.save(encoded, format='WEBP', lossless=True, method=1)
        compact = encoded.getvalue()
        if len(compact) >= len(raw):
            return raw, 'image/png'
        with Image.open(io.BytesIO(compact)) as check:
            if check.size != image.size or check.tobytes() != image.tobytes():
                return raw, 'image/png'
        return compact, 'image/webp'


def _wire_messages(messages, image_cache=None):
    wire = []
    for message in messages:
        parts = message['content']
        if isinstance(parts, list):
            parts = [{**part, 'image_url': {'url': (image_cache.get(part['image_url']) if image_cache
                                                  else image_to_data_url(part['image_url']['path']))}}
                     if part['type'] == 'image_url' else part for part in parts]
        wire.append({**message, 'content': parts})
    return wire


def _atomic_write(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as target:
        temporary = Path(target.name)
        try:
            target.write(content)
            target.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def prepare_images(images, cache_dir, workers=4):
    if not 1 <= workers <= 4:
        raise ValueError('Image preparation requires between 1 and 4 workers')
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = cache_dir / 'manifest.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    descriptors = {image['sha256']: image for image in images}

    def prepare(image):
        source = Path(image['path'])
        checksum = image['sha256']
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError(f'Frozen stimulus checksum changed for {source.name}')
        previous = manifest.get(checksum)
        if previous:
            asset = cache_dir / previous['file']
            if asset.is_file() and hashlib.sha256(asset.read_bytes()).hexdigest() == previous['encoded_sha256']:
                return checksum, previous
        source_bytes = len(raw)
        mime = mimetypes.guess_type(source)[0]
        if mime not in {'image/png', 'image/jpeg', 'image/webp'}:
            raise ValueError(f'Unsupported frozen stimulus type for {source.name}')
        if mime == 'image/png':
            raw, mime = _lossless_webp(raw)
        extension = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp'}[mime]
        asset = cache_dir / f'{checksum}{extension}'
        _atomic_write(asset, raw)
        return checksum, {'file': asset.name, 'mime': mime, 'source_bytes': source_bytes,
                          'encoded_bytes': len(raw), 'encoded_sha256': hashlib.sha256(raw).hexdigest()}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(prepare, image) for image in descriptors.values()]
        for future in as_completed(futures):
            checksum, metadata = future.result()
            manifest[checksum] = metadata
            _atomic_write(manifest_path, json.dumps(manifest, indent=2, sort_keys=True).encode())
    return {checksum: manifest[checksum] for checksum in descriptors}


class PreparedImageCache:
    def __init__(self, cache_dir, urls=None):
        self.cache_dir = Path(cache_dir)
        self.entries = json.loads((self.cache_dir / 'manifest.json').read_text())
        self.urls = {checksum: url for checksum, url in (urls or {}).items()
                     if checksum in self.entries and isinstance(url, str)
                     and urlsplit(url).scheme in {'http', 'https'} and urlsplit(url).netloc}
        self.urls_path = self.cache_dir / 'urls.json'
        self.urls_signature = None
        self.urls_lock = threading.Lock()
        for metadata in self.entries.values():
            raw = (self.cache_dir / metadata['file']).read_bytes()
            if hashlib.sha256(raw).hexdigest() != metadata['encoded_sha256']:
                raise ValueError(f"Prepared image checksum changed for {metadata['file']}")

    def _refresh_urls(self):
        try:
            status = self.urls_path.stat()
        except FileNotFoundError:
            return
        signature = status.st_mtime_ns, status.st_size
        if signature == self.urls_signature:
            return
        with self.urls_lock:
            if signature == self.urls_signature:
                return
            urls = json.loads(self.urls_path.read_text())
            self.urls = {checksum: url for checksum, url in urls.items()
                              if checksum in self.entries and isinstance(url, str)
                              and urlsplit(url).scheme in {'http', 'https'} and urlsplit(url).netloc}
            self.urls_signature = signature

    def has_url(self, image):
        self._refresh_urls()
        return image['sha256'] in self.urls

    def get(self, image):
        checksum = image['sha256']
        metadata = self.entries[checksum]
        self._refresh_urls()
        if checksum in self.urls:
            return self.urls[checksum]
        raw = (self.cache_dir / metadata['file']).read_bytes()
        return f"data:{metadata['mime']};base64,{base64.b64encode(raw).decode('ascii')}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', type=Path)
    parser.add_argument('--cache-dir', type=Path)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    plan = json.loads((args.run_dir / 'experiment.json').read_text())
    images = [image for task in plan['tasks'] for image in (task['image'], task['clean'])]
    manifest = prepare_images(images, args.cache_dir or args.run_dir / 'image-cache', args.workers)
    print(json.dumps({'images': len(manifest), 'source_bytes': sum(row['source_bytes'] for row in manifest.values()),
                      'encoded_bytes': sum(row['encoded_bytes'] for row in manifest.values())}))


if __name__ == '__main__':
    main()
