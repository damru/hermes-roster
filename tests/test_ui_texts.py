#!/usr/bin/env python3
"""Drift guard: UI texts, docs and agent rules must describe the current layout and behaviour."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEAD_PATH = re.compile(r'src/(roster|server|hermes|engine|store|providers|llmstats|catalog|autopilot)\.(py|html)\b')
SCAN = ['src/hermes_roster/roster.html', 'AGENTS.md', 'CLAUDE.md', 'README.md']
SCAN += [str(p.relative_to(ROOT)) for p in (ROOT / 'docs').rglob('*.md')]
SCAN += [str(p.relative_to(ROOT)) for p in (ROOT / '.agents').rglob('*.md')]

stale = []
for rel in SCAN:
    p = ROOT / rel
    if not p.exists():
        continue
    for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
        if DEAD_PATH.search(line):
            stale.append(f'{rel}:{n}: {line.strip()[:90]}')
assert not stale, 'dead pre-packaging paths (backend moved to src/hermes_roster/):\n' + '\n'.join(stale)

page = (ROOT / 'src/hermes_roster/roster.html').read_text(encoding='utf-8')
assert 'outils' not in page, 'non-English UI text: the page is English (see .agents/rules/page.md)'
assert 'cannot see your machine' not in page, 'stale claim: profiles are detected server-side'
assert 'recomputed in the page' not in page, 'the engine computes server-side; the page replays /api/bundle replies'
print('ok ui-texts')
