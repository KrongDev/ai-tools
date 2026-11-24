from helpers import KitCase
from geon_kit import mdfront


class MdfrontTest(KitCase):
    def test_roundtrip_keeps_order_and_unicode(self):
        p = self.tmp / "card.md"
        meta = {"id": "W001", "title": "로그인: 소셜 추가",
                "check.test": "./gradlew test --tests '*Login*'"}
        mdfront.write(p, meta, "## 요청\n\n본문\n")
        got, body = mdfront.read(p)
        self.assertEqual(list(got), ["id", "title", "check.test"])
        self.assertEqual(got, meta)
        self.assertEqual(body, "## 요청\n\n본문\n")
        self.assertTrue(p.read_text(encoding="utf-8").startswith("---\nid: W001\n"))

    def test_file_without_frontmatter(self):
        p = self.tmp / "plain.md"
        p.write_text("# 제목\n", encoding="utf-8")
        self.assertEqual(mdfront.read(p), ({}, "# 제목\n"))

    def test_empty_value(self):
        p = self.tmp / "e.md"
        mdfront.write(p, {"project": ""}, "")
        self.assertEqual(mdfront.read(p)[0], {"project": ""})
