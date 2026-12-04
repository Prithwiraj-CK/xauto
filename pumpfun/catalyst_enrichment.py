"""Fast, bounded coin & catalyst enrichment for Pump.fun callouts (4s timeout)."""
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

DEFAULT_TIMEOUT = 4
USER_AGENT = 'SinclairCallDesk/1.0'
X_STATUS_RE = re.compile(r'https?://(?:x|twitter)\.com/([A-Za-z0-9_]{1,30})/status/(\d+)', re.I)


def _fetch_bytes(url, opener=None, timeout=DEFAULT_TIMEOUT, max_bytes=8 * 1024 * 1024):
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with opener(req, timeout=timeout) as resp:
        chunks = []
        size = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                break
            chunks.append(chunk)
        return b''.join(chunks)


def _flight_json_values(text):
    data = text.encode('utf-8', errors='ignore')
    offset = 0
    while offset < len(data):
        colon = data.find(b':', offset)
        if colon < 0:
            return
        start = colon + 1
        if data[start:start + 1] == b'T':
            comma = data.find(b',', start)
            if comma < 0:
                return
            try:
                size = int(data[start + 1:comma], 16)
            except ValueError:
                return
            offset = comma + 1 + size
            if offset > len(data):
                return
            continue
        end = data.find(b'\n', start)
        if end < 0:
            end = len(data)
        try:
            yield json.loads(data[start:end])
        except ValueError:
            pass
        offset = end + 1


def parse_pump_coin_html(html, mint):
    chunks = []
    for script in re.findall(r'<script[^>]*>(.*?)</script>', html or '', re.S):
        m = re.fullmatch(r'self\.__next_f\.push\((.*)\)', script)
        if m:
            try:
                arr = json.loads(m[1])
                chunks.append(arr[1] if isinstance(arr[1], str) else '')
            except (ValueError, IndexError):
                pass
    coin_info = {}
    callouts = []
    seen_notes = set()

    def walk(v):
        if isinstance(v, dict):
            if v.get('mint') == mint or v.get('coinMint') == mint:
                src = v.get('coin') if isinstance(v.get('coin'), dict) else v
                for k in ('name', 'symbol', 'description', 'twitter', 'website', 'telegram', 'usd_market_cap'):
                    if src.get(k) and not coin_info.get(k):
                        coin_info[k] = src[k]
            call = v.get('callout')
            if isinstance(call, dict) and call.get('thesis') and (v.get('coinMint') == mint or v.get('mint') == mint):
                note = re.sub(r'\s+', ' ', str(call.get('thesis') or '')).strip()
                note = re.sub(r'@\[[^\]]*\]\([^)]*\)', '', note).strip()
                if note and note not in seen_notes and len(callouts) < 3:
                    seen_notes.add(note)
                    callouts.append(note[:220])
            for child in v.values():
                walk(child)
        elif isinstance(v, list):
            for child in v:
                walk(child)

    for value in _flight_json_values(''.join(chunks)):
        walk(value)
    if callouts:
        coin_info['public_callouts'] = callouts
    return coin_info


def fetch_pump_coin(mint, opener=None, timeout=DEFAULT_TIMEOUT):
    if not mint:
        return {}
    try:
        html = _fetch_bytes(f'https://pump.fun/coin/{urllib.parse.quote(mint, safe="")}', opener=opener, timeout=timeout).decode('utf-8', errors='ignore')
        return parse_pump_coin_html(html, mint)
    except Exception:
        return {}


def fetch_dexscreener(mint, opener=None, timeout=DEFAULT_TIMEOUT):
    if not mint:
        return {}
    try:
        raw = _fetch_bytes(
            'https://api.dexscreener.com/token-pairs/v1/solana/' + urllib.parse.quote(mint, safe=''),
            opener=opener,
            timeout=timeout,
            max_bytes=2 * 1024 * 1024,
        )
        pairs = json.loads(raw.decode('utf-8', errors='ignore'))
        if not isinstance(pairs, list):
            return {}
        matching = [p for p in pairs if isinstance(p, dict) and (p.get('baseToken') or {}).get('address') == mint]
        if not matching:
            return {}
        best = max(matching, key=lambda p: float(((p.get('liquidity') or {}).get('usd')) or 0))
        info = best.get('info') or {}
        websites = [w.get('url') for w in (info.get('websites') or []) if isinstance(w, dict) and w.get('url')]
        socials = [
            {'type': s.get('type'), 'url': s.get('url')}
            for s in (info.get('socials') or [])
            if isinstance(s, dict) and s.get('url')
        ]
        return {
            'name': (best.get('baseToken') or {}).get('name'),
            'symbol': (best.get('baseToken') or {}).get('symbol'),
            'market_cap_usd': best.get('marketCap') or best.get('fdv'),
            'liquidity_usd': (best.get('liquidity') or {}).get('usd'),
            'volume_h24_usd': (best.get('volume') or {}).get('h24'),
            'websites': websites[:3],
            'socials': socials[:4],
        }
    except Exception:
        return {}


def extract_x_status_url(*candidates):
    for item in candidates:
        if not item:
            continue
        m = X_STATUS_RE.search(str(item))
        if m:
            return f'https://x.com/{m.group(1)}/status/{m.group(2)}', m.group(1), m.group(2)
    return None, None, None


