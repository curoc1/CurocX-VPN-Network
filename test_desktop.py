import json
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
import subprocess
import desktop


@unittest.skipUnless(desktop.os.name == 'nt', 'Windows desktop only')
class Status(unittest.TestCase):
    def read(self, service='running', up=True, output=b'', error=None):
        with patch.object(desktop,'service',return_value=service), \
             patch.object(desktop.psutil,'net_if_stats',return_value={desktop.TUNNEL:SimpleNamespace(isup=up)}), \
             patch.object(desktop.time,'time',return_value=1000), \
             patch.object(desktop.subprocess,'run',return_value=Mock(stdout=output),side_effect=error) as run:
            data=desktop.client()
            self.assertNotIn('privatePeer', json.dumps(data))
            return data,run.called

    def test_down(self):
        for service,up in [('missing',True),('running',False),('unknown',True)]:
            data,called=self.read(service,up)
            self.assertFalse(called)
            self.assertIsNone(data['handshake'])

    def test_handshake(self):
        data,called=self.read(output=b'privatePeer 800\nprivatePeer2 992\n')
        self.assertTrue(called)
        self.assertEqual(data['handshake'],8)

    def test_unavailable(self):
        for output in (b'',b'privatePeer 0',b'privatePeer 1050',b'privatePeer invalid'):
            self.assertIsNone(self.read(output=output)[0]['handshake'])
        for error in (PermissionError(),subprocess.TimeoutExpired('wg',2)):
            self.assertIsNone(self.read(error=error)[0]['handshake'])
