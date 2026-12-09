# Book Deep Dive visual assets

Put episode-specific images in a subfolder named after the episode ID, for example:

```text
assets/book_deep_dive/
└── crypto_king/
    ├── book_cover.jpg
    ├── author.jpg
    └── wall_street.png
```

Register each image in the repository-root `BOOK_DEEP_DIVE_ASSETS.json`. Use a unique `anchor_text` copied from the narration script to bind the image to the correct chapter. See [the production guide](../../docs/BOOK_DEEP_DIVE_PRODUCTION.md#自訂圖片素材與旁白時間軸) for all fields and timing rules.

Supported formats: JPG/JPEG, PNG and WebP images (up to 10 MB each), plus MP4 video (up to 25 MB each). MP4 audio is always muted in the final video. Use images you have permission to include in a public video. Keep original source/credit information in the episode research notes when attribution is required.
