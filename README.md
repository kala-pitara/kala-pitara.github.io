# git12aayush.github.io

## Updating website images

Image choices are in [`data/image-config.json`](./data/image-config.json). Each product's `main` field selects its main photo. Additional curated photos and videos can be listed in that product's `gallery`.

To add a gallery photo that is included automatically, set `autoGallery` to `true` and add a JPG, JPEG, or PNG under `images/` with a filename matching `<product-id>-ref-<number>`, such as `art-journal-ref-3.jpg`. The product ID is the product's key in the configuration. The generator discovers these files recursively, orders them numerically, and creates the WebP version. These automatically discovered photos do not need to be repeated in `gallery`.

The GitHub Actions workflow generates WebP files in `images/optimized/`, compresses source MP4 videos to sibling `-web.mp4` files, and refreshes `images/image-manifest.js` when media or the configuration changes. Video encoding uses FFmpeg (H.264, capped at 1280×720, CRF 27, AAC audio) and is skipped when the source content is unchanged. FFmpeg and Git LFS files are fetched only when video sources change (or during the initial/manual run). To generate locally, install the dependencies, install FFmpeg, and run:

```powershell
python -m pip install -r requirements.txt
python scripts/optimize_images.py
```

Push source media and configuration changes; GitHub Actions generates and commits optimized files and manifests. When working locally, run the generator and include its outputs in your commit. Use `python scripts/optimize_images.py --force` to rebuild every WebP, or add `--force-videos` to re-encode every video too.
