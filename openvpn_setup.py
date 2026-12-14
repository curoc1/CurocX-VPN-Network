"""Build the single-client OpenVPN profile after the SSH server verifies its setup."""

import base64
import os
import secrets
from subprocess import CalledProcessError
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

SCRIPT = Path(__file__).with_name('openvpn.sh').read_text(encoding='utf-8-sig')
DEFAULT_PORT = 1194
NAME = 'OpenVPN'
CHECK_PATTERN = rb'CX_READY (ubuntu|debian)'
INSTALL_PATTERN = rb'CX_ACTIVE ([A-Za-z0-9+/=]{100,4096}) ([A-Za-z0-9+/=]{100,4096}) ([A-Za-z0-9+/=]{100,4096})'
ERRORS = {
    20: 'OpenVPN kurulum girdisi geçersiz.',
    21: 'Yönetici yetkisi gerekiyor.',
    22: 'systemd, TUN aygıtı ve ağ araçları bulunan Debian veya Ubuntu gerekiyor.',
    23: 'Bu OpenVPN kurulumu zaten var veya başka bir kurulum sürüyor.',
    24: 'UDP portu kullanımda. Başka bir port seç.',
    25: '10.77.90.0/29 sunucudaki bir ağla çakışıyor.',
    26: 'OpenVPN 2.5 veya üzeri ve OpenSSL gerekiyor. Paket kurulumunu kontrol et.',
    27: 'OpenVPN servisi doğrulanamadı. Bu kurulum için yapılan değişiklikler geri alındı.',
    28: 'OpenVPN servisinin geri alındığı doğrulanamadı. Yeniden denemeden önce sunucuyu kontrol et.',
    29: 'OpenVPN sunucusu istemci sertifikasını hazırlayamadı.',
}


def profile_material(reply, public_key):
    try:
        ca_pem, certificate_pem, tls_key = (base64.b64decode(value, validate=True) for value in reply)
        ca = x509.load_pem_x509_certificate(ca_pem)
        certificate = x509.load_pem_x509_certificate(certificate_pem)
        ca.verify_directly_issued_by(ca)
        certificate.verify_directly_issued_by(ca)
        usage = certificate.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        if (certificate.public_key() != public_key or ExtendedKeyUsageOID.CLIENT_AUTH not in usage
                or not ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca):
            raise ValueError('invalid certificate')
        lines = tls_key.splitlines()
        if (len(lines) < 3 or lines[0] != b'-----BEGIN OpenVPN tls-crypt-v2 client key-----'
                or lines[-1] != b'-----END OpenVPN tls-crypt-v2 client key-----'):
            raise ValueError('invalid tls key')
        base64.b64decode(b''.join(lines[1:-1]), validate=True)
        # Serialize parsed certificates so no trailing OpenVPN directives can enter the profile.
        return (ca.public_bytes(serialization.Encoding.PEM).decode('ascii'),
                certificate.public_bytes(serialization.Encoding.PEM).decode('ascii'),
                (b'\n'.join(lines) + b'\n').decode('ascii'))
    except (ValueError, TypeError, InvalidSignature, UnsupportedAlgorithm, x509.ExtensionNotFound) as error:
        raise ValueError('OpenVPN sertifikaları veya istemci anahtarı doğrulanamadı.') from error


def install(target, run, private_file):
    host, _, _, _, udp = target
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode('ascii')
    request = x509.CertificateSigningRequestBuilder().subject_name(
        x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'cxstudio-client')])
    ).sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.DER)
    folder = Path.home() / '.curocx' / 'studio-profiles'
    profile = folder / f'cx-{secrets.token_hex(8)}.ovpn'
    pending = profile.with_suffix('.pending')
    complete = profile.with_suffix('.ready')
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        pending.touch(mode=0o600, exist_ok=False)
        try:
            private_file(pending)
            with pending.open('w', encoding='ascii', newline='\n') as recovery:
                recovery.write(private)
                recovery.flush()
                os.fsync(recovery.fileno())
        except (OSError, ValueError, CalledProcessError):
            pending.unlink(missing_ok=True)
            raise
    except (OSError, ValueError, CalledProcessError) as error:
        raise ValueError('Gizli OpenVPN profili için yerel dosya hazırlanamadı.') from error

    try:
        # Reserve both destinations before the server may accept the new certificate.
        complete.touch(mode=0o600, exist_ok=False)
        try:
            private_file(complete)
        except (OSError, ValueError, CalledProcessError):
            complete.unlink(missing_ok=True)
            raise
    except (OSError, ValueError, CalledProcessError) as error:
        pending.unlink(missing_ok=True)
        raise ValueError('Gizli OpenVPN profili için yerel dosya hazırlanamadı.') from error

    try:
        try:
            reply = run(target, base64.b64encode(request).decode('ascii'))
        except PermissionError:
            # Identity or authentication failed before the SSH command was sent.
            pending.unlink(missing_ok=True)
            raise
        ca, certificate, tls_key = profile_material(reply, key.public_key())
        with complete.open('w', encoding='ascii', newline='\n') as output:
            output.write(
                f'client\ndev tun\nproto udp\nremote {host} {udp}\nnobind\n'
                'persist-key\npersist-tun\nexplicit-exit-notify 1\nroute-nopull\nremote-cert-tls server\n'
                'verify-x509-name cxstudio-server name\ntls-version-min 1.2\n'
                'data-ciphers AES-256-GCM:AES-128-GCM\nverb 3\n'
                f'<ca>\n{ca}</ca>\n<cert>\n{certificate}</cert>\n'
                f'<key>\n{private}</key>\n<tls-crypt-v2>\n{tls_key}</tls-crypt-v2>\n'
            )
            output.flush()
            os.fsync(output.fileno())
        os.replace(complete, profile)
    except OSError as error:
        if not pending.exists():
            raise ValueError(str(error)) from error
        raise ValueError(f'OpenVPN profili yazılamadı. Kurtarma dosyası burada: {pending}') from error
    except ValueError as error:
        raise ValueError(f'{error} İstemci anahtarı için kurtarma dosyası: {pending}') from error
    finally:
        complete.unlink(missing_ok=True)
    pending.unlink(missing_ok=True)
    return {
        'message': 'Sunucuda OpenVPN servisi ve istemci sertifikası doğrulandı. Tünel henüz denenmedi.',
        'profile': str(profile),
    }
