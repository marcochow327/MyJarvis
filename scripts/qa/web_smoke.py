"""Playwright (Chromium-only) smoke-test suite for MapBible & HK Rent."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

SITES: dict[str, str] = {
    "mapbible": "https://mapbible.netlify.app",
    "hkrent": "https://hkrent.netlify.app",
}
VIEWPORTS: dict[str, dict[str, int]] = {
    "desktop": {"width": 1440, "height": 900},
    "mobile": {"width": 390, "height": 844},
}


def _find_cached_chromium() -> str | None:
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return None
    cache_dir = Path(local_app) / "ms-playwright"
    if not cache_dir.is_dir():
        return None
    for pattern in (
        "chromium_headless_shell-*/chrome-headless-shell-win64/chrome-headless-shell.exe",
        "chromium-*/chrome-win64/chrome.exe",
    ):
        matches = sorted(cache_dir.glob(pattern), reverse=True)
        if matches:
            return str(matches[0])
    return None


def run_smoke(sites: list[str], out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    cached_exe = _find_cached_chromium()

    with sync_playwright() as p:
        launch_kwargs: dict[str, Any] = {"headless": True}
        if cached_exe:
            launch_kwargs["executable_path"] = cached_exe
        browser = p.chromium.launch(**launch_kwargs)
        try:
            for site_key in sites:
                url = SITES[site_key]
                for vp_name, vp_size in VIEWPORTS.items():
                    context = browser.new_context(viewport=vp_size)
                    page = context.new_page()
                    console_errors: list[str] = []
                    page_errors: list[str] = []
                    page.on(
                        "console",
                        lambda msg: console_errors.append(msg.text)
                        if msg.type == "error"
                        else None,
                    )
                    page.on("pageerror", lambda err: page_errors.append(str(err)))

                    t0 = time.monotonic()
                    status = 0
                    try:
                        resp = page.goto(url, wait_until="networkidle", timeout=25000)
                        status = resp.status if resp else 0
                    except Exception:
                        resp = page.goto(url, wait_until="domcontentloaded", timeout=25000)
                        status = resp.status if resp else 0
                    elapsed_ms = round((time.monotonic() - t0) * 1000)

                    title = page.title()
                    body_len = len((page.inner_text("body") or "").strip())
                    shot_path = out_dir / f"{site_key}_{vp_name}.png"
                    page.screenshot(path=str(shot_path), full_page=False)
                    context.close()

                    ok = status == 200 and body_len > 0 and len(page_errors) == 0
                    results.append(
                        {
                            "site": site_key,
                            "url": url,
                            "viewport": vp_name,
                            "status": status,
                            "title": title,
                            "elapsed_ms": elapsed_ms,
                            "body_chars": body_len,
                            "console_errors": console_errors,
                            "page_errors": page_errors,
                            "screenshot": str(shot_path),
                            "ok": ok,
                        }
                    )
        finally:
            browser.close()

    report = {
        "ok": all(r["ok"] for r in results),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "results": results,
    }
    (out_dir / "web_smoke_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Chromium-only Playwright smoke tests.")
    parser.add_argument(
        "--sites",
        nargs="+",
        choices=list(SITES.keys()),
        default=list(SITES.keys()),
    )
    args = parser.parse_args()
    report = run_smoke(args.sites, Path("dist/qa"))
    for r in report["results"]:
        tag = "PASS" if r["ok"] else "FAIL"
        print(
            f"[{tag}] {r['site']} ({r['viewport']}) HTTP={r['status']} "
            f"{r['elapsed_ms']}ms console_err={len(r['console_errors'])} "
            f"page_err={len(r['page_errors'])} -> {r['screenshot']}"
        )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
