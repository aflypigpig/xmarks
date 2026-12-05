#!/usr/bin/env python3
"""Interactive xMarks login using a separate Chrome profile.

Flow:
- Launch a real Google Chrome with remote debugging enabled
- User logs in manually (supports Google SSO, MFA, etc.)
- Connect via CDP using Playwright to capture cookies
- Save storage state to data/storage_state.json

Supports: macOS, Linux, Windows
"""

from pathlib import Path
import os
import platform
import signal
import socket
import subprocess
import sys
import time
import urllib.request

from sync import DATA_DIR, STORAGE_STATE_PATH, atomic_json, has_login, storage_cookies


CHROME_PROFILE_DIR = DATA_DIR / "chrome-profile"
CDP_PORT = 9223


def find_chrome() -> Path:
    """Find Chrome/Chromium binary on the current platform."""
    system = platform.system()

    candidates = []
    if system == "Darwin":
        candidates = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
            Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
    elif system == "Linux":
        candidates = [
            Path("/usr/bin/google-chrome"),
            Path("/usr/bin/google-chrome-stable"),
            Path("/usr/bin/chromium"),
            Path("/usr/bin/chromium-browser"),
            Path("/snap/bin/chromium"),
        ]
    elif system == "Windows":
        for base in [
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]:
            if base:
                candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")

    for c in candidates:
        if c.exists():
            return c

    raise SystemExit(
        f"Chrome/Chromium not found on {system}.\n"
        "Please install Google Chrome or set CHROME_BIN environment variable."
    )


def wait_for_port(host: str, port: int, timeout: float = 20.0) -> bool:
    start = time.time()
    while time.time() - start < timeout:
        with socket.socket() as sock:
            sock.settimeout(1.0)
            try:
                sock.connect((host, port))
                return True
            except OSError:
                time.sleep(0.5)
    return False


def wait_for_cdp_json(timeout: float = 20.0) -> bool:
    start = time.time()
    url = f"http://127.0.0.1:{CDP_PORT}/json/version"
    while time.time() - start < timeout:
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def launch_real_chrome() -> subprocess.Popen:
    chrome_bin = os.environ.get("CHROME_BIN")
    if chrome_bin:
        chrome_path = Path(chrome_bin)
        if not chrome_path.exists():
            raise SystemExit(f"CHROME_BIN points to non-existent path: {chrome_bin}")
    else:
        chrome_path = find_chrome()

    CHROME_PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(chrome_path),
        f"--user-data-dir={CHROME_PROFILE_DIR}",
        "--remote-debugging-address=127.0.0.1",
        f"--remote-debugging-port={CDP_PORT}",
        "--no-first-run",
        "--no-default-browser-check",
        "--new-window",
        "https://x.com/i/bookmarks",
    ]

    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if platform.system() != "Windows":
        kwargs["start_new_session"] = True

    return subprocess.Popen(cmd, **kwargs)


def main() -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("请安装登录所需依赖：.venv/bin/python -m pip install -e '.[login]'", file=sys.stderr)
        return 1

    with socket.socket() as port_check:
        if port_check.connect_ex(("127.0.0.1", CDP_PORT)) == 0:
            print(f"本机端口 {CDP_PORT} 已被占用；请关闭上一次 xMarks 登录窗口后重试。", file=sys.stderr)
            return 1

    print("xMarks 登录")
    proc = launch_real_chrome()
    try:
        if not wait_for_port("127.0.0.1", CDP_PORT) or not wait_for_cdp_json():
            raise SystemExit("Chrome 未能准备好登录窗口。")

        input("请在 Chrome 中登录 X，看到收藏页后在此按回车：")
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP_PORT}")
            payload = {"cookies": browser.contexts[0].cookies(["https://x.com/"])} if browser.contexts else {}
            browser.close()
        if not has_login(storage_cookies(payload)):
            print("未检测到有效登录；原有凭据未修改。", file=sys.stderr)
            return 1
        atomic_json(STORAGE_STATE_PATH, payload)
        print("登录凭据已保存。可运行 scripts/run-sync.sh。")
        return 0
    finally:
        try:
            if platform.system() == "Windows":
                proc.terminate()
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
