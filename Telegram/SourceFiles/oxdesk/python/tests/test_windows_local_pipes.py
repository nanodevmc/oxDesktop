import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_windows_launcher as launcher


@unittest.skipUnless(os.name == "nt", "Windows native pipe behavior")
class LocalPipeTests(unittest.TestCase):
    def test_private_pipe_directions(self):
        import msvcrt

        kernel32, _, advapi32 = launcher._apis()
        sid = launcher._current_user_sid_string(kernel32, advapi32)
        for parent_writes in (True, False):
            with self.subTest(parent_writes=parent_writes):
                parent, child = launcher._create_local_pipe(
                    kernel32, advapi32, sid, parent_writes)
                self.assertFalse(os.get_handle_inheritable(parent.value))
                self.assertTrue(os.get_handle_inheritable(child.value))
                parent_fd = msvcrt.open_osfhandle(
                    parent.value, os.O_BINARY | (os.O_WRONLY if parent_writes else os.O_RDONLY))
                child_fd = msvcrt.open_osfhandle(
                    child.value, os.O_BINARY | (os.O_RDONLY if parent_writes else os.O_WRONLY))
                try:
                    reader, writer = ((child_fd, parent_fd) if parent_writes
                                      else (parent_fd, child_fd))
                    os.write(writer, b"probe")
                    self.assertEqual(os.read(reader, 5), b"probe")
                finally:
                    os.close(parent_fd)
                    os.close(child_fd)


if __name__ == "__main__":
    unittest.main()
