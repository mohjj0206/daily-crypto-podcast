# Book Deep Dive visual assets

Every book has an isolated folder named by the automatically generated episode ID. The episode ID is managed in `episodes/catalog.json`; do not invent or reuse IDs manually.

```text
assets/book_deep_dive/
├── crypto_king/
│   └── assets.json
├── crypto_politics/
│   └── assets.json
└── <episode_id>/
    ├── assets.json
    ├── book_cover.jpg
    └── other episode-only media
```

Register each image or MP4 in that episode's own `assets.json`. Never register new episode assets in the repository-root legacy `BOOK_DEEP_DIVE_ASSETS.json`; it is retained only for compatibility. Use a unique `anchor_text` copied from the episode narration to bind the image to the correct chapter.

Supported formats: JPG, JPEG, PNG and WebP images (up to 10 MB each), plus MP4 video (up to 25 MB each). MP4 audio is muted in the final video. Use media you have permission to include in a public video and keep required source/credit information in that episode's research notes.
