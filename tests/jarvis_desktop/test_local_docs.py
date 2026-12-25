from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from myjarvis.jarvis_desktop.local_docs import LocalDocumentIndex


class LocalDocsTests(unittest.TestCase):
    def test_index_cite_cjk_english_reindex_delete_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "docs"
            root.mkdir()
            f_zh = root / "notes_zh.md"
            f_en = root / "guide_en.txt"
            f_secret = root / ".env"
            f_bin = root / "image.bin"

            f_zh.write_text("# 系統筆記\nMyJarvis 支援純本機私隱模式。\n", encoding="utf-8")
            f_en.write_text("Line 1\nOffline retrieval must cite exact line numbers.\n", encoding="utf-8")
            f_secret.write_text("API_KEY=sk-12345678901234567890", encoding="utf-8")
            f_bin.write_bytes(b"\x00\x01\x02\x03binary")

            idx = LocalDocumentIndex(db_path=Path(td) / "local_docs.db")
            try:
                res = idx.index_root(root, enforce_permissions=False)
                self.assertEqual(res["indexed_files"], 2)
                self.assertEqual(len(res["skipped_secrets"]), 1)
                self.assertEqual(len(res["skipped_binary"]), 1)

                hit_zh = idx.search("私隱模式", top_k=3)
                self.assertGreaterEqual(hit_zh["count"], 1)
                self.assertIn("notes_zh.md:L1-", hit_zh["hits"][0]["citation"])

                hit_en = idx.search("exact line numbers", top_k=3)
                self.assertGreaterEqual(hit_en["count"], 1)
                self.assertIn("guide_en.txt:L1-", hit_en["hits"][0]["citation"])

                # Delete file -> reindex removes stale chunks
                f_zh.unlink()
                res2 = idx.index_root(root, enforce_permissions=False)
                self.assertEqual(res2["removed_files"], 1)
                self.assertEqual(idx.search("私隱模式")["count"], 0)

                # Clear index
                idx.clear_index()
                self.assertEqual(idx.stats()["total_chunks"], 0)
            finally:
                idx.close()

    def test_permission_denial_and_remove_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "denied"
            root.mkdir()
            (root / "a.txt").write_text("hello", encoding="utf-8")
            idx = LocalDocumentIndex(db_path=Path(td) / "local_docs.db")
            try:
                with patch("myjarvis.jarvis_desktop.local_docs.check_access", return_value=(False, "denied")):
                    with self.assertRaises(PermissionError):
                        idx.index_root(root, enforce_permissions=True)

                idx.index_root(root, enforce_permissions=False)
                self.assertEqual(idx.stats()["files"], 1)
                rem = idx.remove_source(root)
                self.assertEqual(rem["removed_files"], 1)
                self.assertEqual(idx.stats()["files"], 0)
            finally:
                idx.close()


if __name__ == "__main__":
    unittest.main()
