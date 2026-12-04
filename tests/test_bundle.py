import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from demo.bundle import PACKAGE, PRIVACY_REPLAYS, SHARING_ASSETS, build_bundle
from src.stream import Post


class BundleTests(unittest.TestCase):
    def test_build_from_current_repository_layout(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text("Showcase\n", encoding="utf-8")
            (root / ".gitignore").write_text("output/\n", encoding="utf-8")
            slides = root / "poster" / "slides.html"
            chart = slides.parent / "charts" / "sharing-map.png"
            chart.parent.mkdir(parents=True)
            slides.write_text('<img src="charts/sharing-map.png">', encoding="utf-8")
            chart.write_bytes(b"chart fixture")

            interim = root / "data" / "interim"
            interim.mkdir(parents=True)
            post = Post("example", "account", datetime(2024, 8, 1, tzinfo=timezone.utc), "support", "Example post", ())
            line = post.to_json() + "\n"
            for name in SHARING_ASSETS:
                (interim / name).write_text(line if name.endswith(".jsonl") else "{}", encoding="utf-8")
            privacy = interim / PRIVACY_REPLAYS[0]
            privacy.write_text(line, encoding="utf-8")
            privacy.with_suffix(".privacy.json").write_text('{"posts": 1, "findings": {}}', encoding="utf-8")

            output = root / "showcase.zip"
            build_bundle(output, root=root)

            with ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                for path in (slides, chart):
                    self.assertEqual(archive.read(f"{PACKAGE}/{path.relative_to(root).as_posix()}"), path.read_bytes())
                portable = json.loads(archive.read(f"{PACKAGE}/{privacy.relative_to(root).as_posix()}"))
                self.assertEqual(portable["post_id"], post.post_id)
                self.assertNotIn(post.text, portable["text"])
