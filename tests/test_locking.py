import threading

from helpers import KitCase
from geon_kit import GeonKitError, items, locking


class LockingTest(KitCase):
    def test_leftover_lock_file_does_not_block_new(self):
        (self.home / ".lock").write_text("", encoding="utf-8")
        self.assertEqual(items.new(self.home, title="t"), "W001")

    def test_second_holder_times_out_then_succeeds_after_release(self):
        lock = self.home / "x" / ".lock"
        with locking.locked(lock):
            with self.assertRaises(GeonKitError) as ctx:
                with locking.locked(lock, timeout=0.2):
                    pass
            self.assertIn("could not acquire lock", ctx.exception.message)
        with locking.locked(lock, timeout=0.2):
            pass
        self.assertTrue(lock.is_file())
