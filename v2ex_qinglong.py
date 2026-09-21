# -*- coding: utf-8 -*-
"""
cron "30 8 * * *" script-path=clockin/v2ex_qinglong.py,tag=V2EX每日登录奖励
new Env('V2EX 每日登录奖励')

青龙环境变量:
  V2EX_COOKIE              必填。V2EX 登录后的 Cookie。
  V2EX_COOKIE1/2/3...      可选。多账号时推荐用编号变量。
  V2EX_USER_AGENT          可选。获取 Cookie 时浏览器的 User-Agent。
  V2EX_IMPERSONATE         可选。curl_cffi 浏览器指纹，默认 chrome150。

依赖:
  curl_cffi >= 0.16.3（旧版默认浏览器指纹可能触发 Cloudflare 验证）

"""

import html
import os
import random
import re
import sys
import time
from datetime import datetime
from typing import List, Optional, Tuple
from urllib.parse import urljoin

try:
    import curl_cffi
except ImportError:
    curl_cffi = None  # type: ignore[assignment]


BASE_URL = "https://www.v2ex.com"
HOME_URL = f"{BASE_URL}/"
DAILY_URL = f"{BASE_URL}/mission/daily"
TIMEOUT_SECONDS = 20
DEFAULT_IMPERSONATE = "chrome150"
MIN_CURL_CFFI_VERSION = (0, 16, 3)

REDEEM_PATTERNS = [
    re.compile(r"location\.href\s*=\s*['\"](?P<url>/mission/daily/redeem\?once=[^'\"]+)['\"]"),
    re.compile(r"href\s*=\s*['\"](?P<url>/mission/daily/redeem\?once=[^'\"]+)['\"]"),
]


def env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    return bool_from_value(value, default)


def bool_from_value(value, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value.strip())
    except ValueError:
        print(f"{name} 配置无效: {value}，使用默认值 {default}")
        return default


def collect_cookies() -> List[str]:
    cookies: List[str] = []

    index = 1
    while True:
        value = os.getenv(f"V2EX_COOKIE{index}")
        if not value:
            break
        cookies.append(value.strip())
        index += 1

    if cookies:
        return cookies

    raw = os.getenv("V2EX_COOKIE") or ""
    raw = raw.replace("\\n", "\n")
    for part in raw.replace("@@", "\n").splitlines():
        part = part.strip()
        if part:
            cookies.append(part)

    return cookies


def fmt_seconds(seconds: int) -> str:
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}小时{minutes}分{sec}秒"
    if minutes:
        return f"{minutes}分{sec}秒"
    return f"{sec}秒"


def sleep_random_delay() -> None:
    if not env_bool("CLOCKIN_RANDOM_DELAY", True):
        print("随机延迟: 已关闭")
        return

    max_delay = env_int("CLOCKIN_RANDOM_DELAY_MAX", 3600)
    max_delay = max(0, max_delay)
    delay = random.randint(0, max_delay)

    now = datetime.now()
    eta = datetime.fromtimestamp(time.time() + delay)
    print(f"当前时间: {now:%Y-%m-%d %H:%M:%S}")
    print(f"随机延迟: {fmt_seconds(delay)}，预计签到: {eta:%H:%M:%S}")

    while delay > 0:
        step = min(delay, 60)
        time.sleep(step)
        delay -= step
        if delay > 0:
            print(f"剩余等待: {fmt_seconds(delay)}")


def strip_tags(text: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", text, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def extract_redeem_url(page_html: str) -> Optional[str]:
    for pattern in REDEEM_PATTERNS:
        match = pattern.search(page_html)
        if match:
            return urljoin(BASE_URL, html.unescape(match.group("url")))
    return None


def extract_reward_summary(page_html: str) -> str:
    text = strip_tags(page_html)
    day_match = re.search(r"已连续(?:登录|领取)\s*([0-9,]+)\s*天", text)
    coin_match = re.search(r"(?:领取|获得|奖励)\s*([0-9,]+)\s*铜币", text)

    parts: List[str] = []
    if day_match:
        parts.append(f"已连续 {day_match.group(1)} 天")
    if coin_match:
        parts.append(f"获得 {coin_match.group(1)} 铜币")
    if parts:
        return "，".join(parts)

    for keyword in ("每日登录奖励已领取", "领取成功", "已领取"):
        if keyword in text:
            return keyword

    return "未提取到奖励详情"


def impersonate_profile() -> str:
    return os.getenv("V2EX_IMPERSONATE", "").strip() or DEFAULT_IMPERSONATE


def curl_cffi_version() -> str:
    version = getattr(curl_cffi, "__version__", "")
    if isinstance(version, str) and re.fullmatch(r"[a-zA-Z0-9_.+-]{1,64}", version):
        return version
    return "未知"


def runtime_error() -> Optional[str]:
    if curl_cffi is None:
        return "未安装 curl_cffi，请在青龙依赖管理中安装 curl_cffi>=0.16.3"
    version = curl_cffi_version()
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:\D|$)", version)
    if match and tuple(map(int, match.groups())) < MIN_CURL_CFFI_VERSION:
        return f"当前 Python 实际加载 curl_cffi {version}，需要 >=0.16.3；请检查青龙任务使用的 Python 依赖路径"
    return None


