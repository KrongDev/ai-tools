import threading

from helpers import KitCase
from geon_kit import items, mdfront


class ItemsTest(KitCase):
    def test_new_allocates_sequential_ids_and_writes_card(self):
        code, out, _ = self.cli("item", "new", "--title", "로그인 추가",
                                "--request", "소셜 로그인을 붙인다")
        self.assertEqual((code, out.strip()), (0, "id: W001"))
        self.assertEqual(self.cli("item", "new", "--title", "둘째")[1].strip(), "id: W002")
        meta, body = mdfront.read(self.home / "items" / "W001.md")
        self.assertEqual(list(meta), ["id", "title", "status", "source", "project",
                                      "branch", "created", "updated"])
        self.assertEqual((meta["status"], meta["source"], meta["created"]),
                         ("TODO", "manual", "2026-11-24T10:00:00"))
        self.assertIn("## 요청\n\n소셜 로그인을 붙인다", body)

    def test_parallel_new_gets_distinct_ids(self):
        ids = []
        threads = [threading.Thread(target=lambda: ids.append(items.new(self.home, title="t")))
                   for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(ids), [f"W{n:03d}" for n in range(1, 9)])

    def test_list_hides_closed_items_unless_all(self):
        self.assertEqual(self.cli("item", "list")[1].strip(), "(작업 없음)")
        self.cli("item", "new", "--title", "열림")
        self.cli("item", "new", "--title", "버림")
        self.assertEqual(self.cli("item", "status", "W002", "DROPPED")[0], 0)
        out = self.cli("item", "list")[1]
        self.assertIn("W001  TODO  열림  [-]", out)
        self.assertNotIn("W002", out)
        self.assertIn("W002", self.cli("item", "list", "--all")[1])

    def test_illegal_transition_and_unknown_item(self):
        self.cli("item", "new", "--title", "t")
        code, _, err = self.cli("item", "status", "W001", "DONE")
        self.assertEqual(code, 1)
        self.assertIn("geon-kit: illegal transition: TODO -> DONE", err)
        code, _, err = self.cli("item", "show", "W999")
        self.assertEqual(code, 1)
        self.assertIn("unknown item: W999", err)

    def test_request_options_and_show(self):
        self.write("req.txt", "파일 요청\n")
        self.cli("item", "new", "--title", "a", "--request-file", str(self.repo / "req.txt"))
        out = self.cli("item", "show", "W001")[1]
        self.assertEqual(out, (self.home / "items" / "W001.md").read_text(encoding="utf-8"))
        self.assertIn("파일 요청", out)
        code, _, _ = self.cli("item", "new", "--title", "b", "--request", "x",
                              "--request-file", str(self.repo / "req.txt"))
        self.assertEqual(code, 2)
        self.assertFalse((self.home / "items" / "W002.md").exists())
        self.cli("item", "new", "--title", "c")
        meta, body = mdfront.read(self.home / "items" / "W002.md")
        self.assertEqual(body, "## 요청\n\n\n")

    def test_set_fields_updates_updated_and_status_rejects_unknown(self):
        self.cli("item", "new", "--title", "t")
        import os
        os.environ["GEON_KIT_NOW"] = "2026-11-25T09:00:00"
        items.set_fields(self.home, "W001", project="/p/x")
        meta, _ = items.load(self.home, "W001")
        self.assertEqual((meta["project"], meta["updated"]), ("/p/x", "2026-11-25T09:00:00"))
        self.assertEqual(meta["created"], "2026-11-24T10:00:00")
        self.assertEqual(self.cli("item", "status", "W001", "NOPE")[0], 2)
        self.assertEqual(self.cli("item", "status", "W001", "IN_PROGRESS")[0], 0)
        self.assertEqual(self.cli("item", "status", "W001", "TODO")[0], 1)
