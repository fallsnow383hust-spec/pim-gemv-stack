import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import reference_memory_probe as probe


class ReferenceMemoryProbeTests(unittest.TestCase):
    def test_sums_only_resident_pages_on_model_device_and_inode(self):
        lines = """1000-2000 r--s 00000000 08:10 42 /model.gguf
Rss: 4 kB
Pss: 2 kB
2000-4000 r--s 00001000 08:10 42 /another-link
Rss: 8 kB
4000-5000 r--p 00000000 08:11 42 /model.gguf
Rss: 4 kB
5000-6000 r--p 00000000 08:10 43 /model.gguf
Rss: 4 kB
6000-7000 rw-p 00000000 00:00 0
Rss: 4 kB
Swap: 8 kB""".splitlines()
        self.assertEqual(probe.model_residency(lines, (8, 16), 42),
                         {"model_mappings": 2, "model_rss_bytes": 12 * 1024, "other_rss_bytes": 12 * 1024})

    def test_empty_and_unknown_units(self):
        for lines in ([], ["Rss: 4 MB"]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                probe.model_residency(lines, (8, 16), 42)

    def test_process_and_exact_model_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            process = Path(tmp)
            (process / "stat").write_text("900 (name with ) paren) S 1 900 900 " + "0 " * 15 + "321")
            reference = os.fsencode(probe.REFERENCE)
            argv = [reference, b"--model", os.fsencode(probe.MODEL)]
            identity = {"start_ticks": 321, "pgid": 900, "sid": 900, "command": os.fsdecode(b" ".join(argv)) + " "}
            (process / "cmdline").write_bytes(b"\0".join(argv) + b"\0")
            with patch.object(os, "readlink", return_value=str(probe.REFERENCE)):
                probe.check_identity(process, identity, argv)
                for key in ("start_ticks", "pgid", "sid"):
                    with self.subTest(key=key), self.assertRaises(RuntimeError):
                        probe.check_identity(process, {**identity, key: 1}, argv)
                with self.assertRaises(RuntimeError):
                    probe.check_identity(process, identity, argv + [b"--extra"])
                for bad_args in ([reference, b"--model", b"/other"], [reference, b"--model"]):
                    (process / "cmdline").write_bytes(b"\0".join(bad_args) + b"\0")
                    with self.subTest(args=bad_args), self.assertRaises(RuntimeError):
                        probe.check_identity(process, {**identity, "command": os.fsdecode(b" ".join(bad_args)) + " "}, bad_args)


if __name__ == "__main__":
    unittest.main()
