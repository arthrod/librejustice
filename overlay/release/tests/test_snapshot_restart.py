from pathlib import Path
import tempfile
import unittest

from overlay.release.production import staging_directory


class SnapshotRestart(unittest.TestCase):
    def test_ownership_and_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            unrelated = parent / "other-state"
            unrelated.mkdir()
            with staging_directory(parent) as active:
                self.assertTrue(active.is_dir())
                with self.assertRaises(BlockingIOError), staging_directory(parent):
                    pass
                self.assertTrue(active.is_dir())
            abandoned = parent / "jl-reviewed-interrupted"
            abandoned.mkdir()
            (abandoned / "partial").touch()
            with staging_directory(parent) as replacement:
                self.assertTrue(replacement.is_dir())
                self.assertFalse(abandoned.exists())
                self.assertTrue(unrelated.exists())
