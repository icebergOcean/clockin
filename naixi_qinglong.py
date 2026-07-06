# -*- coding: utf-8 -*-
"""
cron "15 8 * * *" script-path=clockin/naixi_qinglong.py,tag=奶昔论坛签到
new Env('奶昔论坛签到')

青龙环境变量:
  NAIXI_COOKIE              必填。奶昔论坛 (forum.naixi.net) 登录后的 Cookie。
  NAIXI_COOKIE1/2/3...      可选。多账号时推荐用编号变量。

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

try:
    import curl_cffi
except ImportError:
    curl_cffi = None  # type: ignore[assignment]


BASE_URL = "https://forum.naixi.net"
SIGN_PAGE_URL = f"{BASE_URL}/plugin.php?id=k_misign:sign"
SIGN_API = (
    f"{BASE_URL}/plugin.php?id=k_misign:sign"
    "&operation=qiandao&format=empty&inajax=1&ajaxtarget=JD_sign"
)
TIMEOUT_SECONDS = 20

FORMHASH_PATTERN = re.compile(r"formhash=([a-fA-F0-9]{8,})")
CDATA_PATTERN = re.compile(r"<!\[CDATA\[([\s\S]*?)\]\]>")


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
        value = os.getenv(f"NAIXI_COOKIE{index}")
        if not value:
            break
        cookies.append(value.strip())
        index += 1

    if cookies:
        return cookies

    raw = os.getenv("NAIXI_COOKIE") or ""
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


def base_headers(cookie: str, ajax: bool = False) -> dict:
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": SIGN_PAGE_URL,
        "Cookie": cookie,
    }
    if ajax:
        headers["Accept"] = "*/*"
        headers["X-Requested-With"] = "XMLHttpRequest"
    return headers


def extract_hidden_value(page_html: str, field_id: str) -> str:
    match = re.search(
        rf'id="{field_id}"[^>]*value="([^"]*)"',
        page_html,
    )
    return match.group(1).strip() if match else ""


def extract_sign_stats(page_html: str) -> str:
    days = extract_hidden_value(page_html, "lxdays")
    total = extract_hidden_value(page_html, "lxtdays")
    reward = extract_hidden_value(page_html, "lxreward")

    parts: List[str] = []
    if days:
        parts.append(f"连续签到 {days} 天")
    if total:
        parts.append(f"累计签到 {total} 天")
    if reward:
        parts.append(f"今日奖励 {reward}")
    return "，".join(parts)


def fetch_sign_page(session, cookie: str) -> Tuple[Optional[str], str]:
    """返回 (页面 HTML, 错误信息)。"""
    try:
        response = session.get(
            SIGN_PAGE_URL,
            headers=base_headers(cookie),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:
        return None, f"打开签到页面失败: {exc}"

    if response.status_code >= 400:
        return None, f"打开签到页面失败: HTTP {response.status_code}"

    return response.text, ""


def sign(cookie: str) -> Tuple[bool, str]:
    if curl_cffi is None:
        return False, "未安装 curl_cffi，请在青龙依赖管理中安装 curl_cffi"

    session = curl_cffi.Session(impersonate="chrome")

    page_html, error = fetch_sign_page(session, cookie)
    if page_html is None:
        return False, error

    formhash_match = FORMHASH_PATTERN.search(page_html)
    if not formhash_match:
        if "member.php?mod=logging&amp;action=login" in page_html:
            return False, "Cookie 可能已失效，签到页面显示未登录"
        return False, "未找到 formhash，页面结构可能已变化"

    if "今日已签" in page_html:
        stats = extract_sign_stats(page_html)
        return True, f"今日已签到，{stats}" if stats else "今日已签到"

    sign_url = f"{SIGN_API}&formhash={formhash_match.group(1)}"
    try:
        response = session.get(
            sign_url,
            headers=base_headers(cookie, ajax=True),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:
        return False, f"签到请求异常: {exc}"

    if response.status_code >= 400:
        return False, f"签到请求失败: HTTP {response.status_code}"

    cdata_match = CDATA_PATTERN.search(response.text)
    message = html.unescape(cdata_match.group(1)).strip() if cdata_match else ""

    if message and "已签" not in message and "成功" not in message:
        return False, f"签到失败: {message}"

    # format=empty 时成功返回空 CDATA，重新拉取页面确认并读取统计
    page_html, error = fetch_sign_page(session, cookie)
    if page_html is None:
        return True, message or "签到成功（获取统计信息失败）"

    stats = extract_sign_stats(page_html)
    if "今日已签" in page_html:
        return True, f"签到成功，{stats}" if stats else "签到成功"

    return False, message or "签到后页面未确认成功，请手动检查"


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
    cookies = collect_cookies()
    if not cookies:
        msg = "未找到 Cookie，请在青龙环境变量中设置 NAIXI_COOKIE"
        print(msg)
        notify("奶昔论坛签到失败", msg, failed=True)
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
    print("\n==== 奶昔论坛签到汇总 ====")
    print(summary)

    if failed:
        notify("奶昔论坛签到失败", summary, failed=True)
        return 1

    notify("奶昔论坛签到完成", summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
