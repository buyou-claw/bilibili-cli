"""Authentication for Bilibili.

Strategy:
1. Load saved credential from ~/.bilibili-cli/credential.json and validate it
   against the API (no timer-based browser probing).
2. If nothing valid is saved, optionally extract cookies from a local browser
   via browser-cookie3 (disable with BILI_BROWSER_COOKIE=0).
3. Fallback: QR code login (see tools/bili_login_server.py for a GUI-friendly,
   self-refreshing QR page).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, Literal

import aiohttp
import qrcode
from bilibili_api.login_v2 import QrCodeLogin, QrCodeLoginEvents
from bilibili_api.utils.network import Api, Credential

logger = logging.getLogger(__name__)

CONFIG_DIR = Path.home() / ".bilibili-cli"
CREDENTIAL_FILE = CONFIG_DIR / "credential.json"

# Required cookies for a valid Bilibili session
REQUIRED_COOKIES = {"SESSDATA"}

# Extra cookie fields that help bypass Bilibili's 412 anti-scraping checks
EXTRA_COOKIE_FIELDS = ("buvid3", "buvid4", "dedeuserid")

# A QR-login SESSDATA lives ~180 days server-side. This constant is kept for
# reporting only: the saved credential is validated against the API, not
# refreshed on a timer. (Refreshing on a timer meant every command after day 7
# paid for a browser-cookie probe that cannot succeed on modern Chromium, where
# App-Bound Encryption blocks external cookie decryption.)
CREDENTIAL_TTL_DAYS = 180
_CREDENTIAL_TTL_SECONDS = CREDENTIAL_TTL_DAYS * 86400

# Browser-cookie extraction is only a fallback used when no credential is saved.
# Set BILI_BROWSER_COOKIE=0 to disable it entirely.
BROWSER_COOKIE_ENABLED = os.environ.get("BILI_BROWSER_COOKIE", "1") != "0"


AuthMode = Literal["optional", "read", "write"]


def get_credential(mode: AuthMode = "read") -> Credential | None:
    """Try auth methods in order and return credential according to mode.

    - optional: only load saved credential (no network validation, no browser scan)
    - read: prefer validated credential; if validation is indeterminate (network),
      return saved/browser credential as best effort
    - write: same as read, but require bili_jct capability
    """
    require_write = mode == "write"

    # 1. Saved credential file. Validate it; do NOT probe browsers on a timer.
    cred = _load_saved_credential()
    if cred:
        if mode == "optional":
            return cred
        validation = _validate_credential(cred, require_write=require_write)
        if validation is True:
            logger.info("Loaded valid credential from %s", CREDENTIAL_FILE)
            return cred
        if validation is None:
            logger.warning("Credential validation failed due to network; using saved credential as best effort")
            return cred
        if validation is False:
            logger.warning("Saved credential is expired, clearing")
            clear_credential()

    if mode == "optional":
        return None

    # 2. Browser cookie extraction — fallback for "nothing saved" only.
    if not BROWSER_COOKIE_ENABLED:
        logger.debug("Browser cookie extraction disabled via BILI_BROWSER_COOKIE=0")
        return None

    cred = _extract_browser_credential()
    if cred:
        validation = _validate_credential(cred, require_write=require_write)
        if validation is True:
            logger.info("Extracted valid credential from local browser")
            save_credential(cred)
            return cred
        if validation is None:
            logger.warning("Skipping browser credential validation due to network; using best effort")
            return cred
        if validation is False:
            logger.warning("Browser cookies are expired/invalid")

    return None


def _is_credential_stale() -> bool:
    """Check if saved credential file is older than TTL."""
    if not CREDENTIAL_FILE.exists():
        return False
    try:
        data = json.loads(CREDENTIAL_FILE.read_text())
        saved_at = data.get("saved_at", 0)
        if not saved_at:
            # Legacy file without saved_at — treat as stale to add the field
            return True
        return (time.time() - saved_at) > _CREDENTIAL_TTL_SECONDS
    except (json.JSONDecodeError, OSError):
        return False


def _validate_credential(cred: Credential, require_write: bool = False) -> bool | None:
    """Check if a credential is valid.

    Returns:
      - True: credential validated by API
      - False: credential confirmed invalid or missing required fields
      - None: validation is indeterminate due to network/transient upstream issues
    """
    from bilibili_api import user
    from bilibili_api.exceptions import NetworkException, ResponseCodeException

    if not getattr(cred, "sessdata", ""):
        return False
    if require_write and not getattr(cred, "bili_jct", ""):
        return False

    # -101 未登录, -400 请求错误, -403 权限不足
    auth_error_codes = {-101, -400, -403}

    async def _check():
        try:
            await user.get_self_info(cred)
            return True
        except NetworkException:
            return None
        except ResponseCodeException as e:
            code = getattr(e, "code", None)
            if code in auth_error_codes:
                return False
            # Unknown upstream error code: the session may still be fine, so
            # keep the credential instead of deleting it.
            logger.warning("Credential validation hit upstream code %s; keeping credential", code)
            return None
        except Exception as e:
            logger.warning("Credential validation failed (%s: %s); keeping credential",
                           type(e).__name__, e)
            return None

    try:
        return asyncio.run(_check())
    except Exception:
        return None


def _load_saved_credential() -> Credential | None:
    """Load credential from saved file."""
    if not CREDENTIAL_FILE.exists():
        return None

    try:
        data = json.loads(CREDENTIAL_FILE.read_text())
        sessdata = data.get("sessdata", "")
        if not sessdata:
            return None
        return Credential(
            sessdata=sessdata,
            bili_jct=data.get("bili_jct", ""),
            ac_time_value=data.get("ac_time_value", ""),
            buvid3=data.get("buvid3", ""),
            buvid4=data.get("buvid4", ""),
            dedeuserid=data.get("dedeuserid", ""),
        )
    except (json.JSONDecodeError, KeyError) as e:
        logger.warning("Failed to load saved credential: %s", e)
        return None


def _extract_browser_credential() -> Credential | None:
    """Extract Bilibili cookies from local browsers using browser-cookie3.

    Runs extraction in a subprocess with timeout to avoid hanging
    when the browser is running (Chrome DB lock issue).
    """
    extract_script = '''
import json, sys
try:
    import browser_cookie3 as bc3
except ImportError:
    print(json.dumps({"error": "not_installed"}))
    sys.exit(0)

browsers = [
    ("Chrome", bc3.chrome),
    ("Firefox", bc3.firefox),
    ("Edge", bc3.edge),
    ("Brave", bc3.brave),
]

for name, loader in browsers:
    try:
        cj = loader(domain_name=".bilibili.com")
        cookies = {c.name: c.value for c in cj if "bilibili.com" in (c.domain or "")}
        if "SESSDATA" in cookies:
            print(json.dumps({"browser": name, "cookies": cookies}))
            sys.exit(0)
    except Exception:
        pass

print(json.dumps({"error": "no_cookies"}))
'''

    try:
        result = subprocess.run(
            [sys.executable, "-c", extract_script],
            capture_output=True,
            text=True,
            timeout=15,
        )

        if result.returncode != 0:
            logger.debug("Cookie extraction subprocess failed: %s", result.stderr)
            return None

        output = result.stdout.strip()
        if not output:
            logger.debug("Cookie extraction returned empty output")
            return None

        data = json.loads(output)

        if "error" in data:
            if data["error"] == "not_installed":
                logger.debug("browser-cookie3 not installed, skipping")
            else:
                logger.debug("No valid Bilibili cookies found in any browser")
            return None

        cookies = data["cookies"]
        browser_name = data["browser"]
        if not REQUIRED_COOKIES.issubset(cookies):
            logger.debug("Browser cookies missing required keys: %s", REQUIRED_COOKIES)
            return None
        logger.info(
            "Found valid cookies in %s (%d cookies)", browser_name, len(cookies)
        )

        return Credential(
            sessdata=cookies.get("SESSDATA", ""),
            bili_jct=cookies.get("bili_jct", ""),
            ac_time_value=cookies.get("ac_time_value", ""),
            buvid3=cookies.get("buvid3", ""),
            buvid4=cookies.get("buvid4", ""),
            dedeuserid=cookies.get("DedeUserID", ""),
        )

    except subprocess.TimeoutExpired:
        logger.warning(
            "Cookie extraction timed out (browser may be running). "
            "Try closing your browser or use `bili login`."
        )
        return None
    except (json.JSONDecodeError, KeyError) as e:
        logger.warning("Cookie extraction parse error: %s", e)
        return None


def save_credential(credential: Credential):
    """Save credential to config file with timestamp for TTL tracking.

    Refuses to persist a credential without a session cookie so a failed login
    can never overwrite a good credential with an unusable empty one.
    """
    sessdata = getattr(credential, "sessdata", "") or ""
    if not sessdata:
        raise RuntimeError("拒绝保存空凭证（SESSDATA 为空）")
    if not (getattr(credential, "bili_jct", "") or ""):
        logger.warning("Saving credential without bili_jct: write actions will be unavailable")

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    data = {
        "sessdata": sessdata,
        "bili_jct": credential.bili_jct,
        "ac_time_value": credential.ac_time_value or "",
        "buvid3": credential.buvid3 or "",
        "buvid4": credential.buvid4 or "",
        "dedeuserid": credential.dedeuserid or "",
        "saved_at": time.time(),
    }
    CREDENTIAL_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    CREDENTIAL_FILE.chmod(0o600)  # Owner-only read/write
    logger.info("Credential saved to %s", CREDENTIAL_FILE)


def clear_credential():
    """Remove saved credential file, keeping one recoverable copy.

    A validated-as-expired credential is still worth a backup: a transient API
    failure (or a test run that touches the real home directory) should never
    silently destroy a 180-day session. The copy is renamed, not deleted, and
    is overwritten on the next clear.
    """
    if not CREDENTIAL_FILE.exists():
        return
    try:
        backup = CREDENTIAL_FILE.with_suffix(".json.bak")
        if backup.exists():
            backup.unlink()
        CREDENTIAL_FILE.replace(backup)
        logger.info("Credential moved to %s (recoverable)", backup)
    except OSError as e:  # pragma: no cover - filesystem edge case
        logger.warning("Could not back up credential (%s); deleting", e)
        CREDENTIAL_FILE.unlink()


def _supports_unicode_half_blocks() -> bool:
    """Return True when stdout encoding can represent half-block glyphs."""
    encoding = getattr(sys.stdout, "encoding", None)
    if not encoding:
        return False
    try:
        "▀▄█".encode(encoding)
    except (LookupError, UnicodeEncodeError):
        return False
    return True


def _render_compact_qr(data: str) -> str | None:
    """Render a compact QR code using Unicode half-block characters.

    Uses ▀, ▄, █, and space to encode two vertical modules per character row,
    reducing the QR code height by half compared to full-block rendering.
    Each module is 1 character wide (vs 2 in qrcode-terminal), so total area
    is ~25% of the original.
    """
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L)
    qr.add_data(data)
    qr.make(fit=True)
    matrix = qr.get_matrix()

    # Add 1-module quiet zone
    size = len(matrix)
    padded = [[False] * (size + 2)]
    for row in matrix:
        padded.append([False] + list(row) + [False])
    padded.append([False] * (size + 2))
    matrix = padded
    rows = len(matrix)

    # Check terminal width and warn if too narrow
    term_cols = shutil.get_terminal_size(fallback=(80, 24)).columns
    qr_width = len(matrix[0])
    if qr_width > term_cols:
        logger.warning(
            "Terminal width (%d) too narrow for compact QR (%d), falling back",
            term_cols,
            qr_width,
        )
        return None

    lines: list[str] = []
    # Process two rows at a time using half-block characters
    # top=black, bottom=black → █ (full block)
    # top=black, bottom=white → ▀ (upper half)
    # top=white, bottom=black → ▄ (lower half)
    # top=white, bottom=white → ' ' (space)
    for y in range(0, rows, 2):
        line = ""
        top_row = matrix[y]
        bottom_row = matrix[y + 1] if y + 1 < rows else [False] * len(top_row)
        for x in range(len(top_row)):
            top = top_row[x]
            bottom = bottom_row[x]
            if top and bottom:
                line += "█"
            elif top and not bottom:
                line += "▀"
            elif not top and bottom:
                line += "▄"
            else:
                line += " "
        lines.append(line)
    return "\n".join(lines)


def _get_qr_terminal_output(login: QrCodeLogin) -> str:
    """Choose compact QR rendering when possible, otherwise use default output."""
    default_qr = login.get_qrcode_terminal()

    qr_link = getattr(login, "_QrCodeLogin__qr_link", None)
    if not qr_link:
        logger.warning("QR link unavailable from QrCodeLogin internals, using default renderer")
        return default_qr

    if not _supports_unicode_half_blocks():
        logger.warning("stdout encoding cannot render Unicode QR blocks, using default renderer")
        return default_qr

    compact_qr = _render_compact_qr(qr_link)
    if compact_qr is None:
        return default_qr
    return compact_qr


_LOGIN_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# Web QR login poll endpoint (kept in sync with bilibili_api's data/api/login.json)
_QRCODE_POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"


def _absorb_set_cookie(headers: object, jar: dict[str, str]) -> None:
    """Collect every cookie from a response's Set-Cookie headers."""
    for raw in headers.getall("Set-Cookie", []):  # type: ignore[attr-defined]
        parsed = SimpleCookie()
        try:
            parsed.load(raw)
        except Exception:  # noqa: BLE001 - malformed cookie should not break login
            continue
        for name, morsel in parsed.items():
            if morsel.value:
                jar[name.lower()] = morsel.value


