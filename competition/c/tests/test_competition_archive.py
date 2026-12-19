import hashlib
import io
import lzma
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import competition_archive as mirror


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.root = Path(storage.name)

    def test_reservation_excludes_earlier_appearances(self):
        history = {"a": "one.cnf.xz"}
        tracks = {2025: {"a", "b"}, 2026: {"a", "b", "c"}}
        rows = list(mirror.entries(history, tracks, {"b": {}, "c": {}}))
        self.assertEqual([r["split"] for r in rows], ["historical", "development", "reserved"])
        self.assertEqual(rows[0]["main_tracks"], [2025, 2026])
        self.assertEqual(rows[0]["member"], "one.cnf.xz")
        self.assertEqual(rows[1]["path"], "archives/2025/b.cnf.xz")
        self.assertEqual(rows[2]["path"], "archives/2026/c.cnf.xz")

    def test_resume_validates_server_range(self):
        path = self.root/"00000000010.part"
        path.write_bytes(b"ab")
        with patch.object(mirror, "get") as fetch:
            for code, span in ((200, "12-14"), (206, "11-13"), (206, "12-14")):
                response = io.BytesIO(b"cde")
                response.status = code
                response.headers = {"Content-Range": f"bytes {span}/{mirror.SIZE}"}
                fetch.return_value = response
                if (code, span) == (206, "12-14"):
                    mirror.archive_part((10, 15), self.root)
                else:
                    with self.assertRaises(ValueError):
                        mirror.archive_part((10, 15), self.root)
                    self.assertEqual(path.read_bytes(), b"ab")
                self.assertEqual(fetch.call_args.kwargs["Range"], "bytes=12-14")
            fetch.reset_mock()
            mirror.archive_part((10, 15), self.root)
            fetch.assert_not_called()
        self.assertEqual(path.read_bytes(), b"abcde")

    def test_corrupt_archive_and_mismatched_catalog(self):
        path = self.root/"test.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("name.cnf.xz", b"test")
        data = path.read_bytes()
        with patch.multiple(mirror, SIZE=len(data), MD5=hashlib.md5(data).hexdigest()):
            self.assertEqual(mirror.check_zip(path, {"a": "name.cnf.xz"}),
                             hashlib.sha256(data).hexdigest())
            with self.assertRaises(ValueError):
                mirror.check_zip(path, {"b": "wrong.cnf.xz"})
            path.write_bytes(data.replace(b"test", b"oops"))
            with self.assertRaisesRegex(ValueError, "MD5"):
                mirror.check_zip(path, {"a": "name.cnf.xz"})

    def test_recent_file_must_decompress_to_end(self):
        path = self.root/"test.cnf.xz"
        data = lzma.compress(b"c test\np cnf 1 1\n1 0\n")
        path.write_bytes(data)
        result = mirror.check_xz(path)
        self.assertEqual(result["variables"], 1)
        self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())
        path.write_bytes(data[:-4])
        with self.assertRaises(EOFError):
            mirror.check_xz(path)
        path.write_bytes(lzma.compress(b"<html>error</html>"))
        with self.assertRaisesRegex(ValueError, "CNF header"):
            mirror.check_xz(path)

    def test_cleanup_and_second_copy_blocked_while_downloading(self):
        with self.assertRaises(ValueError):
            with mirror.workspace(self.root):
                self.fail("unmanaged directory")
        (self.root/"keep").mkdir()
        (self.root/"keep/.bsat-ai").touch()
        with mirror.workspace(self.root):
            with self.assertRaises(BlockingIOError):
                with mirror.workspace(self.root):
                    self.fail("second writer")
            with (self.root/"keep/job.lock").open("a") as lock:
                with self.assertRaises(BlockingIOError):
                    mirror.fcntl.flock(lock, mirror.fcntl.LOCK_EX | mirror.fcntl.LOCK_NB)
