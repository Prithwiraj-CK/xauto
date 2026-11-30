"""Public copy from recorded source material; never invent a thesis or a fill."""
import re
from urllib.parse import urlparse


def source_draft(source, row):
    # Keep external prose quoted, including links, rather than adopting its claims.
    thesis = row.get('thesis')
    thesis = thesis.strip() if isinstance(thesis, str) else ''
    thesis = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', thesis)
    if len(thesis) > 650:
        thesis = thesis[:650].rsplit(' ', 1)[0] + '… [continued in source]'
    sections = [f"Following {source['name']} on this one."]
    if thesis:
        sections.append(f"{source['name']}'s take (quoted):\n“{thesis}”")
    else:
        sections.append('The source shared no written thesis.')
    media = [row.get('mediaUrl')] + [x.get('url') for x in row.get('images', []) if isinstance(x, dict)]
    links = []
    for url in media:
        if not isinstance(url, str) or len(url) > 350:
            continue
        parsed = urlparse(url)
        if parsed.scheme == 'https' and parsed.hostname == 'socialimages.pump.fun' and url not in links:
            links.append(url)
    if links:
        sections.append('Source attachment (not independently verified):\n' + links[0])
    cap = row.get('calledOutAtMcap')
    if isinstance(cap, (int, float)) and 0 < cap < float('inf'):
        sections.append(f"Source call: ${cap:,.0f} market cap. This is the caller's level, not our entry.")
    sections.append(f"Source: {source['profile']}\nCall: https://pump.fun/coin/{row['mint']}?highlight_callout={row['calloutId']}")
    return '\n\n'.join(sections)
