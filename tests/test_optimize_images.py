import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from scripts.optimize_images import build_manifest, compress_videos, file_hash


class OptimizeImagesTests(unittest.TestCase):
    def test_builds_webp_and_uses_only_explicit_product_gallery(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            images_dir = root / "images"
            data_dir = root / "data"
            images_dir.mkdir()
            data_dir.mkdir()
            nested_dir = images_dir / "sample"
            nested_dir.mkdir()

            for name in (
                "logo.png",
                "sample-1.jpg",
                "sample-main.jpg",
                "sample-ref-1.jpg",
                "sample-ref-10.jpg",
            ):
                Image.new("RGB", (4, 4), "red").save(images_dir / name)
            Image.new("RGB", (4, 4), "red").save(nested_dir / "sample-ref-2.jpg")

            config = {
                "site": {"logo": "logo.png"},
                "products": {
                    "sample": {
                        "main": "sample-main.jpg",
                        "gallery": [
                            {"type": "image", "src": "sample/sample-ref-2.jpg"},
                            {"type": "image", "src": "sample-ref-1.jpg"},
                        ],
                    }
                },
            }
            (data_dir / "image-config.json").write_text(
                json.dumps(config), encoding="utf-8"
            )

            manifest = build_manifest(root)

            self.assertEqual(
                manifest["products"]["sample"]["main"],
                "images/optimized/sample-main.webp",
            )
            self.assertEqual(
                [item["src"] for item in manifest["products"]["sample"]["gallery"]],
                [
                    "images/optimized/sample/sample-ref-2.webp",
                    "images/optimized/sample-ref-1.webp",
                ],
            )
            self.assertEqual(manifest["site"]["logo"], "images/optimized/logo.webp")
            with Image.open(
                images_dir / "optimized" / "sample" / "sample-ref-2.webp"
            ) as image:
                self.assertEqual(image.format, "WEBP")

    def test_compresses_only_changed_source_video_content(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            images_dir = Path(temporary_directory) / "images"
            source = images_dir / "clips" / "demo.mp4"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"original video")
            output = source.with_name("demo-web.mp4")

            def fake_ffmpeg(command, check):
                output.write_bytes(b"compressed video")

            with patch("scripts.optimize_images.subprocess.run", side_effect=fake_ffmpeg) as run:
                compress_videos(images_dir)
                self.assertEqual(run.call_count, 1)

                compress_videos(images_dir)
                self.assertEqual(run.call_count, 1)

                original_mtime = source.stat().st_mtime_ns
                source.write_bytes(b"replacement video with the same filename")
                os.utime(
                    source,
                    ns=(source.stat().st_atime_ns, original_mtime),
                )
                compress_videos(images_dir)
                self.assertEqual(run.call_count, 2)

            self.assertTrue(output.is_file())

    def test_uses_git_lfs_object_hash_to_skip_unchanged_video(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            images_dir = Path(temporary_directory) / "images"
            source = images_dir / "clips" / "demo.mp4"
            source.parent.mkdir(parents=True)
            object_hash = "a" * 64
            source.write_text(
                "version https://git-lfs.github.com/spec/v1\n"
                "oid sha256:{}\nsize 123\n".format(object_hash),
                encoding="ascii",
            )
            output = source.with_name("demo-web.mp4")
            output.write_bytes(b"existing compressed video")
            (images_dir / "video-manifest.json").write_text(
                json.dumps(
                    {
                        "clips/demo.mp4": {
                            "sha256": object_hash,
                            "encoderVersion": 1,
                            "output": "clips/demo-web.mp4",
                        }
                    }
                ),
                encoding="utf-8",
            )

            with patch("scripts.optimize_images.subprocess.run") as run:
                compress_videos(images_dir)

            run.assert_not_called()
            self.assertEqual(file_hash(source), object_hash)


if __name__ == "__main__":
    unittest.main()