def client_summary() -> str:
    profile = impersonate_profile()
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", profile):
        profile = "格式异常"
    return f"curl_cffi={curl_cffi_version()}，V2EX_IMPERSONATE={profile}"


def request_error(stage: str, exc: Exception) -> str:
    if type(exc).__name__ == "ImpersonateError":
        return f"{stage}: 当前 curl_cffi 不支持 V2EX_IMPERSONATE 指纹配置，请检查配置或使用默认 {DEFAULT_IMPERSONATE}"
    return f"{stage}: {type(exc).__name__}，请检查网络和浏览器指纹配置"


def base_headers(referer: str = HOME_URL) -> dict:
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": referer,
    }
    user_agent = os.getenv("V2EX_USER_AGENT", "").strip()
    if user_agent:
        headers["User-Agent"] = user_agent
    return headers


def sign(cookie: str) -> Tuple[bool, str]:
    error = runtime_error()
    if error:
        return False, error

    session = None
    try:
        session = curl_cffi.Session(impersonate=impersonate_profile())
        # 只导入一次，让后续 Set-Cookie 更新会话，避免固定 Cookie 请求头覆盖新值。
        for part in cookie.split(";"):
            name, separator, value = part.strip().partition("=")
            if separator and name:
                session.cookies.set(name, value, domain=".v2ex.com", path="/")
        ok, message = sign_session(session)
        if not ok:
            message = f"{message}；配置检查: {config_summary(cookie)}"
        return ok, message
    except Exception as exc:
        return False, f"{request_error('初始化或请求失败', exc)}；配置检查: {config_summary(cookie)}"
    finally:
        if session is not None:
            session.close()


def config_summary(cookie: str) -> str:
    """报告运行版本和配置状态，不输出 Cookie、UA 或代理地址。"""
    has_clearance = any(
        name.strip() == "cf_clearance" and bool(value.strip())
        for name, separator, value in (part.partition("=") for part in cookie.split(";"))
        if separator
    )
    user_agent = bool(os.getenv("V2EX_USER_AGENT", "").strip())
    if any(os.getenv(name, "").strip() for name in (
        "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"
    )):
        proxy = "检测到系统代理变量"
    else:
        proxy = "未设置代理变量（实际出口需自行核对）"
    return (
        f"{client_summary()}，"
        f"cf_clearance={'已提供（不代表有效）' if has_clearance else '未提供'}，"
        f"V2EX_USER_AGENT={'已设置' if user_agent else '未设置（使用指纹默认 UA）'}，{proxy}"
    )


def is_cloudflare_challenge(response) -> bool:
    headers = {key.lower(): value for key, value in response.headers.items()}
    if headers.get("cf-mitigated", "").strip().lower() == "challenge":
        return True

    # 正常 HTML 也可能包含 /cdn-cgi/challenge-platform/ 的后台检测脚本。
    # 响应头缺失时，同时检查验证页标题和 Cloudflare 标记，避免误判正常页面。
    body = response.text.lower()
    title = re.search(r"<title\b[^>]*>(.*?)</title\s*>", body, re.S)
    return bool(
        title
        and strip_tags(title.group(1)) in {"just a moment...", "just a moment…"}
        and any(marker in body for marker in (
            "/cdn-cgi/challenge-platform/", "cf-chl-", "_cf_chl_opt"
        ))
    )


def response_error(response) -> Optional[str]:
    """只输出错误分类，不记录 Cookie、令牌或整段响应正文。"""
    status = response.status_code
    if is_cloudflare_challenge(response):
        return (
            f"HTTP {status}，Cloudflare 人机验证拦截，尚不能判断登录 Cookie 是否有效；"
            "请先核对日志中的指纹配置。若仍被拦截，在同一出口 IP 的浏览器中"
            "完成验证后更新完整 Cookie 和对应 UA；curl_cffi 不会执行 JS 验证"
        )
    if status == 403:
        return (
            "HTTP 403，服务器拒绝访问（未检测到 Cloudflare 验证页）；"
            "请在与青龙相同出口网络的浏览器访问每日奖励页面，"
            "若同样失败请检查出口 IP/代理限制，否则更新完整 Cookie 和浏览器参数"
        )
    if status >= 400:
        return f"HTTP {status}"
    return None


