import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageDraw
from scripts.red_box_alignment_gate import validate_red_box_alignment, write_zoom_evidence
import tempfile

def img():
    im = Image.new("RGB", (400, 200), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([100, 80, 300, 110], fill=(0, 0, 0))  # 文字墨跡塊
    return im

class T(unittest.TestCase):
    def test_aligned_passes(self):
        self.assertEqual(validate_red_box_alignment(img(), [(0.22,0.35,0.78,0.60,"文字")]), [])
    def test_offset_empty_blocked(self):
        e = validate_red_box_alignment(img(), [(0.02,0.02,0.20,0.20,"文字")])
        self.assertTrue(any("框歪" in x for x in e), e)
    def test_pressing_text_blocked(self):
        e = validate_red_box_alignment(img(), [(0.25,0.40,0.75,0.55,"文字")])
        self.assertTrue(any("壓字" in x for x in e), e)
    def test_zoom_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            p = write_zoom_evidence(img(), [(0.22,0.35,0.78,0.60,"文字")], Path(td)/"z.png")
            self.assertTrue(p.exists() and p.stat().st_size > 0)
if __name__ == "__main__":
    unittest.main()
