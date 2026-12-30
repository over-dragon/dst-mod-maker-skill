"""Synthetic Spriter source through XML+PNG and the built-in compiler."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from anim_codec import decode_anim
from build_codec import decode_build
from import_scml import read_scml
from pack_anim import animations, compile_source

SCML = """<spriter_data scml_version="1.0">
 <folder id="7" name="beam">
  <file id="1" name="beam/beam-5.png" width="6" height="4" pivot_x=".5" pivot_y=".5"/>
 </folder>
 <entity id="0" name="example">
  <animation id="0" name="turn_down" length="1000" looping="false">
   <mainline><key id="0">
    <bone_ref id="1" timeline="11" key="0"/>
    <object_ref id="2" timeline="12" key="0" parent="1" z_index="2"/>
    <object_ref id="4" timeline="14" key="0" z_index="1"/>
   </key><key id="1" time="500">
    <bone_ref id="1" timeline="11" key="1"/>
    <object_ref id="2" timeline="12" key="0" parent="1" z_index="2"/>
    <object_ref id="4" timeline="14" key="0" z_index="1"/>
   </key></mainline>
   <timeline id="11" name="root" object_type="bone">
    <key id="0"><bone x="10" y="2"/></key>
    <key id="1" time="500"><bone x="14" y="4" angle="180"/></key>
   </timeline>
   <timeline id="12" name="front">
    <key id="0"><object x="6" folder="7" file="1"/></key>
   </timeline>
   <timeline id="14" name="rear">
    <key id="0"><object folder="7" file="1" pivot_x="0" pivot_y="1"/></key>
   </timeline>
  </animation>
 </entity>
</spriter_data>"""


class TestSpriter(unittest.TestCase):
    def setUp(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("requires Pillow")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name)
        self.source = base / "demo.v2.scml"
        (base/"beam").mkdir()
        Image.new("RGBA", (6, 4), (232, 80, 10, 255)).save(base/"beam"/"beam-5.png")

    def read(self, text=SCML, fps=4):
        self.source.write_text(text, encoding="utf-8")
        return read_scml(self.source, fps)

    def test_builtin_and_bones(self):
        source = self.read()
        self.assertEqual(set(source), {"build.xml", "animation.xml", "sprite_7_1.png"})
        packed, backend = compile_source(source, backend="builtin", fmt="rgba")
        self.assertEqual(backend, "builtin")
        with zipfile.ZipFile(io.BytesIO(packed)) as z:
            b = decode_build(z.read("build.bin"))
            a = decode_anim(z.read("anim.bin"))["animations"][0]
        self.assertEqual((b["build"], b["symbols"][0]["frames"][0]["number"]), ("demo.v2", 5))
        self.assertEqual((a["name"], a["bank"], a["facing"]), ("turn", "example", 8))
        self.assertEqual(len(a["frames"]), 4)
        first, mid, end, last = a["frames"]
        self.assertEqual(first["elements"][0]["tx"], 16)
        self.assertEqual((first["x"], first["y"], first["w"], first["h"]), (9.5, 0, 19, 8))
        front, back = mid["elements"]
        self.assertEqual((front["layer"], back["layer"]), ("front", "rear"))
        self.assertAlmostEqual(front["tx"], 12)
        self.assertAlmostEqual(front["ty"], -9)
        self.assertAlmostEqual(front["b"], -1)
        self.assertEqual((back["tx"], back["ty"]), (3, 2))
        self.assertEqual(end, last)

    def test_looping_instant_spin(self):
        src = self.read(SCML.replace('looping="false"', 'looping="true"')
                        .replace('<key id="0"><bone', '<key id="0" curve_type="instant"><bone'))
        frames = animations(src["animation.xml"])["animations"][0]["frames"]
        self.assertEqual(frames[0], frames[1])
        self.assertAlmostEqual(frames[3]["elements"][0]["b"], 1)
        src = self.read(SCML.replace('<key id="0"><bone', '<key id="0" spin="-1"><bone'))
        first = animations(src["animation.xml"])["animations"][0]["frames"][1]["elements"][0]
        self.assertAlmostEqual(first["b"], 1)

    def test_reject_unsupported_and_unsafe(self):
        for source, change in [
            ('name="beam/beam-5.png"', 'name="../beam-5.png"'),
            ('<bone_ref id="1"', '<bone_ref parent="1" id="1"'),
            ('<key id="0"><bone', '<key id="0" curve_type="bezier"><bone'),
            ('<object x="6"', '<object a="0.4" x="6"'),
            ('<mainline>', '<soundline/><mainline>'),
            ('width="6"', 'width="15"'),
            ('id="2" timeline="12"', 'id="2" timeline="11"'),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.read(SCML.replace(source, change))
        with self.assertRaises(ValueError):
            self.read(fps=0)


if __name__ == "__main__":
    unittest.main()
