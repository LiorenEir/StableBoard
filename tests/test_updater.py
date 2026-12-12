"""Tests for the manual GitHub release check (no network)."""

from __future__ import annotations

import unittest

from stableboard import updater


class UpdaterTests(unittest.TestCase):
    def test_parse_version(self) -> None:
        self.assertEqual(updater.parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(updater.parse_version("1.2"), (1, 2, 0))
        self.assertEqual(updater.parse_version("release-2.0.0-beta"), (2, 0, 0))
        self.assertEqual(updater.parse_version(""), (0, 0, 0))

    def test_version_comparison(self) -> None:
        self.assertTrue(updater.is_newer((1, 1, 0), (1, 0, 9)))
        self.assertFalse(updater.is_newer((1, 0, 0), (1, 0, 0)))
        self.assertFalse(updater.is_newer((0, 9, 0), (1, 0, 0)))

    def test_release_assets_are_classified(self) -> None:
        release = updater.release_info_from_json(
            {
                "tag_name": "v1.1.0",
                "html_url": "https://github.com/example/StableBoard/releases/tag/v1.1.0",
                "body": "更新内容",
                "assets": [
                    {"name": "StableBoardSetup.exe", "browser_download_url": "https://example/setup.exe"},
                    {"name": "StableBoard-portable.zip", "browser_download_url": "https://example/portable.zip"},
                ],
            }
        )
        self.assertEqual(release.version, (1, 1, 0))
        self.assertEqual(release.setup_url, "https://example/setup.exe")
        self.assertEqual(release.portable_url, "https://example/portable.zip")

    def test_missing_assets_is_safe(self) -> None:
        release = updater.release_info_from_json({"tag_name": "v1.0.0"})
        self.assertIsNone(release.setup_url)
        self.assertIsNone(release.portable_url)
        self.assertEqual(release.page_url, updater.PROJECT_URL)


if __name__ == "__main__":
    unittest.main()
