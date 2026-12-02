"""AI Wrapped: one Instagram-story PNG from your local Claude Code + Codex logs.

Reads ~/.claude/projects and ~/.codex/sessions (read-only), asks ccusage for the
API-price value of the tokens, fills assets/story.html and screenshots it with Chrome/Edge.
Nothing leaves the machine except ccusage's own model-price lookup.

    python wrapped.py --name Alex [--out ai-wrapped-story.png]
"""
import argparse, json, os, platform, shutil, subprocess, sys, tempfile
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

HOME = Path.home()
SKILL = Path(__file__).resolve().parent.parent
SUBAGENT_TOOLS = {'spawn_agent', 'followup_task'}  # Codex; Claude sub-agents are counted by their transcript files
NOISE = ('<', '[Request interrupted', 'Caveat:', 'This session is being continued')


def open_zst(path):
    """Text stream for a .zst file, or None when this machine has no zstd reader."""
    try:
        from compression import zstd  # Python 3.14+
        return zstd.open(path, 'rt', encoding='utf-8', errors='replace')
    except ImportError:
        pass
    try:
        import io, zstandard
        return io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(open(path, 'rb')), encoding='utf-8', errors='replace')
    except ImportError:
        pass
    if shutil.which('zstd'):
        return subprocess.Popen(['zstd', '-dc', path], stdout=subprocess.PIPE, text=True, encoding='utf-8', errors='replace').stdout
    return None


def real_prompt(text):
    text = (text or '').lstrip()
    return bool(text) and not text.startswith(NOISE)


def scan(job):
    """-> (typed prompts, sub-agent prompts, first ISO timestamp, last ISO timestamp, skipped)"""
    kind, path = job
    typed = old_typed = subs = 0
    first = last = None
    try:
        fh = open_zst(path) if path.endswith('.zst') else open(path, encoding='utf-8', errors='replace')
        if fh is None:
            return 0, 0, None, None, 1
        with fh:
            for line in fh:
                head = line[:700]
                if kind == 'claude':
                    if '"user"' not in head:
                        continue
                elif not ('UserMessage' in head or 'user_message' in head or
                          (('"function_call"' in head or '"custom_tool_call"' in head) and ('spawn_agent' in line or 'followup_task' in line))):
                    continue  # tool-call lines can carry a long encrypted blob before the tool name
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                hit = False
                if kind == 'claude':
                    if d.get('isSidechain'):
                        continue
                    m = d.get('message') or {}
                    c = m.get('content')
                    if d.get('type') == 'user' and not d.get('isMeta'):
                        text = c if isinstance(c, str) else ' '.join(b.get('text', '') for b in c or [] if isinstance(b, dict) and b.get('type') == 'text')
                        if real_prompt(text):
                            typed += 1; hit = True
                else:
                    p = d.get('payload') or {}
                    pt = p.get('type')
                    item = p.get('item') or {}
                    if pt == 'item_completed' and item.get('type') == 'UserMessage':
                        if real_prompt(' '.join(b.get('text', '') for b in item.get('content') or [] if isinstance(b, dict))):
                            typed += 1; hit = True
                    elif pt == 'user_message':  # older Codex log format
                        if real_prompt(p.get('message')):
                            old_typed += 1; hit = True
                    elif pt in ('function_call', 'custom_tool_call') and p.get('name') in SUBAGENT_TOOLS:
                        subs += 1
                if hit and d.get('timestamp'):
                    t = d['timestamp']
                    first = min(first or t, t); last = max(last or t, t)
    except OSError:
        return 0, 0, None, None, 1
    return max(typed, old_typed), subs, first, last, 0  # a file logs a prompt in one format or both, never split


def is_subagent_thread(path):
    """Codex sub-agent threads: the messages in them come from the parent agent, not the user."""
    try:
        fh = open_zst(path) if path.endswith('.zst') else open(path, encoding='utf-8', errors='replace')
        with fh:
            return '"parent_thread_id"' in fh.readline()
    except Exception:
        return False


def find_jobs():
    jobs, claude_subagents = [], 0
    claude = Path(os.environ.get('CLAUDE_CONFIG_DIR') or HOME / '.claude') / 'projects'
    if claude.is_dir():
        for p in claude.rglob('*.jsonl'):
            if 'subagents' in p.parts:
                claude_subagents += 1  # one transcript per sub-agent run
            else:
                jobs.append(('claude', str(p)))
    codex = Path(os.environ.get('CODEX_HOME') or HOME / '.codex')
    for sub in ('sessions', 'archived_sessions'):
        if (codex / sub).is_dir():
            jobs += [('codex', str(p)) for p in (codex / sub).rglob('*.jsonl*') if p.name.endswith(('.jsonl', '.jsonl.zst'))]
    return jobs, claude_subagents


