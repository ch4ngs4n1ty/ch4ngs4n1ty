"""Builds the "04 / GITHUB STATS" card from live GitHub API data.

Writes assets/readme-stats.svg and assets/readme-stats-mobile.svg, plus the
matching alt text and "Text version" entry between the github-stats markers in
README.md. Run daily by .github/workflows/github-stats.yml:

    GITHUB_TOKEN=... python3 assets/update_github_stats.py

Every number comes from the API. A stat the token is not allowed to read is
left off the card; any other failure stops the run and keeps the last card.
Private repositories are filtered out, and no repository names are written.
"""
import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from html import escape

import make_readme_svgs as kit
from make_readme_svgs import GOLD, GRID_OP, MUTED, f, hexagon, mono_w, svg, text

LOGIN = 'ch4ngs4n1ty'
API = 'https://api.github.com'
README = kit.OUT.parent / 'README.md'
MAX_BARS = 5


# ── Data ────────────────────────────────────────────────────────────────────
def call(path, payload=None):
    req = urllib.request.Request(API + path, data=json.dumps(payload).encode() if payload else None, headers={
        'Accept': 'application/vnd.github+json',
        'Authorization': f'Bearer {os.environ["GITHUB_TOKEN"]}',
    })
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)


def fetch_repos():
    """Public repositories owned by LOGIN, forks included."""
    repos, page = [], 1
    while True:
        batch = call(f'/users/{LOGIN}/repos?type=owner&per_page=100&page={page}')
        repos += batch
        if len(batch) < 100:
            break
        page += 1
    return [r for r in repos if not r['private']]


def fetch_contributions():
    """The total shown on the profile's contribution graph, or None if the token may not read it."""
    query = ('query($login: String!) { user(login: $login) { contributionsCollection { '
             'contributionCalendar { totalContributions } } } }')
    try:
        res = call('/graphql', {'query': query, 'variables': {'login': LOGIN}})
    except urllib.error.HTTPError as err:
        if err.code != 403 or err.headers.get('Retry-After') or err.headers.get('X-RateLimit-Remaining') == '0':
            raise
        res = {'errors': [{'type': 'FORBIDDEN'}]}
    errors = res.get('errors')
    if errors:
        if all(e.get('type') in ('FORBIDDEN', 'INSUFFICIENT_SCOPES') for e in errors):
            print('::warning::Contributions are not readable with this token; leaving them off the card.')
            return None
        raise RuntimeError(f'GraphQL error: {errors}')
    return res['data']['user']['contributionsCollection']['contributionCalendar']['totalContributions']


def summarize(repos, contributions):
    sources = [r for r in repos if not r['fork']]
    ranked = sorted(Counter(r['language'] for r in sources if r['language']).items(),
                    key=lambda kv: (-kv[1], kv[0].lower()))
    if not ranked:
        raise RuntimeError('No public repositories with a language returned; keeping the last card.')
    cut = min(MAX_BARS, len(ranked))
    # Don't split a tie: languages with equal counts are all drawn or all listed.
    while 0 < cut < len(ranked) and ranked[cut - 1][1] == ranked[cut][1]:
        cut -= 1
    cut = cut or MAX_BARS
    return {'contributions': contributions, 'repos': len(repos), 'sources': len(sources),
            'top': ranked[:cut], 'rest': [name for name, _ in ranked[cut:]]}


# ── Wording shared by the SVG description, the alt text and the text version ─
def plural(n, one, many):
    return f'{n:,} {one if n == 1 else many}'


def basis(s):
    return f'primary language of {plural(s["sources"], "public, non-fork repository", "public, non-fork repositories")}'


def sentences(s):
    out = []
    if s['contributions'] is not None:
        out.append(f'{plural(s["contributions"], "contribution", "contributions")} in the last year.')
    out.append(f'{plural(s["repos"], "public repository", "public repositories")}.')
    langs = ', '.join(f'{name} {n}' for name, n in s['top'])
    out.append(f'Top languages, by {basis(s)}: {langs}.')
    if s['rest']:
        out.append(f'Also: {", ".join(s["rest"])}.')
    return ' '.join(out)


# ── Card ────────────────────────────────────────────────────────────────────
def wrap_mono(items, size, width):
    lines, cur = [], 'ALSO:'
    for i, item in enumerate(items):
        trial = f'{cur}{" · " if i else " "}{item}'
        if mono_w(trial, size) > width:
            lines.append(cur + ' ·')
            cur = item
        else:
            cur = trial
    return lines + [cur]


