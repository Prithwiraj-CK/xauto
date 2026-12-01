"""Anonymous public Pump.fun callout copy with private provenance envelope."""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

INTERNAL_MARKER = '\n\n[Internal provenance — never publish]\n'
CODEX_BIN = '/opt/homebrew/bin/codex'
LLM_TIMEOUT_SECONDS = 25

CALLOUT_SYSTEM_PROMPT = """You write public Pump.fun callouts for a Solana trench trader account.

Goal: Write a short, high-conviction, human-sounding callout (1 to 3 short paragraphs, 15-75 words total) that explains WHY attention/volume can move into this coin right now, using ONLY the verified inputs provided.

Inputs you will receive:
- Coin name, ticker, current market cap, liquidity, and coin description
- Linked X post / X community / website metadata (author, text, poll/view/like counts if fetched)
- Other public holder notes on the coin page
- Private internal caller note (for angle extraction ONLY - NEVER quote verbatim, NEVER name or hint at any caller, NEVER copy personal biography like "I ran X to 6M")

How top Pump callers write (match this exact style):
1. Lead immediately with the hook/catalyst or meta angle in plain, casual trader English (lowercase or normal sentence case - NO emojis spam, NO hashtags, NO "🚀", NO AI filler like "buckle up", "worth watching", "on watch", "angle to verify", or "in conclusion").
2. Cite the concrete receipt when present in inputs (e.g., the specific X account/poll result, viral post angle, ecosystem trend, product/website, or why this ticker is the clean pair for an active runner).
3. Add a brief valuation/mcap framing line ONLY when grounded in the provided market cap (e.g., "sitting around $18k mc right after launch while the main tweet is still picking up traction" or "at $140k mc with real X community activity").
4. NEVER output Chart URLs, CA/mint strings, Solscan links, "Following...", "@caller", or disclaimers - Pump.fun automatically attaches our live position card below the text.

Hard truth & safety rules:
- Return JSON ONLY: {"action": "publish" | "skip_negative", "callout": "...", "attach_proof_image": true | false}
- If the private caller note warns against buying ("vamp", "don't buy", "scam", "rug", "wrong one"), return {"action": "skip_negative", "callout": "", "attach_proof_image": false}.
- NEVER invent tweet impressions, partnerships, dev identities, exchange listings, or comparable runner numbers that are not explicitly in the inputs.
- If inputs have NO external tweet/news/thesis (e.g., pure meme ticker + joke note only), write a sharp 1-liner around the actual coin name/meme + low-cap entry setup instead of pretending there is news."""

FORBIDDEN_PATTERNS = [
    r'https?://',
    r'pump\.fun/',
    r'solscan\.io',
    r'highlight_callout=',
    r'\bfollowing\b',
    r'\bsource:',
    r'\bca:',
    r'\bchart:',
    r'\bon watch\b',
    r'\bangle to verify\b',
    r'\bbuckle up\b',
    r'\bworth watching\b',
    r'\bin conclusion\b',
    r'🚀',
    r'(?:^|\s)#[A-Za-z0-9_]+',
    r'@(?:\[[^\]]*\]\([^)]*\)|[A-Za-z0-9_]+)',
]


def public_draft(draft):
    return draft.split(INTERNAL_MARKER, 1)[0]


def _format_mcap(value):
    try:
        mcap = float(value)
    except (TypeError, ValueError):
        return None
    if mcap <= 0:
        return None
    if mcap >= 1_000_000:
        return f'${mcap / 1_000_000:.2f}m'
    if mcap >= 1_000:
        return f'${round(mcap / 1_000)}k'
    return f'${round(mcap)}'


def _strip_private_note(source_name, text):
    cleaned = re.sub(r'\s+', ' ', str(text or '')).strip()
    cleaned = re.sub(r'@\[[^\]]*\]\([^)]*\)', '', cleaned)
    cleaned = re.sub(r'https?://pump\.fun/(?:profile|callouts)/[^\s]+', '', cleaned, flags=re.I)
    if source_name:
        cleaned = re.sub(re.escape(source_name), '', cleaned, flags=re.I)
    return re.sub(r'\s+', ' ', cleaned).strip()[:600]


def _build_inputs(source, row):
    coin = row.get('coin') or {}
    symbol = re.sub(r'[^A-Za-z0-9_]', '', str(coin.get('symbol') or ''))[:24]
    name = re.sub(r'\s+', ' ', str(coin.get('name') or '')).strip()[:80]
    mcap = row.get('calledOutAtMcap') or coin.get('usd_market_cap')
    desc = re.sub(r'\s+', ' ', str(coin.get('description') or '')).strip()[:300]
    links = {}
    for key in ('twitter', 'website', 'telegram'):
        val = str(coin.get(key) or '').strip()
        if val and 'pump.fun/profile' not in val.lower():
            links[key] = val[:200]
    return {
        'coin_name': name or None,
        'ticker': f'${symbol}' if symbol else None,
        'current_market_cap_usd': mcap,
        'current_market_cap_label': _format_mcap(mcap),
        'liquidity_usd': coin.get('liquidity') or row.get('liquidity'),
        'coin_description': desc or None,
        'linked_metadata': links or None,
        'other_public_holder_notes': None,
        'private_internal_caller_note': _strip_private_note(source.get('name', ''), row.get('thesis', '')) or None,
    }


