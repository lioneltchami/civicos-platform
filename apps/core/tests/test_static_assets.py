"""Smoke tests for the public shell assets."""

from pathlib import Path

from django.test import Client, SimpleTestCase


class StaticAssetPresenceTest(SimpleTestCase):
    def test_public_shell_assets_exist(self):
        repo_root = Path(__file__).resolve().parents[3]
        expected_paths = [
            repo_root / "static" / "js" / "htmx.min.js",
            repo_root / "static" / "js" / "alpine.min.js",
            repo_root / "static" / "images" / "favicon.svg",
            repo_root / "static" / "images" / "favicon.ico",
            repo_root / "static" / "images" / "civicos-mark-180.png",
            repo_root / "static" / "images" / "civicos-wordmark-dark.svg",
            repo_root / "static" / "images" / "og-image.png",
            repo_root / "brand" / "civicos-mark.svg",
            repo_root / "brand" / "civicos-mark-dark.svg",
            repo_root / "brand" / "civicos-wordmark.svg",
            repo_root / "brand" / "civicos-wordmark-dark.svg",
            repo_root / "brand" / "LOGO-USAGE.md",
        ]

        for path in expected_paths:
            self.assertTrue(path.is_file(), f"Missing static asset: {path}")

    def test_favicon_svg_is_modular_c_mark(self):
        repo_root = Path(__file__).resolve().parents[3]
        favicon = (repo_root / "static" / "images" / "favicon.svg").read_text(encoding="utf-8")
        self.assertIn("#123764", favicon)
        self.assertNotIn("#07111D", favicon)
        self.assertNotIn("paint0_linear", favicon)

    def test_favicon_ico_redirects_to_static_file(self):
        response = Client().get("/favicon.ico")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "/static/images/favicon.ico")