def languages(s, x, y, right, size):
    """Bars share one hue and a zero baseline; every bar carries its name and count."""
    body = [hexagon(x + 12, y - 6, 9, sw=1.5, dot_r=1.6),
            text(x + 36, y, 'TOP LANGUAGES', 'label', 17, fill=GOLD, extra=' letter-spacing="3"')]
    y += 34
    for line in kit.wrap(f'by {basis(s)}', size + 2, right - x):
        body.append(text(x, y, line, 'serif', size + 2, fill=MUTED))
        y += 26
    y += 12
    name_w = max(mono_w(name, size) for name, _ in s['top']) + 20
    count_w = max(mono_w(plural(n, 'repo', 'repos'), size) for _, n in s['top']) + 20
    x0, x1 = x + name_w, right - count_w
    for name, n in s['top']:
        body += [text(x, y + size * 0.35, name, 'mono', size),
                 f'<path d="M{f(x0)} {y}H{f(x1)}" stroke="{GOLD}" stroke-opacity="{GRID_OP}"/>',
                 f'<rect x="{f(x0)}" y="{y - 6}" width="{f((x1 - x0) * n / s["top"][0][1])}" height="12" rx="3" fill="{GOLD}"/>',
                 text(right, y + size * 0.35, plural(n, 'repo', 'repos'), 'mono', size, anchor='end')]
        y += 38
    if s['rest']:
        y += 6
        for line in wrap_mono(s['rest'], size - 1, right - x):
            body.append(text(x, y, line, 'mono', size - 1, fill=MUTED))
            y += 26
    return body, y


def card(s, W, name):
    mobile = W <= 800
    pad = 44 if mobile else 60
    forks = s['repos'] - s['sources']
    figures = [(f'{s["repos"]:,}', 'PUBLIC REPOS', f'including {plural(forks, "fork", "forks")}' if forks else 'on GitHub')]
    if s['contributions'] is not None:
        figures.insert(0, (f'{s["contributions"]:,}', 'CONTRIBUTIONS', 'in the last year'))
    col = 256
    body = []

    def draw_figures(top):
        for i, (value, label, caption) in enumerate(figures):
            x = pad + i * col
            body.append(text(x, top, label, 'label', 17, fill=GOLD))
            body.append(text(x, top + 72, value, 'serif', 64))
            body.append(text(x, top + 106, caption, 'serif', 21, fill=MUTED))

    if mobile:
        draw_figures(74)
        body.append(f'<path d="M{pad} 212H{W - pad}" stroke="{GOLD}" stroke-opacity="{GRID_OP}"/>')
        langs, bottom = languages(s, pad, 258, W - pad, 19)
        H = bottom + 24
    else:
        rule = pad + len(figures) * col
        langs, bottom = languages(s, rule + 40, 74, W - pad, 17)
        H = max(bottom + 24, 230)
        draw_figures(H / 2 - 46)
        body.append(f'<path d="M{rule} 46V{H - 46}" stroke="{GOLD}" stroke-opacity="{GRID_OP}"/>')
    out = svg(W, H, 'GitHub stats', sentences(s), '\n'.join(body + langs))
    kit.write(name, out.replace('Generated by assets/make_readme_svgs.py', 'Generated by assets/update_github_stats.py'))


# ── README ──────────────────────────────────────────────────────────────────
def replace_block(readme, key, content):
    pattern = rf'(<!-- {key}:start[^\n]*-->\n).*?(<!-- {key}:end -->)'
    readme, n = re.subn(pattern, lambda m: m[1] + content + '\n' + m[2], readme, flags=re.S)
    if n != 1:
        raise RuntimeError(f'Expected one {key} block in README.md, found {n}.')
    return readme


def update_readme(s):
    alt = escape(f'GitHub stats. {sentences(s)}')
    picture = ('<p><picture><source media="(max-width: 600px)" srcset="assets/readme-stats-mobile.svg">'
               f'<img src="assets/readme-stats.svg" width="100%" alt="{alt}"></picture></p>')
    rows = []
    if s['contributions'] is not None:
        rows.append(f'- **Contributions in the last year:** {s["contributions"]:,}')
    rows.append(f'- **Public repositories:** {s["repos"]:,}')
    langs = ', '.join(f'{name} ({n})' for name, n in s['top'])
    also = f'; also {", ".join(s["rest"])}' if s['rest'] else ''
    rows.append(f'- **Top languages**, by {basis(s)}: {langs}{also}')
    readme = README.read_text(encoding='utf-8')
    readme = replace_block(readme, 'github-stats-card', picture)
    readme = replace_block(readme, 'github-stats-text', '\n'.join(rows))
    README.write_text(readme, encoding='utf-8')


def build(repos, contributions):
    s = summarize(repos, contributions)
    card(s, 1200, 'readme-stats.svg')
    card(s, 600, 'readme-stats-mobile.svg')
    update_readme(s)


if __name__ == '__main__':
    build(fetch_repos(), fetch_contributions())