def _verified_x_media_url(url):
    if not isinstance(url, str):
        return None
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme == 'https' and parsed.hostname == 'pbs.twimg.com' and parsed.path.startswith('/media/'):
        return url.strip()
    return None


def fetch_x_post(url, opener=None, timeout=DEFAULT_TIMEOUT):
    status_url, handle, tweet_id = extract_x_status_url(url)
    if not tweet_id:
        return {}
    # 1. Try public X syndication JSON (has text, metrics, and media)
    try:
        raw = _fetch_bytes(
            f'https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&token=a',
            opener=opener,
            timeout=timeout,
            max_bytes=1024 * 1024,
        )
        data = json.loads(raw.decode('utf-8', errors='ignore'))
        if isinstance(data, dict) and data.get('text'):
            user = data.get('user') or {}
            if (user.get('screen_name') or '').lower() != handle.lower():
                return {}
            if data.get('id_str') and str(data['id_str']) != tweet_id:
                return {}
            proof_img = None
            for media in (data.get('mediaDetails') or []):
                if isinstance(media, dict):
                    proof_img = _verified_x_media_url(media.get('media_url_https'))
                    if proof_img:
                        break
            if not proof_img:
                for photo in (data.get('photos') or []):
                    if isinstance(photo, dict):
                        proof_img = _verified_x_media_url(photo.get('url'))
                        if proof_img:
                            break
            return {
                'url': status_url,
                'author_name': user.get('name'),
                'author_handle': user.get('screen_name') or handle,
                'text': re.sub(r'\s+', ' ', str(data.get('text') or '')).strip()[:2000],
                'likes': data.get('favorite_count'),
                'replies': data.get('conversation_count'),
                'proof_image_url': proof_img,
            }
    except Exception:
        pass
    # 2. Fallback to public Twitter oEmbed
    try:
        oembed_url = 'https://publish.twitter.com/oembed?omit_script=1&url=' + urllib.parse.quote(status_url, safe='')
        raw = _fetch_bytes(oembed_url, opener=opener, timeout=timeout, max_bytes=512 * 1024)
        data = json.loads(raw.decode('utf-8', errors='ignore'))
        if isinstance(data, dict) and data.get('html'):
            # The paragraph is the post; the blockquote footer is author/date.
            paragraph = re.search(r'<p\b[^>]*>(.*?)</p>', str(data['html']), re.S | re.I)
            if not paragraph:
                return {}
            plain = html.unescape(re.sub(r'<[^>]+>', ' ', paragraph.group(1)))
            plain = re.sub(r'\s+', ' ', plain).strip()
            return {
                'url': status_url,
                'author_name': data.get('author_name'),
                'author_handle': handle,
                'text': plain[:2000],
                'proof_image_url': None,
            }
    except Exception:
        pass
    return {}


def enrich_signal(mint, row=None, opener=None, timeout=DEFAULT_TIMEOUT):
    row = row or {}
    coin = row.get('coin') or {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        pump_future = pool.submit(fetch_pump_coin, mint, opener=opener, timeout=timeout)
        dex_future = pool.submit(fetch_dexscreener, mint, opener=opener, timeout=timeout)
        pump, dex = pump_future.result(), dex_future.result()

    twitter_candidates = [
        # The explicit catalyst in the call takes precedence over a token's
        # generic profile or older metadata post. Never invent a search result.
        row.get('thesis'),
        coin.get('twitter'),
        pump.get('twitter'),
        *(s.get('url') for s in (dex.get('socials') or []) if isinstance(s, dict)),
        coin.get('description'),
        pump.get('description'),
    ]
    x_post = {}
    status_url, _, _ = extract_x_status_url(*twitter_candidates)
    if status_url:
        x_post = fetch_x_post(status_url, opener=opener, timeout=timeout)

    websites = []
    for w in [coin.get('website'), pump.get('website'), *(dex.get('websites') or [])]:
        if w and w not in websites and 'pump.fun/profile' not in str(w).lower():
            websites.append(str(w)[:200])

    return {
        'coin_name': coin.get('name') or pump.get('name') or dex.get('name'),
        'symbol': coin.get('symbol') or pump.get('symbol') or dex.get('symbol'),
        'description': coin.get('description') or pump.get('description'),
        'market_cap_usd': dex.get('market_cap_usd') or pump.get('usd_market_cap') or coin.get('usd_market_cap'),
        'liquidity_usd': dex.get('liquidity_usd') or coin.get('liquidity') or row.get('liquidity'),
        'volume_h24_usd': dex.get('volume_h24_usd'),
        'websites': websites[:3],
        'socials': dex.get('socials') or ([{'type': 'twitter', 'url': pump['twitter']}] if pump.get('twitter') else []),
        'public_callouts': pump.get('public_callouts') or [],
        'x_post': x_post or None,
        'evidence_status': 'POST_FETCHED' if x_post else ('POST_UNREADABLE' if status_url else 'NO_POST_LINK'),
        'proof_image_url': x_post.get('proof_image_url') if x_post else None,
    }
