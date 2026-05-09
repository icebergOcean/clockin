# -*- coding: utf-8 -*-
"""
cron "30 8 * * *" script-path=clockin/v2ex_qinglong.py,tag=V2EX每日登录奖励
new Env('V2EX 每日登录奖励')

青龙环境变量:
  V2EX_COOKIE              必填。V2EX 登录后的 Cookie。
  V2EX_COOKIE1/2/3...      可选。多账号时推荐用编号变量。

依赖:
  curl_cffi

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

    return text[:180] if text else "页面无可读内容"


def base_headers(cookie: str, referer: str = HOME_URL) -> dict:
    return {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": referer,
        "Cookie": cookie,
    }


def sign(cookie: str) -> Tuple[bool, str]:
    if curl_cffi is None:
        return False, "未安装 curl_cffi，请在青龙依赖管理中安装 curl_cffi"

    session = curl_cffi.Session(impersonate="chrome")

    try:
        daily_response = session.get(
            DAILY_URL,
            headers=base_headers(cookie),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:
        return False, f"打开每日奖励页面失败: {exc}"

    daily_html = daily_response.text
    final_url = str(getattr(daily_response, "url", ""))
    daily_text = strip_tags(daily_html)

    if daily_response.status_code >= 400:
        return False, f"打开每日奖励页面失败: HTTP {daily_response.status_code}"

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
            headers=base_headers(cookie, referer=DAILY_URL),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:
        return False, f"领取每日奖励失败: {exc}"

    redeem_html = redeem_response.text
    if redeem_response.status_code >= 400:
        return False, f"领取每日奖励失败: HTTP {redeem_response.status_code}"

    redeem_text = strip_tags(redeem_html)
    summary = extract_reward_summary(redeem_html)
    if (
        "每日登录奖励已领取" in redeem_text
        or "领取成功" in redeem_text
        or re.search(r"已连续(?:登录|领取)\s*[0-9,]+\s*天", redeem_text)
    ):
        return True, f"签到成功，{summary}"

    return False, f"领取后未确认成功: {summary}"


def notify(title: str, content: str, only_on_failure: bool = False) -> None:
    if only_on_failure and not env_bool("V2EX_NOTIFY_ON_FAILURE", True):
        return

    if not env_bool("V2EX_NOTIFY", False) and not only_on_failure:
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
    cookies = collect_cookies()
    if not cookies:
        msg = "未找到 Cookie，请在青龙环境变量中设置 V2EX_COOKIE"
        print(msg)
        notify("V2EX 签到失败", msg, only_on_failure=True)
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
        notify("V2EX 签到失败", summary, only_on_failure=True)
        return 1

    notify("V2EX 签到完成", summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
