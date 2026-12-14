import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

import openvpn_setup


def encoded(pem):
    return base64.b64encode(pem).decode('ascii')


def server_reply(csr, *, wrong_key=False):
    request = x509.load_der_x509_csr(base64.b64decode(csr, validate=True))
    assert request.is_signature_valid
    assert request.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == 'cxstudio-client'
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Isolated Test CA')])
    now = datetime.now(timezone.utc)
    builder = x509.CertificateBuilder().issuer_name(ca_name).not_valid_before(now).not_valid_after(now + timedelta(days=1))
    ca = (builder.subject_name(ca_name).serial_number(1).public_key(ca_key.public_key())
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True).sign(ca_key, hashes.SHA256()))
    cert = (builder.subject_name(request.subject).serial_number(2)
            .public_key(ca_key.public_key() if wrong_key else request.public_key())
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    # The profile writer checks this framing and defers the actual protocol key to OpenVPN.
    tls = (b'-----BEGIN OpenVPN tls-crypt-v2 client key-----\n' + base64.b64encode(bytes(256)) +
           b'\n-----END OpenVPN tls-crypt-v2 client key-----\n')
    return tuple(encoded(item) for item in (ca.public_bytes(serialization.Encoding.PEM),
                                            cert.public_bytes(serialization.Encoding.PEM), tls))


class OpenVpnProfileTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        mocked_home = patch.object(Path, 'home', return_value=self.home)
        mocked_home.start()
        self.addCleanup(mocked_home.stop)
        self.folder = self.home / '.curocx' / 'studio-profiles'
        self.target = ('vpn.example.test', 'root', '', 22, 1194)
        self.secured = []

    def private_file(self, path):
        self.assertEqual(path.stat().st_size, 0)
        self.secured.append(path)

    def test_profile_contains_issued_key_and_tunnel_only_routing(self):
        def fake_server(target, csr):
            self.assertEqual(target, self.target)
            self.assertEqual({path.suffix for path in self.secured}, {'.pending', '.ready'})
            self.assertNotIn('PRIVATE KEY', csr)
            return server_reply(csr)

        response = openvpn_setup.install(self.target, fake_server, self.private_file)
        self.assertNotIn('PRIVATE KEY', str(response))
        file = Path(response['profile'])
        self.assertEqual(list(self.folder.iterdir()), [file])
        profile = file.read_text()
        self.assertTrue(profile.startswith('client\n'))
        self.assertIn('remote vpn.example.test 1194\n', profile)
        self.assertIn('route-nopull\n', profile)
        self.assertNotIn('redirect-gateway', profile)
        self.assertIn('remote-cert-tls server\n', profile)
        self.assertIn('<tls-crypt-v2>\n', profile)
        private_pem = profile.split('<key>\n')[1].split('</key>')[0].encode()
        cert_pem = profile.split('<cert>\n')[1].split('</cert>')[0].encode()
        self.assertEqual(serialization.load_pem_private_key(private_pem, password=None).public_key(),
                         x509.load_pem_x509_certificate(cert_pem).public_key())

    def test_rejects_certificate_for_another_key(self):
        with self.assertRaisesRegex(ValueError, 'doğrulanamadı'):
            openvpn_setup.install(self.target, lambda _, csr: server_reply(csr, wrong_key=True), self.private_file)
        self.assertEqual([path.suffix for path in self.folder.iterdir()], ['.pending'])

    def test_ssh_auth_failure_cleans_unused_local_files(self):
        def invalid_password(_, csr):
            raise PermissionError('Doğrulama reddedildi.')

        with self.assertRaisesRegex(ValueError, 'Doğrulama reddedildi'):
            openvpn_setup.install(self.target, invalid_password, self.private_file)
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
