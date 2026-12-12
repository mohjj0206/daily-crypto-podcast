"""小規模驗證程式本身也要能被測試套件跑到：MUST 項全過才准全量渲染。"""

import unittest

from scripts import small_scale_verify


class SmallScaleVerifyTests(unittest.TestCase):
    def test_small_scale_verify_passes(self):
        # 1.4 秒級：1 幕、幾句口播、少量素材、2 秒測試影音。
        # 任一 MUST 項失敗即回傳 1，擋下全量渲染。
        self.assertEqual(small_scale_verify.main(), 0)


if __name__ == "__main__":
    unittest.main()
