"""KTEX regressions, with synthetic pixels only and all writes in private temp dirs."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from locate_tools import find_tools
import pack_texture
from pack_texture import compile_tex, encode_tex, make_atlas
from texture_codec import inspect_tex, parse_atlas, pixel_box
from unpack_texture import decode_tex

try:
    from PIL import Image
except ImportError:
    Image = None


def fixture():
    im = Image.new("RGBA", (8, 8))
    for i, color in enumerate([(255, 0, 0, 255), (0, 0, 255, 255),
                               (0, 255, 0, 255), (48, 120, 254, 127)]):
        x, y = i % 2 * 4, i // 2 * 4
        im.paste(color, (x, y, x + 4, y + 4))
    return im


def cli(tool, *args, code=0, isolated=False):
    script = Path(__file__).with_name(tool + "_texture.py")
    flags = ["-S"] if isolated else []
    run = subprocess.run([sys.executable, "-B", *flags, str(script), *map(str, args)],
                         capture_output=True, encoding="utf-8", timeout=30)
    if run.returncode != code or "Traceback" in run.stderr:
        raise AssertionError((run.returncode, run.stdout, run.stderr))
    return run.stdout


class Metadata(unittest.TestCase):
    def test_xml_paths_duplicates_and_uv(self):
        element = '<Element name="icon.tex" u1="0" v1="0.25" u2="0.5" v2="1"/>'
        xml = f'<Atlas><Texture filename="page.tex"/><Elements>{element}</Elements></Atlas>'
        name, entries = parse_atlas(xml.encode())
        self.assertEqual(name, "page.tex")
        self.assertEqual(pixel_box(entries["icon.tex"], 32, 16), (0, 0, 16, 12))
        for bad in (xml.replace("page.tex", "../page.tex"), xml.replace("icon.tex", "NUL.tex"),
                    xml.replace("icon.tex", "a\\b.tex"), xml.replace("0.5", "nan"),
                    xml.replace("0.25", "-1"), xml.replace("0.25", "1"),
                    xml.replace(element, element + element.upper().replace("ELEMENT", "Element")),
                    xml.replace(element, element + element.replace("icon", "ICON")),
                    "<!DOCTYPE Atlas>" + xml):
            with self.assertRaises(ValueError):
                parse_atlas(bad.encode())

    def test_truncated_corrupt_and_trailing(self):
        tex = struct.pack("<4sIHHHI4s", b"KTEX", 0xFFFC2240, 1, 1, 4, 4, b"abcd")
        self.assertEqual(inspect_tex(tex), dict(format="rgba", width=1, height=1, mips=1))
        for bad in (b"", tex[:9], tex[:-1], tex + b"?", tex[:12] + b"\x08" + tex[13:],
                    tex[:4] + b"\x30" + tex[5:], tex[:5] + b"\x42" + tex[6:]):
            with self.assertRaises(ValueError):
                inspect_tex(bad)


@unittest.skipUnless(Image, "Pillow not installed")
class Textures(unittest.TestCase):
    def check_colors(self, data):
        out = decode_tex(data)
        self.assertEqual(out.getpixel((1, 1)), (255, 0, 0, 255))
        self.assertEqual(out.getpixel((5, 1)), (0, 0, 255, 255))
        self.assertEqual(out.getpixel((1, 5)), (0, 255, 0, 255))
        for actual, expected in zip(out.getpixel((5, 5)), (48, 120, 254, 127)):
            self.assertLessEqual(abs(actual - expected), 10)

    def test_rgba_mips_and_transparency(self):
        im = fixture()
        data = encode_tex(im)
        self.check_colors(data)
        self.assertEqual(decode_tex(data, premultiplied=False).getpixel((5, 5)), (24, 60, 127, 127))
        self.assertEqual([decode_tex(data, mip=i).width for i in range(4)], [8, 4, 2, 1])
        with self.assertRaises(ValueError):
            decode_tex(data, mip=4)
        im = Image.new("RGBA", (4, 4), (255, 0, 0, 0))
        im.paste((0, 255, 0, 255), (0, 0, 2, 4))
        mip = decode_tex(encode_tex(im), mip=2)
        self.assertEqual(mip.getpixel((0, 0)), (0, 255, 0, 128))

    def test_bc1_bc2_and_rgb(self):
        color_block = struct.pack("<HHI", 0xF800, 0, 0)
        for code, pitch, payload in [(0, 8, color_block), (1, 16, b"\xff" * 8 + color_block),
                                     (5, 12, b"\xff\x00\x00" * 16)]:
            header = struct.pack("<4sIHHHI", b"KTEX", 0xFFFC2200 | (code << 4),
                                 4, 4, pitch, len(payload))
            self.assertEqual(decode_tex(header + payload).getpixel((0, 0)), (255, 0, 0, 255))

    def test_builtin_bc3(self):
        try:
            data = encode_tex(fixture(), "bc3")
        except pack_texture._MissingBC3 as exc:
            self.skipTest(str(exc))
        self.check_colors(data)
        self.assertEqual(len(data), 8 + 4 * 10 + 64 + 3 * 16)
        self.assertEqual(decode_tex(data, mip=3).size, (1, 1))

    def test_atlas_padding_and_rectangles(self):
        pics = {"wide.tex": fixture().resize((17, 6)), "line.tex": fixture().resize((1, 4)),
                "square.tex": fixture()}
        canvas, xml = make_atlas(pics, "items.tex")
        name, entries = parse_atlas(xml)
        self.assertEqual(name, "items.tex")
        self.assertEqual(set(entries), set(pics))
        for name, uv in entries.items():
            box = pixel_box(uv, *canvas.size)
            self.assertEqual(canvas.crop(box).tobytes(), pics[name].tobytes())
            self.assertEqual(canvas.getpixel((box[0] - 2, box[1] - 2)), pics[name].getpixel((0, 0)))
        self.assertEqual(make_atlas(dict(reversed(list(pics.items()))), "items.tex")[1], xml)

    def test_cli_unpack_and_no_clobber(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "路径 with spaces"
            root.mkdir()
            src, other = root / "one.png", root / "two.png"
            fixture().save(src)
            fixture().resize((7, 11)).save(other)
            xml, dest = root / "items.xml", root / "parts"
            cli("pack", src, other, "-o", xml, "--format", "rgba", "--no-mips")
            self.assertEqual(json.loads(cli("unpack", xml, "--summary", isolated=True))["mips"], 1)
            cli("unpack", xml, "-o", dest)
            with Image.open(dest / other.name) as out:
                self.assertEqual(out.size, (7, 11))
            cli("unpack", xml.with_suffix(".tex"), "-o", root / "page.png")
            cli("unpack", xml, "-o", dest, code=1)
            cli("pack", src, src, "-o", root / "dup.xml", "--format", "rgba", code=1)
            locked = root / "locked.xml"
            locked.write_bytes(b"keep")
            cli("pack", src, "-o", locked, "--format", "rgba", code=1)
            self.assertEqual(locked.read_bytes(), b"keep")
            self.assertFalse(locked.with_suffix(".tex").exists())

    @unittest.skipUnless(os.getenv("DST_TEST_OFFICIAL") == "1", "set DST_TEST_OFFICIAL=1")
    def test_official_and_auto_fallback(self):
        if not find_tools()["texture"]:
            self.skipTest("Klei TextureConverter not found")
        image = fixture()
        for fmt in ("rgba", "bc3"):
            data, used = compile_tex(image, fmt=fmt, backend="official")
            self.assertEqual(used, "official")
            self.check_colors(data)
            self.assertEqual(inspect_tex(data)["format"], fmt)
        with patch.object(pack_texture, "encode_tex", side_effect=pack_texture._MissingBC3):
            fallback, used = compile_tex(image)
            self.assertEqual(used, "official")
            self.check_colors(fallback)


if __name__ == "__main__":
    unittest.main()
