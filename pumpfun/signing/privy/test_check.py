import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('privy_check', Path(__file__).with_name('check.py'))
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class BoundaryTests(unittest.TestCase):
    def test_other_wallet_cannot_pass(self):
        result = check.wallet_report({'address': 'another-wallet', 'chain_type': 'solana'})
        self.assertEqual(result['status'], 'blocked')

    def test_metadata_never_enables_signing(self):
        result = check.wallet_report({'address': check.EXPECTED_ADDRESS, 'chain_type': 'solana',
                                     'owner_id': 'owner', 'additional_signers': [{'id': 'signer'}]})
        self.assertEqual(result['status'], 'wallet_metadata_verified')
        self.assertFalse(result['signing_enabled'])
        self.assertFalse(result['signing_permissions_verified'])

    def test_wallet_secret_field_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'privy.env'
            path.write_text('WALLET_PRIVATE_KEY=synthetic-test-value\n')
            path.chmod(0o600)
            with self.assertRaisesRegex(ValueError, 'UNEXPECTED_CREDENTIAL_FIELD'):
                check.credentials(path)

    def test_publicly_readable_credentials_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'privy.env'
            path.write_text('PRIVY_APP_ID=synthetic\n')
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, 'INSECURE_CREDENTIAL_PERMISSIONS'):
                check.credentials(path)


if __name__ == '__main__':
    unittest.main()
