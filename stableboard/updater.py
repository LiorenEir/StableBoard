"""Manual GitHub Releases update check.

StableBoard never checks for updates on its own.  The only entry point is the
"检查更新" menu action, which asks the GitHub Releases API for the latest
release and compares its tag with the installed version.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PySide6.QtCore import QThread, Signal

# Change these two values once, before publishing the repository.  Keeping the
# owner/repository here means the rest of the app never hard-codes a URL.
GITHUB_OWNER = "Lioren-Eir"
GITHUB_REPO = "StableBoard"
PROJECT_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"
RELEASES_URL = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"


@dataclass(frozen=True)
class ReleaseInfo:
    tag: str
    version: tuple[int, int, int]
    page_url: str
    notes: str
    setup_url: str | None = None
    portable_url: str | None = None


def parse_version(text: str) -> tuple[int, int, int]:
    """Parse v1.2.3 / 1.2 / 1.2.3-beta into a comparable tuple."""
    match = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", text or "")
    if not match:
        return (0, 0, 0)
    return tuple(int(part or 0) for part in match.groups())  # type: ignore[return-value]


def release_info_from_json(data: dict) -> ReleaseInfo:
    """Convert a GitHub release payload into the small object used by the UI."""
    tag = str(data.get("tag_name") or data.get("name") or "")
    assets = data.get("assets") if isinstance(data.get("assets"), list) else []
    setup_url = None
    portable_url = None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").lower()
        url = asset.get("browser_download_url")
        if not isinstance(url, str):
            continue
        if setup_url is None and name.endswith(".exe") and ("setup" in name or "install" in name):
            setup_url = url
        if portable_url is None and name.endswith(".zip"):
            portable_url = url
    return ReleaseInfo(
        tag=tag,
        version=parse_version(tag),
        page_url=str(data.get("html_url") or PROJECT_URL),
        notes=str(data.get("body") or ""),
        setup_url=setup_url,
        portable_url=portable_url,
    )


def fetch_latest_release(timeout: float = 8.0) -> ReleaseInfo:
    """Fetch the latest release.  Network errors are raised to the caller."""
    request = Request(
        RELEASES_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "StableBoard-Updater",
        },
    )
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https URL
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("GitHub 返回了无法识别的数据")
    return release_info_from_json(payload)


def is_newer(remote: tuple[int, int, int], current: tuple[int, int, int]) -> bool:
    return remote > current


class UpdateCheckThread(QThread):
    """A one-shot network request, deliberately never started automatically."""

    found = Signal(object)
    failed = Signal(str)

    def run(self) -> None:  # noqa: D401 - Qt entry point
        try:
            self.found.emit(fetch_latest_release())
        except HTTPError as exc:
            if exc.code == 404:
                self.failed.emit("没有找到 GitHub Release，请先发布一个版本。")
            elif exc.code == 403:
                self.failed.emit("GitHub API 访问受限，请稍后再试。")
            else:
                self.failed.emit(f"检查更新失败：HTTP {exc.code}")
        except (URLError, TimeoutError, OSError) as exc:
            self.failed.emit(f"无法连接 GitHub：{exc}")
        except (ValueError, json.JSONDecodeError) as exc:
            self.failed.emit(f"更新信息格式错误：{exc}")
