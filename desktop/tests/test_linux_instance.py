import os
from pathlib import Path
import tempfile
import threading
import unittest

@unittest.skipIf(os.name=='nt','Linux-only single-instance IPC')
class LinuxInstance(unittest.TestCase):
    def test_second_launch_only_restores_existing_instance(self):
        from tray_linux import SingleInstance
        with tempfile.TemporaryDirectory() as folder:
            first=SingleInstance(Path(folder));event=threading.Event();first.restore=event.set
            try:
                self.assertTrue(first.acquired)
                second=SingleInstance(Path(folder))
                try:self.assertFalse(second.acquired);self.assertTrue(event.wait(2))
                finally:second.close()
            finally:first.close()
            self.assertFalse((Path(folder)/'.server-control.sock').exists())
            again=SingleInstance(Path(folder));self.assertTrue(again.acquired);again.close()

if __name__=='__main__':unittest.main()
