# -*- coding: utf-8 -*-
"""
cron "0 8 * * *" script-path=clockin/nodeseek_qinglong.py,tag=NodeSeek签到鸡腿
new Env('NodeSeek 签到鸡腿')

青龙环境变量:
  NODESEEK_COOKIE              必填。NodeSeek 登录后的 Cookie。
  NODESEEK_COOKIE1/2/3...      可选。多账号时推荐用编号变量。
  NODESEEK_ATTENDANCE_RANDOM   可选。是否随机鸡腿，默认 false，固定签到。

依赖:
  curl_cffi

"""

import json
import os
import random
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Tuple

try:
    import curl_cffi
except ImportError:
    curl_cffi = None  # type: ignore[assignment]


BOARD_URL = "https://www.nodeseek.com/board"
ATTENDANCE_API = "https://www.nodeseek.com/api/attendance"
TIMEOUT_SECONDS = 20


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
        value = os.getenv(f"NODESEEK_COOKIE{index}") or os.getenv(f"NS_COOKIE{index}")
        if not value:
            break
        cookies.append(value.strip())
        index += 1

    if cookies:
        return cookies

    raw = os.getenv("NODESEEK_COOKIE") or os.getenv("NS_COOKIE") or ""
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


def sleep_random_delay() -> int:
    if not env_bool("CLOCKIN_RANDOM_DELAY", True):
        print("随机延迟: 已关闭")
        return 0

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

    return delay


def parse_response_body(body: bytes) -> Dict[str, Any]:
    text = body.decode("utf-8", errors="replace").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"success": False, "message": text[:300]}


def sign(cookie: str, random_attendance: bool) -> Tuple[bool, str, Dict[str, Any]]:
    if curl_cffi is None:
        return False, "未安装 curl_cffi，请在青龙依赖管理中安装 curl_cffi", {}

    url = f"{ATTENDANCE_API}?random={str(random_attendance).lower()}"
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": "https://www.nodeseek.com",
        "Referer": BOARD_URL,
        "Cookie": cookie,
    }

    try:
        response = curl_cffi.post(
            url,
            data=b"",
            headers=headers,
            timeout=TIMEOUT_SECONDS,
            impersonate="chrome",
        )
        data = parse_response_body(response.content)
    except Exception as exc:
        return False, f"请求异常: {exc}", {}

    if response.status_code >= 400:
        msg = data.get("message") or f"HTTP {response.status_code}"
        return False, str(msg), data

    message = str(data.get("message") or "")
    success = bool(data.get("success"))

    if success:
        gain = data.get("gain")
        current = data.get("current")
        if gain is not None and current is not None:
            message = f"签到成功，获得 {gain} 个鸡腿，当前 {current} 个鸡腿"
        elif not message:
            message = "签到成功"
        return True, message, data

    if "已完成签到" in message or "请勿重复操作" in message:
        return True, message, data

    return False, message or f"签到失败: {data}", data


def notify(title: str, content: str, only_on_failure: bool = False) -> None:
    if only_on_failure and not env_bool("NODESEEK_NOTIFY_ON_FAILURE", True):
        return

    if not env_bool("NODESEEK_NOTIFY", False) and not only_on_failure:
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
        msg = "未找到 Cookie，请在青龙环境变量中设置 NODESEEK_COOKIE"
        print(msg)
        notify("NodeSeek 签到失败", msg, only_on_failure=True)
        return 1

    random_attendance = env_bool("NODESEEK_ATTENDANCE_RANDOM", False)
    print(f"共发现 {len(cookies)} 个账号")
    print(f"鸡腿模式: {'随机鸡腿' if random_attendance else '固定签到'}")

    sleep_random_delay()

    lines: List[str] = []
    failed = 0
    for index, cookie in enumerate(cookies, start=1):
        account = f"账号{index}"
        print(f"\n==== {account} 开始签到 ====")
        ok, message, _ = sign(cookie, random_attendance)
        status = "成功" if ok else "失败"
        print(f"{account} {status}: {message}")
        lines.append(f"{account}: {status} - {message}")
        if not ok:
            failed += 1
        if index < len(cookies):
            time.sleep(random.randint(3, 8))

    summary = "\n".join(lines)
    print("\n==== NodeSeek 签到汇总 ====")
    print(summary)

    if failed:
        notify("NodeSeek 签到失败", summary, only_on_failure=True)
        return 1

    notify("NodeSeek 签到完成", summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
