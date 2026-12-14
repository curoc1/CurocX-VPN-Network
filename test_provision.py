import base64
import os
import secrets
import socket
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import paramiko

import provision


class FixtureSession(paramiko.ServerInterface):
    def __init__(self, fixture):
        self.fixture = fixture
        self.command = None

    def check_auth_publickey(self, username, key):
        if username == 'ubuntu' and key == self.fixture.client_key:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_auth_password(self, username, password):
        self.fixture.password_attempts += 1
        if username == 'ubuntu' and secrets.compare_digest(password.encode(), self.fixture.password.encode()):
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def get_allowed_auths(self, username):
        return 'publickey,password'

    def check_channel_request(self, kind, channel_id):
        return paramiko.OPEN_SUCCEEDED if kind == 'session' else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_exec_request(self, channel, command):
        self.command = command.decode('ascii')
        return True


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.ssh = self.root / '.ssh'
        self.ssh.mkdir()
        self.hosts = self.ssh / 'known_hosts'
        self.host_key = paramiko.RSAKey.generate(2048)
        self.client_key = paramiko.RSAKey.generate(2048)
        self.password = secrets.token_urlsafe(24) + '-ş'
        self.password_attempts = 0
        self.seen = []
        self.server_error = None
        self.listener = self.enterContext(socket.socket())
        self.listener.settimeout(8)
        self.listener.bind(('127.0.0.1', 0))
        self.listener.listen()
        self.port = self.listener.getsockname()[1]
        self.enterContext(patch.object(Path, 'home', return_value=self.root))
        self.enterContext(patch.dict(os.environ, {'ProgramData': temp}))
        self.enterContext(patch.object(provision, 'plans', {}))
        self.check = dict(action='check', host='127.0.0.1', user='ubuntu', port=self.port, key='', udp=51820)

    def trusted_line(self, key=None, *, hashed=False, marker=''):
        identity = f'[127.0.0.1]:{self.port}'
        if hashed:
            identity = paramiko.HostKeys.hash_host(identity)
        key = key or self.host_key
        return f'{marker}{identity} {key.get_name()} {key.get_base64()}\n'

    def start_fixture(self, *expected):
        def serve():
            try:
                for action in expected:
                    stream, _ = self.listener.accept()
                    with stream, paramiko.Transport(stream) as transport:
                        transport.add_server_key(self.host_key)
                        session = FixtureSession(self)
                        try:
                            transport.start_server(server=session)
                        except (ConnectionResetError, EOFError, paramiko.SSHException):
                            if action is None:
                                continue
                            raise
                        channel = transport.accept(5)
                        if action is None:
                            self.assertIsNone(channel)
                            continue
                        self.assertIsNotNone(channel)
                        with channel:
                            channel.settimeout(5)
                            payload = b''.join(iter(lambda: channel.recv(8192), b''))
                            script = provision.openvpn_setup.SCRIPT if action == 'openvpn-check' else provision.SCRIPT
                            self.assertEqual(payload, script.encode())
                            expected_command = ('check 1194' if action == 'openvpn-check'
                                                else 'check 51820' if action == 'check' else 'install 51820 ')
                            self.assertTrue(session.command.startswith('sudo -n bash -s -- ' + expected_command))
                            self.seen.append(action)
                            reply = (b'CX_ACTIVE ' + base64.b64encode(os.urandom(32)) + b'\n'
                                     if action == 'install' else b'CX_READY ubuntu\n')
                            channel.sendall(reply)
                            channel.send_exit_status(0)
                            channel.shutdown_write()
                        transport.join(1)
            except BaseException as exc:
                self.server_error = exc

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()

        def check_fixture():
            thread.join(12)
            self.assertFalse(thread.is_alive(), 'SSH fixture did not finish')
            if self.server_error:
                raise self.server_error

        self.addCleanup(check_fixture)

    def test_key_check_and_install(self):
        self.hosts.write_text(self.trusted_line(), encoding='ascii')
        path = self.ssh / 'testkey'
        path.touch()
        provision.private_file(path)
        self.client_key.write_private_key_file(str(path))
        self.start_fixture('check', 'install')
        run = subprocess.run

        def isolated_ssh(args, **kwargs):
            if args[0] == 'ssh':
                self.assertIn('StrictHostKeyChecking=yes', args)
                args = [args[0], '-o', 'UserKnownHostsFile=' + self.hosts.as_posix(), *args[1:]]
            return run(args, **kwargs)

        with patch.object(subprocess, 'run', isolated_ssh):
            ticket = provision.handle({**self.check, 'key': path.name})['ticket']
            request = dict(action='install', confirm=True, ticket=ticket)
            reply = provision.handle(request)
            with self.assertRaisesRegex(ValueError, 'yeniden kontrol'):
                provision.handle(request)
        self.assertIn('AllowedIPs = 10.77.89.1/32', Path(reply['profile']).read_text())
        self.assertNotIn('PrivateKey', str(reply))
        self.assertEqual(self.seen, ['check', 'install'])
        self.assertEqual(self.password_attempts, 0)

    def test_password_check_and_install_with_hashed_host(self):
        self.hosts.write_text(self.trusted_line(hashed=True), encoding='ascii')
        self.start_fixture('check', 'install')
        run = subprocess.run

        def no_password_args(args, **kwargs):
            self.assertFalse(any(self.password in str(arg) for arg in args))
            self.assertFalse(any(self.password in str(value) for value in kwargs.values()))
            return run(args, **kwargs)

        with patch.object(subprocess, 'run', no_password_args):
            check = {**self.check, 'method': 'password', 'password': self.password}
            ticket = provision.handle(check)['ticket']
            self.assertNotIn('password', check)
            self.assertFalse(self.password in repr(provision.plans))
            install = dict(action='install', confirm=True, ticket=ticket)
            with self.assertRaisesRegex(ValueError, 'SSH parolasını gir'):
                provision.handle(install)
            reply = provision.handle({**install, 'password': self.password})
            with self.assertRaisesRegex(ValueError, 'yeniden kontrol'):
                provision.handle(install)
        profile = Path(reply['profile']).read_bytes()
        self.assertIn(b'AllowedIPs = 10.77.89.1/32', profile)
        self.assertNotIn('PrivateKey', str(reply))
        self.assertFalse(self.password.encode() in profile)
        self.assertEqual(self.seen, ['check', 'install'])
        self.assertEqual(self.password_attempts, 2)

    def test_password_openvpn_check_sends_openvpn_script(self):
        self.hosts.write_text(self.trusted_line(), encoding='ascii')
        self.start_fixture('openvpn-check')
        ticket = provision.handle({
            **self.check, 'udp': 1194, 'engine': 'openvpn', 'method': 'password', 'password': self.password,
        })['ticket']
        self.assertEqual(provision.plans[ticket][2:], ('openvpn', 'password'))
        self.assertEqual(self.password_attempts, 1)

    def test_unknown_host_never_opens_ssh_or_sends_password(self):
        self.hosts.write_text('', encoding='ascii')
        request = {**self.check, 'method': 'password', 'password': self.password}
        with patch.object(provision.socket, 'create_connection', side_effect=AssertionError('unexpected SSH')):
            with self.assertRaisesRegex(ValueError, 'Sunucu kimliği'):
                provision.handle(request)
        self.assertEqual(self.password_attempts, 0)
        self.assertEqual(provision.plans, {})

    def test_changed_host_never_authenticates(self):
        self.hosts.write_text(self.trusted_line(self.client_key), encoding='ascii')
        self.start_fixture(None)
        with self.assertRaisesRegex(ValueError, 'Sunucu kimliği'):
            provision.handle({**self.check, 'method': 'password', 'password': self.password})
        self.assertEqual(self.password_attempts, 0)

    def test_revoked_host_never_authenticates(self):
        self.hosts.write_text(self.trusted_line() + self.trusted_line(marker='@revoked '), encoding='ascii')
        self.start_fixture(None)
        with self.assertRaisesRegex(ValueError, 'Sunucu kimliği'):
            provision.handle({**self.check, 'method': 'password', 'password': self.password})
        self.assertEqual(self.password_attempts, 0)

    def test_wrong_password_leaves_no_plan(self):
        self.hosts.write_text(self.trusted_line(), encoding='ascii')
        self.start_fixture(None)
        with self.assertRaisesRegex(ValueError, 'SSH erişimi reddedildi'):
            provision.handle({**self.check, 'method': 'password', 'password': secrets.token_urlsafe(24)})
        self.assertEqual(self.password_attempts, 1)
        self.assertEqual(provision.plans, {})

    def test_wrong_install_password_leaves_no_partial_profile(self):
        self.hosts.write_text(self.trusted_line(), encoding='ascii')
        self.start_fixture('check', None)
        ticket = provision.handle({**self.check, 'method': 'password', 'password': self.password})['ticket']
        with self.assertRaisesRegex(ValueError, 'SSH erişimi reddedildi'):
            provision.handle(dict(action='install', confirm=True, ticket=ticket, password=secrets.token_urlsafe(24)))
        self.assertEqual(self.seen, ['check'])
        self.assertEqual(self.password_attempts, 2)
        self.assertEqual(list((self.root / '.curocx' / 'studio-profiles').iterdir()), [])

    def test_unsafe_inputs_are_rejected_before_connection(self):
        bad_inputs = [
            dict(user='ubuntu;echo'), dict(host='-p'), dict(host='fe80::1%test\nbad'), dict(key='../id'),
            dict(udp=0), dict(port=True), dict(engine='unavailable'), dict(method='password'),
            dict(method='agent', password=self.password),
        ]
        with patch.object(provision, 'run', side_effect=AssertionError('unexpected SSH')):
            for bad in bad_inputs:
                with self.subTest(field=next(iter(bad))), self.assertRaises(ValueError):
                    provision.handle({**self.check, **bad})


if __name__ == '__main__':
    unittest.main()
