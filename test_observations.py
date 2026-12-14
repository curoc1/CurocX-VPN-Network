import unittest
from unittest.mock import patch
from http.client import IncompleteRead
import observations

class LocationTests(unittest.TestCase):
    def test_self_no_ip_returned(self):
        with patch.object(observations,'read',return_value=dict(ip='8.8.8.8',latitude=12.345,longitude=-6.789)):
            point=observations.exit_location()
            self.assertEqual(point['lat'],12.345)
            self.assertNotIn('ip',point)

    def test_fallback(self):
        with patch.object(observations,'read',side_effect=[IncompleteRead(b''),dict(ip='8.8.8.8')]), patch.object(observations,'destination',return_value=(0,0,'XX')):
            self.assertEqual(observations.exit_location()['source'],'ipify + DB-IP')

    def test_no_invented_origin(self):
        with patch.object(observations,'read',return_value=dict(ip='127.0.0.1',latitude=41,longitude=29)):
            with self.assertRaises(ValueError):
                observations.exit_location()
