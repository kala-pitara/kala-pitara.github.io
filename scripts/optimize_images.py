import argparse
import hashlib
import json
import re
from pathlib import Path
import subprocess

from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parents[1]
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png"}
VIDEO_ENCODER_VERSION = 1


def relative_path(path, root):
    return path.relative_to(root).as_posix()


def source_images(images_dir):
    return sorted(
        (
            path
            for path in images_dir.rglob("*")
            if path.is_file()
            and path.suffix.lower() in SUPPORTED_EXTENSIONS
            and "optimized" not in path.relative_to(images_dir).parts
        ),
        key=lambda path: path.as_posix().lower(),
    )


def convert_image(source, destination, force=False):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if (
        not force
        and destination.exists()
        and destination.stat().st_mtime_ns >= source.stat().st_mtime_ns
    ):
        return False

    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image)
        has_transparency = "A" in image.getbands() or "transparency" in image.info
        image = image.convert("RGBA" if has_transparency else "RGB")
        image.save(destination, "WEBP", quality=82, method=6)
    return True


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        header = source.read(128)
        if header.splitlines()[:1] == [b"version https://git-lfs.github.com/spec/v1"]:
            source.seek(0)
            for line in source:
                if line.startswith(b"oid sha256:"):
                    return line.split(b":", 1)[1].strip().decode("ascii")
            raise ValueError("Malformed Git LFS pointer: {}".format(path))
        source.seek(0)
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compress_videos(images_dir, force=False, ffmpeg="ffmpeg"):
    images_dir = Path(images_dir)
    manifest_path = images_dir / "video-manifest.json"
    previous_manifest = {}
    if manifest_path.exists():
        previous_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    video_sources = sorted(
        (
            path
            for path in images_dir.rglob("*")
            if path.is_file()
            and path.suffix.lower() == ".mp4"
            and not path.stem.lower().endswith("-web")
        ),
        key=lambda path: path.as_posix().lower(),
    )
    current_manifest = {}

    for source in video_sources:
        relative_source = relative_path(source, images_dir)
        destination = source.with_name(source.stem + "-web.mp4")
        relative_destination = relative_path(destination, images_dir)
        source_hash = file_hash(source)
        current_manifest[relative_source] = {
            "sha256": source_hash,
            "encoderVersion": VIDEO_ENCODER_VERSION,
            "output": relative_destination,
        }

        if (
            not force
            and previous_manifest.get(relative_source) == current_manifest[relative_source]
            and destination.is_file()
        ):
            continue

        destination.parent.mkdir(parents=True, exist_ok=True)
        command = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-vf",
            "scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "27",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(destination),
        ]
        subprocess.run(command, check=True)
        if not destination.is_file() or destination.stat().st_size == 0:
            raise RuntimeError("FFmpeg did not create a video output: {}".format(destination))

    manifest_path.write_text(
        json.dumps(current_manifest, indent=2) + "\n",
        encoding="utf-8",
    )


def image_source_path(value, source_map, description):
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("{} must be a path relative to images/: {}".format(description, value))
    normalized = path.as_posix()
    if normalized not in source_map:
        raise ValueError("Missing or unsupported image for {}: images/{}".format(description, value))
    return normalized


def build_manifest(root=ROOT, force=False, force_videos=False, ffmpeg="ffmpeg"):
    root = Path(root)
    images_dir = root / "images"
    compress_videos(images_dir, force=force_videos, ffmpeg=ffmpeg)
    config_path = root / "data" / "image-config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    sources = source_images(images_dir)
    source_map = {relative_path(path, images_dir): path for path in sources}
    optimized_map = {}

    for source_name, source in source_map.items():
        output_name = Path(source_name).with_suffix(".webp").as_posix()
        destination = images_dir / "optimized" / Path(output_name)
        output_url = "images/optimized/" + output_name
        if output_url in optimized_map.values():
            raise ValueError("Multiple source images map to the same WebP: {}".format(output_name))
        convert_image(source, destination, force=force)
        optimized_map[source_name] = output_url

    logo_source = image_source_path(config["site"]["logo"], source_map, "site logo")
    manifest = {
        "site": {"logo": optimized_map[logo_source]},
        "products": {},
    }

    for product_id, product_config in config["products"].items():
        main_source = product_config["main"]
        main_source = image_source_path(main_source, source_map, product_id + " main image")
        gallery = []

        if product_config.get("autoGallery", False):
            reference_pattern = re.compile(
                re.escape(product_id) + r"-ref-(\d+)$",
                re.IGNORECASE,
            )
            references = []
            for source_name in source_map:
                source = Path(source_name)
                match = reference_pattern.fullmatch(source.stem)
                if match:
                    references.append((int(match.group(1)), source_name))
            references.sort(key=lambda item: (item[0], item[1].lower()))
            gallery.extend(
                {"type": "image", "src": optimized_map[source_name]}
                for _, source_name in references
            )

        for item in product_config.get("gallery", []):
            media_type = item.get("type")
            media_source = item.get("src")
            if media_type == "image":
                media_source = image_source_path(
                    media_source, source_map, product_id + " gallery image"
                )
                media_source = optimized_map[media_source]
            elif media_type == "video":
                media_path = Path(media_source)
                if media_path.is_absolute() or ".." in media_path.parts:
                    raise ValueError(
                        "{} video must be a path relative to images/: {}".format(
                            product_id, media_source
                        )
                    )
                if not (images_dir / media_path).is_file():
                    raise ValueError(
                        "Missing video for {}: images/{}".format(product_id, media_source)
                    )
                media_source = "images/" + media_path.as_posix()
            else:
                raise ValueError(
                    "Unsupported media type for {}: {}".format(product_id, media_type)
                )

            media = {"type": media_type, "src": media_source}
            if item.get("muted"):
                media["muted"] = True
            gallery.append(media)

        manifest["products"][product_id] = {
            "main": optimized_map[main_source],
            "gallery": gallery,
        }

    manifest_path = images_dir / "image-manifest.js"
    manifest_json = json.dumps(manifest, ensure_ascii=False, indent=2)
    manifest_json = manifest_json.replace("<", "\\u003c")
    manifest_path.write_text(
        "window.IMAGE_CONFIG = " + manifest_json + ";\n",
        encoding="utf-8",
    )
    return manifest


def main():
    parser = argparse.ArgumentParser(
        description="Generate WebP images and the website image manifest."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Regenerate every WebP even when the source has not changed.",
    )
    parser.add_argument(
        "--force-videos",
        action="store_true",
        help="Re-encode every source MP4 even when its content has not changed.",
    )
    args = parser.parse_args()
    manifest = build_manifest(force=args.force, force_videos=args.force_videos)
    count = sum(len(product["gallery"]) for product in manifest["products"].values())
    print(
        "Generated image manifest for {} products ({} gallery items).".format(
            len(manifest["products"]), count
        )
    )


if __name__ == "__main__":
    main()
