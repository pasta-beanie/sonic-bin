"""The listening lab's command line (sonic_bin/tools/voice_lab.py): --seconds reaches the experiment it names."""
import unittest
from unittest import mock

from sonic_bin.tools import voice_lab as V


class TestVoiceLabSeconds(unittest.TestCase):
    def test_seconds_reaches_the_sketches_experiment(self):
        with mock.patch.object(V, "sketches") as sk, mock.patch("sys.argv", ["voice_lab", "sketches", "--seconds", "20"]):
            V.main()
        sk.assert_called_once_with(seconds_solo=20.0, seconds_mix=20.0)


if __name__ == "__main__":
    unittest.main()
