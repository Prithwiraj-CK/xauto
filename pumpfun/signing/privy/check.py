"""Read public wallet metadata using Privy app credentials. Never import or sign."""
import base64
import json
import os
from pathlib import Path
import re
import stat
import urllib.error
import urllib.request
import urllib.parse
from datetime import datetime, timezone

EXPECTED_ADDRESS = '6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL'
CONFIG = Path.home() / '.config/sinclair-call-desk/privy.env'
OUTPUT = Path(__file__).resolve().parents[2] / 'data/privy-status.json'


def credentials(path):
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('UNSAFE_CREDENTIAL_FILE')
    if path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid():
        raise ValueError('INSECURE_CREDENTIAL_PERMISSIONS')
    allowed = {'PRIVY_APP_ID', 'PRIVY_APP_SECRET', 'PRIVY_WALLET_ID'}
    values = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        name, sep, value = line.partition('=')
        if not sep or name.strip() not in allowed:
            raise ValueError('UNEXPECTED_CREDENTIAL_FIELD')
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name.strip() in values:
            raise ValueError('DUPLICATE_CREDENTIAL_FIELD')
        values[name.strip()] = value
    for key in ['PRIVY_APP_ID', 'PRIVY_APP_SECRET']:
        if not values.get(key) or values[key].startswith('PASTE_'):
            raise ValueError('INCOMPLETE_CREDENTIALS')
    wallet_id = values.get('PRIVY_WALLET_ID', '')
    if wallet_id.startswith('PASTE_'):
        wallet_id = ''
    if wallet_id and not re.fullmatch(r'[A-Za-z0-9_-]+', wallet_id):
        raise ValueError('INVALID_WALLET_ID')
    values['PRIVY_WALLET_ID'] = wallet_id
    return values


def wallet_report(wallet):
    matches = wallet.get('address') == EXPECTED_ADDRESS and wallet.get('chain_type') == 'solana'
    return {
        'authenticated': True,
        'wallet_address_matches': matches,
        'wallet_imported': wallet.get('imported_at') is not None,
        'wallet_archived': wallet.get('archived_at') is not None,
        'owner_present': bool(wallet.get('owner_id')),
        'policy_count': len(wallet.get('policy_ids') or []),
        'additional_signer_count': len(wallet.get('additional_signers') or []),
        'status': 'wallet_metadata_verified' if matches and not wallet.get('archived_at') else 'blocked',
        # Metadata is not evidence of permission scope or enabled execution.
        'signing_permissions_verified': False,
        'signing_enabled': False,
        'live_trading_enabled': False,
    }


def discovery_report(body):
    rows = body.get('data')
    if not isinstance(rows, list):
        raise ValueError('INVALID_API_RESPONSE')
    matches = [w for w in rows if w.get('address') == EXPECTED_ADDRESS
               and w.get('chain_type') == 'solana' and not w.get('archived_at')]
    # Do not guess an identity when duplicates or unexamined pages exist.
    if len(matches) > 1 or body.get('next_cursor'):
        return {'authenticated': True, 'status': 'blocked', 'error': 'AMBIGUOUS_WALLET_LOOKUP'}
    if matches:
        return wallet_report(matches[0])
    return {'authenticated': True, 'wallet_address_matches': False,
            'status': 'awaiting_wallet_import', 'signing_enabled': False,
            'live_trading_enabled': False}


def main():
    report = {'checked_at': datetime.now(timezone.utc).isoformat(),
              'authenticated': False, 'status': 'blocked',
              'signing_enabled': False, 'live_trading_enabled': False}
    try:
        values = credentials(CONFIG)
        auth = base64.b64encode((values['PRIVY_APP_ID'] + ':' + values['PRIVY_APP_SECRET']).encode()).decode()
        wallet_id = values['PRIVY_WALLET_ID']
        endpoint = ('/v1/wallets/' + wallet_id if wallet_id else
                    '/v1/wallets?' + urllib.parse.urlencode({
                        'address': EXPECTED_ADDRESS, 'chain_type': 'solana', 'limit': 100}))
        request = urllib.request.Request(
            'https://api.privy.io' + endpoint,
            headers={'Authorization': 'Basic ' + auth, 'privy-app-id': values['PRIVY_APP_ID'],
                     'User-Agent': 'sinclair-privy-setup/1.0'},
            method='GET')
        # Never redirect an authenticated request to another destination.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
            wallet = json.loads(response.read(1048576))
        report.update(wallet_report(wallet) if wallet_id else discovery_report(wallet))
    except ValueError as error:
        safe = {'UNSAFE_CREDENTIAL_FILE', 'INSECURE_CREDENTIAL_PERMISSIONS',
                'UNEXPECTED_CREDENTIAL_FIELD', 'DUPLICATE_CREDENTIAL_FIELD',
                'INCOMPLETE_CREDENTIALS', 'INVALID_WALLET_ID'}
        report['error'] = str(error) if str(error) in safe else 'INVALID_API_RESPONSE'
    except FileNotFoundError:
        report['error'] = 'CREDENTIALS_NOT_CONFIGURED'
    except urllib.error.HTTPError as error:
        report['error'] = 'WALLET_QUERY_REJECTED'
        report['http_status'] = error.code
    except Exception:
        report['error'] = 'WALLET_QUERY_FAILED'
    OUTPUT.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(OUTPUT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(report))
    return 0 if report['status'] in {'wallet_metadata_verified', 'awaiting_wallet_import'} else 1


if __name__ == '__main__':
    raise SystemExit(main())