async def _credential_from_cross_domain(
    url: str, refresh_token: str = ""
) -> Credential | None:
    """Exchange a QR-login ticket for cookies.

    Bilibili's web QR flow returns a ``crossDomain`` URL carrying a one-time
    ``ticket`` instead of the cookies themselves, so ``QrCodeLogin`` yields an
    empty ``Credential``.  Following that URL (and its cross-domain hops) sets
    the real ``SESSDATA`` / ``bili_jct`` / ``DedeUserID`` cookies.
    """
    if not url:
        return None

    jar: dict[str, str] = {}
    headers = {
        "User-Agent": _LOGIN_UA,
        "Referer": "https://www.bilibili.com/",
        "Origin": "https://www.bilibili.com",
    }

    try:
        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(
            headers=headers,
            timeout=timeout,
            cookie_jar=aiohttp.CookieJar(unsafe=True),
        ) as session:
            current = url
            for _hop in range(6):
                async with session.get(current, allow_redirects=False) as resp:
                    _absorb_set_cookie(resp.headers, jar)
                    for cookie in session.cookie_jar:
                        jar.setdefault(cookie.key.lower(), cookie.value)
                    location = resp.headers.get("Location")
                    if not location:
                        break
                    if location.startswith("/"):
                        current = "https://passport.bilibili.com" + location
                    else:
                        current = location
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        logger.warning("Ticket exchange failed: %s", e)
        return None

    sessdata = jar.get("sessdata", "")
    bili_jct = jar.get("bili_jct", "")
    logger.debug("Cross-domain exchange cookies: %s", sorted(jar))
    if not sessdata or not bili_jct:
        logger.warning("Ticket exchange returned no usable cookies: %s", sorted(jar))
        return None

    return Credential(
        sessdata=sessdata,
        bili_jct=bili_jct,
        dedeuserid=jar.get("dedeuserid", ""),
        ac_time_value=refresh_token,
        buvid3=jar.get("buvid3", ""),
        buvid4=jar.get("buvid4", ""),
    )