def sign_session(session) -> Tuple[bool, str]:
    try:
        daily_response = session.get(
            DAILY_URL,
            headers=base_headers(),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:
        return False, request_error("打开每日奖励页面失败", exc)

    # 已明确识别的验证页无法通过 HTTP 重试解决，不再请求首页。
    if is_cloudflare_challenge(daily_response):
        return False, f"打开每日奖励页面失败: {response_error(daily_response)}"

    # 普通 403 可能需先访问首页获取服务器 Cookie；只恢复一次。
    if daily_response.status_code == 403:
        try:
            home_response = session.get(
                HOME_URL, headers=base_headers(), timeout=TIMEOUT_SECONDS
            )
            home_error = response_error(home_response)
            if home_error:
                return False, f"打开每日奖励页面失败，首页检查也失败: {home_error}"
            daily_response = session.get(
                DAILY_URL, headers=base_headers(), timeout=TIMEOUT_SECONDS
            )
        except Exception as exc:
            return False, request_error("403 后恢复会话失败", exc)

    error = response_error(daily_response)
    if error:
        return False, f"打开每日奖励页面失败: {error}"

    daily_html = daily_response.text
    final_url = str(getattr(daily_response, "url", ""))
    daily_text = strip_tags(daily_html)

    if "/signin" in final_url or ("登录" in daily_text and "每日登录奖励" not in daily_html):
        return False, "Cookie 可能已失效，访问每日奖励页面被重定向到登录页"

    if "每日登录奖励已领取" in daily_html:
        return True, "今日已领取每日登录奖励"

    redeem_url = extract_redeem_url(daily_html)
    if not redeem_url:
        text = strip_tags(daily_html)
        if "领取今日的登录奖励" not in text and "每日登录奖励" not in text:
            return False, "未找到每日奖励入口，请检查 Cookie 是否有效"
        return False, "未找到领取链接，页面结构可能已变化"

    try:
        redeem_response = session.get(
            redeem_url,
            headers=base_headers(referer=DAILY_URL),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:
        return False, request_error("领取每日奖励失败", exc)

    redeem_html = redeem_response.text
    error = response_error(redeem_response)
    if error:
        return False, f"领取每日奖励失败: {error}"

    redeem_text = strip_tags(redeem_html)
    if "每日登录奖励已领取" in redeem_text or "领取成功" in redeem_text:
        return True, f"签到成功，{extract_reward_summary(redeem_html)}"

    # 连续登录天数也会出现在未领取页面；只读复查一次，不重复提交 once 令牌。
    try:
        check_response = session.get(
            DAILY_URL, headers=base_headers(), timeout=TIMEOUT_SECONDS
        )
    except Exception as exc:
        return False, request_error("领取后检查状态失败", exc)
    error = response_error(check_response)
    if error:
        return False, f"领取后检查状态失败: {error}"
    if "每日登录奖励已领取" in strip_tags(check_response.text):
        return True, f"签到成功，{extract_reward_summary(check_response.text)}"
    return False, "领取后未确认成功，请在浏览器中查看每日奖励状态"


def notify(title: str, content: str, failed: bool = False) -> None:
    if env_bool("CLOCKIN_NOTIFY_ONLY_FAILURE", True) and not failed:
        return

    try:
        from notify import send  # type: ignore
    except ImportError:
        return
    try:
        send(title, content)
    except Exception as exc:
        print(f"青龙通知发送失败: {exc}")


def main() -> int:
    print(f"运行环境: {client_summary()}")
    error = runtime_error()
    if error:
        print(error)
        notify("V2EX 签到失败", error, failed=True)
        return 1

    cookies = collect_cookies()
    if not cookies:
        msg = "未找到 Cookie，请在青龙环境变量中设置 V2EX_COOKIE"
        print(msg)
        notify("V2EX 签到失败", msg, failed=True)
        return 1

    print(f"共发现 {len(cookies)} 个账号")
    sleep_random_delay()

    lines: List[str] = []
    failed = 0
    for index, cookie in enumerate(cookies, start=1):
        account = f"账号{index}"
        print(f"\n==== {account} 开始签到 ====")
        ok, message = sign(cookie)
        status = "成功" if ok else "失败"
        print(f"{account} {status}: {message}")
        lines.append(f"{account}: {status} - {message}")
        if not ok:
            failed += 1
        if index < len(cookies):
            time.sleep(random.randint(3, 8))

    summary = "\n".join(lines)
    print("\n==== V2EX 签到汇总 ====")
    print(summary)

    if failed:
        notify("V2EX 签到失败", summary, failed=True)
        return 1

    notify("V2EX 签到完成", summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
