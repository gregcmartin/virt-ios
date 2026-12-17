"""Expose reviewed Markdown to MCP clients. A recipe is never executable."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2] / 'recipes'


def catalog():
    if ROOT.is_symlink():
        raise ValueError('Recipes must be a local directory.')
    entries = {}
    for path in sorted(ROOT.glob('*/SKILL.md')):
        name = path.parent.name
        if (not re.fullmatch('[a-z][a-z0-9-]{0,47}', name) or path.parent.is_symlink()
                or path.is_symlink() or not path.is_file() or path.stat().st_size > 32768):
            continue
        text = path.read_text(encoding='utf-8')
        header = re.match(r'---\nname: ([^\n]+)\ndescription: ([^\n]+)\n---\n', text)
        if header and header[1] == name:
            entries[name] = dict(name=name, description=header[2], instructions=text[header.end():].strip())
    return entries


def load(name):
    if name not in (entries := catalog()):
        raise ValueError('Unknown recipe. Call list_recipes first.')
    return entries[name]
