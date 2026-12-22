from video_engine_v2.channel_branding import choose_hook_beats, BRAND_INTRO_SECONDS


def test_hook_uses_whole_beats_and_reaches_minimum():
    assert choose_hook_beats([4.0, 4.0, 4.0]) == 2
    assert choose_hook_beats([6.5, 5.0]) == 1
    assert choose_hook_beats([14.0, 5.0]) == 1
    assert choose_hook_beats([2.0, 2.0]) == 2


def test_brand_intro_is_ten_seconds():
    assert BRAND_INTRO_SECONDS == 10.0