async def qr_login() -> Credential:
    """QR code login via terminal.

    Displays a QR code in the terminal, polls until login completes,
    then saves and returns the credential.
    """
    login = QrCodeLogin()
    await login.generate_qrcode()

    # Display QR code in terminal
    print("\n📱 请使用 Bilibili App 扫描以下二维码登录:\n")
    print(_get_qr_terminal_output(login))
    print("\n⭐ 扫码后请在手机上确认登录...")

    # Capture the poll response so we can finish the login when bilibili-api
    # returns an empty credential (new ticket-based web QR flow).
    captured: dict[str, str] = {}
    original_check_state = login.check_state

    async def check_state_and_capture():
        raw: Any = (
            await Api(
                url=_QRCODE_POLL_URL,
                method="GET",
                verify=False,
                credential=Credential(),
            )
            .update_params(
                qrcode_key=login._QrCodeLogin__qr_key,  # type: ignore[attr-defined]
                source="main-fe-header",
            )
            .result
        )
        if isinstance(raw, dict) and raw.get("code") == 0:
            captured["url"] = str(raw.get("url") or "")
            captured["refresh_token"] = str(raw.get("refresh_token") or "")
        return await original_check_state()

    login.check_state = check_state_and_capture  # type: ignore[method-assign]

    # Poll login state
    while True:
        state = await login.check_state()

        if state == QrCodeLoginEvents.DONE:
            credential = login.get_credential()
            if not credential.sessdata:
                # New-style web QR flow: the poll response carries a one-time
                # ticket that must be exchanged for cookies before we have a
                # real credential.
                logger.debug("Empty credential from QrCodeLogin, exchanging ticket")
                fetched = await _credential_from_cross_domain(
                    captured.get("url", ""), captured.get("refresh_token", "")
                )
                if fetched is None:
                    raise RuntimeError(
                        "登录成功但未能获取凭证。请重试，或手动从浏览器导出 Cookie。"
                    )
                credential = fetched
            save_credential(credential)
            print("\n✅ 登录成功！凭证已保存")
            return credential

        elif state == QrCodeLoginEvents.TIMEOUT:
            raise RuntimeError("二维码已过期，请重试")

        elif state == QrCodeLoginEvents.CONF:
            print("  📲 已扫码，请在手机上确认...")

        await asyncio.sleep(2)
