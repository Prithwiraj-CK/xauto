"""Anonymous public copy, with private provenance kept for the execution audit."""
import re
from urllib.parse import urlparse

INTERNAL_MARKER = '\n\n[Internal provenance — never publish]\n'


def public_draft(draft):
    return draft.split(INTERNAL_MARKER, 1)[0]


def source_draft(source, row):
    coin = row.get('coin') or {}
    symbol = re.sub(r'[^A-Za-z0-9_]', '', str(coin.get('symbol') or ''))[:24]
    title = '$' + symbol if symbol else 'This coin'
    thesis = re.sub(r'\s+', ' ', str(row.get('thesis') or '')).strip()
    # A source mention or first-person caller claim is private even inside their thesis.
    if (source['name'].lower() in thesis.lower()
            or re.search(r'https?://pump\.fun/(?:profile|callouts)/|highlight_callout=|@(?:\[[^\]]*\]\([^)]*\)|[\w]+)', thesis, re.I)
            or re.search(r"\b(?:i|i['’]m|im|i['’]ve|ive|i['’]ll|i['’]d|my|me|mine|we['’]ve)\b", thesis, re.I)):
        thesis = ''
    if re.search(r'\bpaired\b.*\bduck\b', thesis, re.I):
        sections = [title + ' — watching the duck-pairing angle.',
                    'The question is whether attention on the duck carries into this pair.']
    elif thesis and len(thesis.split()) >= 5 and not re.fullmatch(r'[\W\dA-Z ]+', thesis):
        # Explicitly a thesis, never described as independently verified news.
        angle = thesis[:240].rsplit(' ', 1)[0] + '…' if len(thesis) > 240 else thesis
        sections = [title + ' — on watch.', 'Angle to verify: ' + angle]
    else:
        sections = [title + ' — on watch.']
    media = [row.get('mediaUrl')] + [x.get('url') for x in row.get('images', []) if isinstance(x, dict)]
    for url in media:
        if isinstance(url, str) and len(url) <= 350:
            parsed = urlparse(url)
            if parsed.scheme == 'https' and parsed.hostname == 'socialimages.pump.fun':
                sections.append('Context image (unverified): ' + url)
                break
    sections.append(f"Chart: https://pump.fun/coin/{row['mint']}\nCA: {row['mint']}")
    # Existing worker versions validate these audit lines before reserving money.
    # The publisher removes the envelope before sending anything to Pump.
    return '\n\n'.join(sections) + INTERNAL_MARKER + f"Source: {source['profile']}\nCall: https://pump.fun/coin/{row['mint']}?highlight_callout={row['calloutId']}"