def _extract_json_object(raw):
    text = str(raw or '').strip()
    if not text:
        return None
    fenced = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.S)
    if fenced:
        text = fenced.group(1)
    start = text.find('{')
    end = text.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _is_valid_callout(text, source_name, mint):
    if not isinstance(text, str):
        return False
    cleaned = re.sub(r'[ \t]+', ' ', text).strip()
    words = cleaned.split()
    if len(cleaned) < 12 or len(cleaned) > 600 or len(words) < 5 or len(words) > 95:
        return False
    low = cleaned.lower()
    if source_name and source_name.lower() in low:
        return False
    if mint and mint.lower() in low:
        return False
    for pat in FORBIDDEN_PATTERNS:
        if re.search(pat, cleaned, re.I):
            return False
    return True


def _run_codex(prompt, timeout=LLM_TIMEOUT_SECONDS):
    codex = CODEX_BIN if Path(CODEX_BIN).exists() else 'codex'
    env = {
        **os.environ,
        'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:' + os.environ.get('PATH', ''),
    }
    with tempfile.NamedTemporaryFile(prefix='sinclair-callout-', suffix='.txt', delete=False) as tmp:
        out_path = Path(tmp.name)
    try:
        res = subprocess.run(
            [codex, 'exec', '--skip-git-repo-check', '--sandbox', 'read-only', '-o', str(out_path), '-'],
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
            env=env,
        )
        if res.returncode != 0:
            return None
        return out_path.read_text(errors='ignore').strip() or res.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        out_path.unlink(missing_ok=True)


def _fallback_callout(source, row):
    coin = row.get('coin') or {}
    symbol = re.sub(r'[^A-Za-z0-9_]', '', str(coin.get('symbol') or ''))[:24]
    name = re.sub(r'\s+', ' ', str(coin.get('name') or '')).strip()[:60]
    label = f'${symbol}' if symbol else (name or 'this runner')
    mcap_label = _format_mcap(row.get('calledOutAtMcap') or coin.get('usd_market_cap'))
    thesis = re.sub(r'\s+', ' ', str(row.get('thesis') or '')).strip()
    private_bio = (
        (source.get('name', '') and source['name'].lower() in thesis.lower())
        or bool(re.search(r'https?://pump\.fun/(?:profile|callouts)/|highlight_callout=|@(?:\[[^\]]*\]\([^)]*\)|[\w]+)', thesis, re.I))
        or bool(re.search(r"\b(?:i|i['’]m|im|i['’]ve|ive|i['’]ll|i['’]d|my|me|mine|we['’]ve)\b", thesis, re.I))
    )
    if not private_bio and re.search(r'\bpaired\b.*\bduck\b', thesis, re.I):
        line = f'{label} is trading as the clean pair for the duck runner.'
        if mcap_label:
            line += f' sitting around {mcap_label} mc if rotation keeps flowing in.'
        return line
    if mcap_label:
        return f'taking a shot on {label} around {mcap_label} mc while early volume is picking up.'
    return f'taking a shot on {label} here while early volume and attention are picking up.'


def generate_callout_json(source, row, runner=None):
    inputs = _build_inputs(source, row)
    prompt = (
        CALLOUT_SYSTEM_PROMPT
        + '\n\nVerified inputs (JSON):\n'
        + json.dumps(inputs, ensure_ascii=False)
        + '\n\nReturn ONLY the JSON object.'
    )
    raw = (runner or _run_codex)(prompt)
    return _extract_json_object(raw)


def source_draft(source, row, use_llm=False, runner=None):
    callout = None
    if use_llm or runner is not None:
        parsed = generate_callout_json(source, row, runner=runner)
        if parsed and parsed.get('action') == 'publish':
            candidate = re.sub(r'\n{3,}', '\n\n', str(parsed.get('callout') or '')).strip()
            if _is_valid_callout(candidate, source.get('name', ''), row.get('mint', '')):
                callout = candidate
    if not callout:
        callout = _fallback_callout(source, row)
    # Existing worker versions validate these audit lines before reserving money.
    # The publisher removes the envelope before sending anything to Pump.
    return (
        callout
        + INTERNAL_MARKER
        + f"Source: {source['profile']}\nCall: https://pump.fun/coin/{row['mint']}?highlight_callout={row['calloutId']}"
    )
