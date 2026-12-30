"""Deterministic JAR assembly from pinned code and upstream resources.

No compiler or Git installation is required. Third-party artwork stays upstream.
Only zip contents are assembled; downloaded files are never executed.
"""
import concurrent.futures
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import zipfile


def archive(entries):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_STORED) as z:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 0x20
            z.writestr(info, data)
    return out.getvalue()


def validate_recipe(recipe, request, error):
    if recipe.get('format') != 'aura-upstream-resources-1':
        raise error('Unsupported resource assembly recipe')
    code = recipe['code']
    request(code['url'])
    if not re.fullmatch('[a-f0-9]{64}', code.get('sha256', '')) or code.get('size', -1) < 0:
        raise error('Invalid code archive digest')
    sources = recipe['resources']
    if len(sources) > 5000:
        raise error('Resource recipe exceeds bounded file count')
    for digest, item in sources.items():
        request(item['url'])
        if not re.fullmatch('[a-f0-9]{64}', digest) or not re.fullmatch('[a-f0-9]{64}', item.get('sha256','')) or not 0 <= item['size'] <= 16 * 1024 * 1024:
            raise error('Invalid resource digest or size')
        if item.get('line_endings') not in (None, 'crlf'):
            raise error('Unsupported resource transformation')
        if digest != item['sha256'] and item.get('line_endings') != 'crlf':
            raise error('Unexplained resource transformation')
        if not re.fullmatch(r'https://raw\.githubusercontent\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[a-f0-9]{40}/[^?#]+', item['url']):
            raise error('Resource must use an immutable upstream Git commit')
        if '/sounds/music/' in item['url'].lower():
            raise error('Optional soundtrack files are excluded')
    count = 0
    def walk(node, depth=0):
        nonlocal count
        if depth > 3 or not isinstance(node, dict):
            raise error('Invalid nested JAR depth')
        for name, value in node.items():
            count += 1
            p = PurePosixPath(name)
            if not name or p.is_absolute() or any(v in ('', '.', '..') for v in name.split('/')) or '\\' in name or ':' in name or '/sounds/music/' in name.lower():
                raise error('Unsafe archive entry')
            if isinstance(value, dict):
                if not name.endswith('.jar'):
                    raise error('Nested archives must be JARs')
                walk(value, depth + 1)
            elif not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
                raise error('Invalid archive content digest')
    walk(recipe['entries'])
    if count > 30000:
        raise error('Archive entry count exceeds limit')


def assemble(recipe, cache, download, request, error):
    validate_recipe(recipe, request, error)
    code = download(dict(recipe['code'], path='assembly-code.zip'), cache)
    resources = recipe['resources']
    def fetch(item):
        digest, record = item
        return digest, download(dict(record, path='upstream-resource/' + digest), cache)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        fetched = dict(pool.map(fetch, resources.items()))
    with zipfile.ZipFile(code) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or len(names) > 30000:
            raise error('Invalid code archive entries')
        def content(digest):
            if digest in fetched:
                data = fetched[digest].read_bytes()
                if resources[digest].get('line_endings') == 'crlf':
                    data = data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
            else:
                if digest not in names or z.getinfo(digest).file_size > 32 * 1024 * 1024:
                    raise error('Missing or oversized code blob')
                data = z.read(digest)
            if hashlib.sha256(data).hexdigest() != digest:
                raise error('Assembly content checksum mismatch')
            return data
        def build(node):
            return archive({name: build(value) if isinstance(value, dict) else content(value) for name, value in node.items()})
        return build(recipe['entries'])