def scan_job(job):
    r = scan(job)
    if job[0] == 'codex' and is_subagent_thread(job[1]):
        return 0, r[1], None, None, r[4]  # keep only the sub-agents it started itself
    return r


def ccusage():
    """-> (usd, tokens) for Claude + OpenAI models at API list prices, or (None, None)."""
    npx = shutil.which('npx')
    if not npx:
        return None, None
    try:
        out = subprocess.run([npx, '-y', 'ccusage@latest', 'monthly', '--json'], capture_output=True, text=True, encoding='utf-8', timeout=900).stdout
        data = json.loads(out[out.index('{'):])
    except Exception:
        return None, None
    usd = tok = 0
    for m in data.get('monthly', []):
        for b in m.get('modelBreakdowns', []):
            if b.get('modelName', '').startswith(('claude', 'gpt', 'codex', 'o1', 'o3', 'o4')):
                usd += b.get('cost') or 0
                tok += sum(b.get(k) or 0 for k in ('inputTokens', 'outputTokens', 'cacheReadTokens', 'cacheCreationTokens'))
    return usd, tok


def short(n):
    for div, suf in ((1e12, 'T'), (1e9, 'B'), (1e6, 'M'), (1e3, 'K')):
        if n >= div:
            v = n / div
            return (f'{v:.0f}' if v >= 10 else f'{v:.1f}'.rstrip('0').rstrip('.')) + suf
    return str(int(n))


def browser():
    names = ['chrome', 'google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'msedge', 'microsoft-edge']
    paths = {
        'Windows': [r'C:\Program Files\Google\Chrome\Application\chrome.exe', r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
                    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe', r'C:\Program Files\Microsoft\Edge\Application\msedge.exe'],
        'Darwin': ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
                   '/Applications/Chromium.app/Contents/MacOS/Chromium'],
    }.get(platform.system(), [])
    for c in paths + [shutil.which(n) for n in names]:
        if c and Path(c).exists():
            return c
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--name', required=True, help='first name shown on the card')
    ap.add_argument('--out', default='ai-wrapped-story.png')
    a = ap.parse_args()

    jobs, claude_subagents = find_jobs()
    if not jobs:
        sys.exit('No Claude Code or Codex logs found in ~/.claude/projects or ~/.codex/sessions.')
    jobs.sort(key=lambda j: -os.path.getsize(j[1]))
    typed = skipped = 0; subs = claude_subagents; first = last = None
    with Pool(max(2, (os.cpu_count() or 4) - 1)) as pool:
        for t, s, f, l, sk in pool.imap_unordered(scan_job, jobs, chunksize=4):
            typed += t; subs += s; skipped += sk
            if f: first = min(first or f, f)
            if l: last = max(last or l, l)
    if not typed:
        sys.exit('Found log files but no prompts in them.')
    usd, tok = ccusage()

    d1, d2 = (datetime.fromisoformat(x.replace('Z', '+00:00')).astimezone() for x in (first, last))
    mon = lambda d: d.strftime('%b').upper()
    rng = mon(d1) if (d1.year, d1.month) == (d2.year, d2.month) else f'{mon(d1)} – {mon(d2)}' if d1.year == d2.year else f'{mon(d1)} {d1.year} – {mon(d2)} {d2.year}'
    hero = f'${usd:,.0f}' if usd else '—'
    fill = {'BG': (SKILL / 'assets' / 'bg.jpg').as_uri(), 'NAME': a.name.upper(), 'YEAR': str(d2.year), 'HERO': hero,
            'HERO_SIZE': str(min(250, int(1560 / max(len(hero), 1)))), 'PROMPTS': f'{typed + subs:,}', 'TOKENS': short(tok) if tok else '—', 'RANGE': rng}
    html = (SKILL / 'assets' / 'story.html').read_text(encoding='utf-8')
    for k, v in fill.items():
        html = html.replace('{{%s}}' % k, v)

    summary = {'typed_prompts': typed, 'subagent_prompts': subs, 'prompts_shown': typed + subs, 'tokens': tok, 'usd': round(usd, 2) if usd else None,
               'first': d1.date().isoformat(), 'last': d2.date().isoformat(), 'log_files': len(jobs), 'files_skipped': skipped}
    exe = browser()
    if not exe:
        print(json.dumps(summary)); sys.exit('Stats done, but no Chrome/Edge/Chromium found to render the image.')
    out = Path(a.out).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / 'story.html'
        page.write_text(html, encoding='utf-8')
        subprocess.run([exe, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1', '--window-size=1080,1920',
                        '--virtual-time-budget=8000', f'--user-data-dir={tmp}/profile', f'--screenshot={out}', page.as_uri()],
                       capture_output=True, timeout=180)
    summary['image'] = str(out) if out.exists() else None
    print(json.dumps(summary))
    if not out.exists():
        sys.exit('Browser ran but wrote no image.')


if __name__ == '__main__':
    main()
