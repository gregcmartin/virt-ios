#!/usr/bin/env python3
"""Build a source-only ZIP from an explicit list, with no Git or filesystem metadata."""
import argparse
import hashlib
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'release/files.txt'
# This single reviewed README asset is public on GitHub and excluded from source ZIPs.
README_IMAGE = 'docs/images/iphone-home.png'
README_IMAGE_SHA256 = '49703a7ccd40c53e985a5722c8677d33c95962fb2279537257ec384219aca4f8'
FORBIDDEN = re.compile(
    r'/(?:Users|home)/[^/\s]+/|-----BEGIN [A-Z ]*PRIVATE KEY-----|'
    r'(?i:\b(?:ssh-ed25519|ssh-rsa) [A-Za-z0-9+/]{32,}|\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|'
    r'\b(?:ecid|udid|serialnumber|accountid|password|auth_token)\s*[=:]\s*["\x27]?[0-9a-z-]{6,}\b|'
    r'\b(?:[a-f0-9]{8}-[a-f0-9]{16}|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})\b|'
    r'\b(?:[a-z0-9+/]{300,}={0,2}))')
CODE = {'.py','.md','.sh','.cpp','.hpp','.mm','.m','.c','.frag','.vert','.json','.command'}
FILES = {'.gitignore','.gitattributes','Makefile','LICENSE','LICENSE.GPL-2.0','requirements.in.txt',
         'requirements.txt','scripts/firmware.sha256','quickstart',MANIFEST}


def validate(path):
    p = Path(path)
    if (not re.fullmatch(r'[.a-zA-Z0-9_/-]+', path) or p.is_absolute() or '..' in p.parts
            or p.as_posix()!=path or any(part.startswith('.') for part in p.parts if part not in FILES)):
        raise ValueError(f'Unsafe release path {path}')
    if path not in FILES and p.suffix not in CODE and not (p.parts[0] in ('scripts','setup') and not p.suffix):
        raise ValueError(f'Unexpected source type {path}')
    src = ROOT / p
    if src.resolve() != src or not src.is_file() or src.stat().st_size > 512*1024:
        raise ValueError(f'Non-regular, missing, linked or oversized file {path}')
    data = src.read_bytes()
    text = data.decode('utf-8')
    if not text.strip() or b'\x00' in data or FORBIDDEN.search(text):
        raise ValueError(f'Unsafe content in {path}. Inspect locally.')
    if not p.suffix and path not in FILES and not data.startswith(b'#!'):
        raise ValueError(f'Unexpected script {path}')
    mode = 0o755 if src.stat().st_mode & 0o111 else 0o644
    if data.startswith(b'#!/bin/bash') and mode != 0o755:
        raise ValueError(f'Missing executable bit on {path}')
    return data, mode


def read_set():
    paths = (ROOT/MANIFEST).read_text().splitlines()
    if not paths or sorted(set(paths))!=paths or MANIFEST not in paths:
        raise ValueError('Expected a sorted, unique release manifest.')
    if (ROOT/'.git').exists():
        tracked = subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().strip('\0').split('\0')
        if README_IMAGE in tracked:
            image = ROOT/README_IMAGE
            if (image.resolve()!=image or not image.is_file() or image.stat().st_size > 4*1024*1024
                    or hashlib.sha256(image.read_bytes()).hexdigest()!=README_IMAGE_SHA256):
                raise ValueError('Review the README screenshot and its metadata before changing the pinned digest.')
            tracked.remove(README_IMAGE)
        if set(paths)!=set(tracked):
            raise ValueError('Review changes to the tracked files and update release/files.txt.')
    return {path:validate(path) for path in paths}


def build(files):
    directory = ROOT/'build'
    directory.mkdir(exist_ok=True)
    if directory.resolve()!=directory:
        raise ValueError('Refusing linked output directory.')
    dest = directory/'Virt-IOS-source.zip'
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        archive = Path(tmp)/dest.name
        with zipfile.ZipFile(archive,'w') as z:
            for name,(data,mode) in files.items():
                info = zipfile.ZipInfo('Virt-IOS/'+name, (1980,1,1,0,0,0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG|mode)<<16
                z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        with zipfile.ZipFile(archive) as z:
            if z.testzip() or z.namelist()!=['Virt-IOS/'+n for n in files]:
                raise ValueError('Unexpected archive contents.')
            for info in z.infolist():
                data,mode = files[info.filename.split('/',1)[1]]
                if z.read(info)!=data or info.external_attr>>16 != stat.S_IFREG|mode:
                    raise ValueError('Archive content or mode mismatch.')
        archive.replace(dest)
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    print(f'{digest}  {dest.name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    selected = read_set()
    if parser.parse_args().check:
        print(f'{len(selected)} reviewed paths passed source checks.')
    else:
        build(selected)
