import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import build  # noqa: E402

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63fcffff3f0005fe02fea7d6c8a90000000049454e44ae426082")


def make_root():
    root = Path(tempfile.mkdtemp())
    def plat(slug, rows, files=()):
        d = root / slug
        d.mkdir()
        for f in files:
            (d / f).write_bytes(PNG)
        (d / "certs.json").write_text(json.dumps(rows))
    row = lambda c, d, img, pub=True, **k: dict(course=c, url=f"https://x.test/{c}", issued=d, image=img, public=pub, **k)
    plat("anthropic", [row("Claude 101", "2026-11-20", "a.png"), row("Old", "2026-01-02", "b.png"),
                       row("Secret", "2026-12-01", "c.png", pub=False)], ["a.png", "b.png", "c.png"])
    plat("openai", [row("Prompt <Eng>", "2026-05-05", "x.pdf")], ["x.png"])
    (root / "openai" / "x.pdf").write_bytes(b"%PDF")
    plat("google", [row("NoImg", "2026-02-02", "", issuer="Google Cloud Skills")])
    for skipped in ("_hidden", "work", "tasks"):
        plat(skipped, [row("skip", "2026-01-01", "")])
    (root / "empty").mkdir()
    (root / "empty" / "certs.json").write_text("")
    (root / "nofile").mkdir()
    return root


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.root, self.out = make_root(), Path(tempfile.mkdtemp())
        build.build(self.root, self.out)
        self.readme = (self.out / "README.md").read_text()

    def test_marker_count_equals_public_rows(self):
        self.assertEqual(self.readme.count(build.MARKER), 4)

    def test_private_and_skipped_excluded(self):
        for text in ("Secret", "skip"):
            self.assertNotIn(text, self.readme)
        self.assertFalse((self.out / "badges/anthropic/c.png").exists())

    def test_pdf_uses_sibling_png_and_escapes(self):
        self.assertTrue((self.out / "badges/openai/x.png").exists())
        self.assertIn("Prompt &lt;Eng&gt;", self.readme)

    def test_sections_and_order(self):
        self.assertLess(self.readme.index("## Anthropic Academy"), self.readme.index("## OpenAI Academy"))
        self.assertIn("## Google Cloud Skills", self.readme)
        self.assertLess(self.readme.index("Claude 101"), self.readme.index("Old"))

    def test_idempotent_and_check(self):
        build.build(self.root, self.out)
        self.assertEqual(self.readme, (self.out / "README.md").read_text())
        cmd = [sys.executable, str(HERE.parent / "build.py"), "--root", str(self.root), "--out", str(self.out), "--check"]
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        (self.out / "README.md").write_text("stale")
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)

    def test_empty_state(self):
        out = Path(tempfile.mkdtemp())
        build.build(Path(tempfile.mkdtemp()), out)
        text = (out / "README.md").read_text()
        self.assertIn("Certificates are on the way", text)
        self.assertEqual(text.count(build.MARKER), 0)


if __name__ == "__main__":
    unittest.main()
