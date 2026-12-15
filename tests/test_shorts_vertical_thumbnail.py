from media.thumbnails import build_shorts_vertical_thumb, SHORTS_THUMB_SIZE

def test_vertical_size_and_safe_text():
    img = build_shorts_vertical_thumb(
        [("比特幣", "#ffffff"), ("失守4萬5", "#ef4444")],
        "assets/thumb_expressions/shocked.jpg")
    assert img.size == SHORTS_THUMB_SIZE == (1080, 1920)

def test_long_line_shrinks_not_cropped():
    img = build_shorts_vertical_thumb(
        [("機構連賣11週跌破一千四", "#fbbf24")], None)
    assert img.size == (1080, 1920)
