#!/usr/bin/env python3
"""COXNEWS Global News Bot — RSS collection and Telegram delivery."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
SOURCES_FILE = ROOT / "sources.json"
STATE_FILE = ROOT / "state.json"
KST = timezone.utc  # Timestamps are converted to Asia/Seoul for display below.
TELEGRAM_API = "https://api.telegram.org"

KEYWORDS = {
    "AI·소프트웨어": [
        "artificial intelligence", "generative ai", "openai", "google ai", "anthropic",
        "large language model", "llm", "chatgpt", "copilot", "ai model", "software"
    ],
    "반도체·하드웨어": [
        "semiconductor", "chip", "nvidia", "samsung electronics", "sk hynix",
        "intel", "tsmc", "memory", "hbm", "foundry", "dram", "nand"
    ],
    "통신·네트워크": [
        "telecom", "telecommunications", "5g", "6g", "wireless", "network",
        "通信", "mobile operator", "spectrum"
    ],
    "보안": [
        "cybersecurity", "cyber security", "data breach", "ransomware", "hacking",
        "vulnerability", "zero-day", "privacy", "infosec"
    ],
    "글로벌 경제·증시": [
        "stock", "shares", "nasdaq", "nyse", "wall street", "earnings",
        "federal reserve", "inflation", "tariff", "economy", "market"
    ],
    "방송·OTT·콘텐츠": [
        "streaming", "netflix", "disney+", "youtube", "ott", "media", "content",
        "film", "television", "broadcast"
    ],
    "산업·재계": [
        "merger", "acquisition", "ceo", "company", "business", "manufacturing",
        "supply chain", "investment", "automotive", "tesla"
    ],
}

CATEGORY_ORDER = list(KEYWORDS.keys())
MAX_ITEMS = int(os.getenv("MAX_ITEMS", "15"))
LOOKBACK_HOURS = int(os.getenv("LOOKBACK_HOURS", "30"))
REQUEST_TIMEOUT = 20
HEADERS = {"User-Agent": "COXNEWS-GlobalBot/1.0 (+https://github.com)"}


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def clean_html(value: str) -> str:
    if not value:
        return ""
    soup = BeautifulSoup(value, "html.parser")
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_date(entry: Any) -> datetime:
    for key in ("published", "updated", "created"):
        raw = getattr(entry, key, None)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                pass
    for key in ("published_parsed", "updated_parsed"):
        value = getattr(entry, key, None)
        if value:
            return datetime.fromtimestamp(time.mktime(value), tz=timezone.utc)
    return datetime.now(timezone.utc)


def canonical_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    # Strip common tracking query strings while retaining article-identifying paths.
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")


def category_for(text: str) -> str:
    low = text.lower()
    for category, words in KEYWORDS.items():
        if any(word in low for word in words):
            return category
    return "산업·재계"


def importance_for(text: str) -> int:
    low = text.lower()
    score = 0
    high_signal = [
        "breaking", "exclusive", "record", "billion", "million", "launch",
        "acquire", "acquisition", "ban", "lawsuit", "breach", "outage",
        "earnings", "regulator", "investigation", "deal", "resign"
    ]
    priority_entities = [
        "nvidia", "samsung", "sk hynix", "apple", "microsoft", "google",
        "openai", "meta", "amazon", "tesla", "tsmc", "intel"
    ]
    score += sum(2 for word in high_signal if word in low)
    score += sum(2 for word in priority_entities if word in low)
    return min(score, 10)


def translate_to_korean(text: str) -> str:
    """Best-effort translation using Google's public web translation endpoint.
    This is not an official API and may be rate-limited or changed.
    Original text is retained if translation fails.
    """
    text = (text or "").strip()
    if not text:
        return ""
    try:
        response = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": text[:4500]},
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()
        translated = "".join(part[0] for part in data[0] if part and part[0])
        return translated.strip() or text
    except Exception:
        return text


def fetch_feed(source: dict) -> list[dict]:
    url = source["url"]
    try:
        response = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        parsed = feedparser.parse(response.content)
        if parsed.bozo and not parsed.entries:
            print(f"[WARN] RSS parse failed: {source['name']}: {parsed.bozo_exception}")
            return []
    except Exception as exc:
        print(f"[WARN] Could not fetch {source['name']}: {exc}")
        return []

    items = []
    for entry in parsed.entries[:40]:
        title = clean_html(getattr(entry, "title", ""))
        link = getattr(entry, "link", "")
        if not title or not link:
            continue
        summary = clean_html(getattr(entry, "summary", "") or getattr(entry, "description", ""))
        published = parse_date(entry)
        age_hours = (datetime.now(timezone.utc) - published).total_seconds() / 3600
        if age_hours > LOOKBACK_HOURS or age_hours < -2:
            continue
        text = f"{title}. {summary}"
        items.append({
            "source": source["name"],
            "title": title,
            "summary": summary[:1200],
            "url": link,
            "key": hashlib.sha256(canonical_url(link).encode()).hexdigest(),
            "published": published.isoformat(),
            "category": category_for(text),
            "score": importance_for(text),
        })
    return items


def get_news() -> list[dict]:
    sources = load_json(SOURCES_FILE, [])
    all_items: list[dict] = []
    for source in sources:
        if source.get("enabled", True):
            all_items.extend(fetch_feed(source))

    # Deduplicate by normalized URL and near-identical title.
    seen_urls, seen_titles = set(), set()
    unique = []
    for item in sorted(all_items, key=lambda x: (x["score"], x["published"]), reverse=True):
        title_key = re.sub(r"[^a-z0-9가-힣]", "", item["title"].lower())
        if item["key"] in seen_urls or (title_key and title_key in seen_titles):
            continue
        seen_urls.add(item["key"])
        seen_titles.add(title_key)
        unique.append(item)

    unique.sort(key=lambda x: (x["score"], x["published"]), reverse=True)
    return unique[:MAX_ITEMS]


def load_state() -> dict:
    return load_json(STATE_FILE, {"sent": {}, "telegram_offset": 0})


def prune_state(state: dict) -> dict:
    cutoff = datetime.now(timezone.utc).timestamp() - 14 * 86400
    state["sent"] = {
        key: value for key, value in state.get("sent", {}).items()
        if value.get("sent_at", 0) >= cutoff
    }
    return state


def telegram_send(text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    response = requests.post(
        f"{TELEGRAM_API}/bot{token}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")


def format_item(item: dict, index: int) -> str:
    published = datetime.fromisoformat(item["published"]).astimezone(
        __import__("zoneinfo").ZoneInfo("Asia/Seoul")
    )
    title_ko = translate_to_korean(item["title"])
    summary_ko = translate_to_korean(item.get("summary", "")[:900])
    title_ko = html.escape(title_ko)
    summary_ko = html.escape(summary_ko)
    category = html.escape(item["category"])
    source = html.escape(item["source"])
    url = html.escape(item["url"], quote=True)
    importance = "상" if item["score"] >= 4 else ("중" if item["score"] >= 1 else "일반")
    lines = [
        f"<b>{index}. [{category}] {title_ko}</b>",
        f"<i>{source} · {published:%m-%d %H:%M} KST · 중요도 {importance}</i>",
    ]
    if summary_ko and summary_ko != title_ko:
        lines.append(summary_ko[:1100])
    lines.append(f'<a href="{url}">원문 기사 보기</a>')
    return "\n".join(lines)


def deliver_news(mode: str) -> int:
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"):
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID secrets are required.")

    state = prune_state(load_state())
    items = get_news()
    fresh = [item for item in items if item["key"] not in state["sent"]]
    if not fresh:
        telegram_send("🌐 <b>COXNEWS GLOBAL NEWS</b>\n새로 전달할 주요 외신 뉴스가 없습니다.")
        save_json(STATE_FILE, state)
        return 0

    heading = {
        "morning": "🌅 밤사이 글로벌 주요 뉴스",
        "evening": "🌆 글로벌 주요 뉴스",
        "now": "⚡ 최신 외신 뉴스 수동 수집",
    }.get(mode, "🌐 글로벌 주요 뉴스")
    now_kst = datetime.now(__import__("zoneinfo").ZoneInfo("Asia/Seoul"))
    telegram_send(
        f"<b>COXNEWS GLOBAL NEWS</b>\n{heading}\n"
        f"<i>{now_kst:%Y-%m-%d %H:%M} KST · 신규 {len(fresh)}건</i>"
    )

    sent_count = 0
    for start in range(0, len(fresh), 5):
        batch = fresh[start:start + 5]
        body = "\n\n".join(format_item(item, start + i + 1) for i, item in enumerate(batch))
        # Telegram sendMessage limit is 4096 characters; batches are kept small.
        telegram_send(body[:3900])
        for item in batch:
            state["sent"][item["key"]] = {"sent_at": time.time(), "title": item["title"]}
            sent_count += 1
        time.sleep(0.4)

    save_json(STATE_FILE, state)
    return sent_count


def poll_commands() -> None:
    """Poll Telegram updates; intended to run as a 5-minute GitHub Actions job."""
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    if not os.getenv("TELEGRAM_CHAT_ID"):
        raise RuntimeError("TELEGRAM_CHAT_ID secret is required.")
    state = load_state()
    offset = int(state.get("telegram_offset", 0))
    response = requests.get(
        f"{TELEGRAM_API}/bot{token}/getUpdates",
        params={"offset": offset, "timeout": 5, "allowed_updates": json.dumps(["message"])},
        timeout=15,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram getUpdates error: {payload}")

    changed = False
    for update in payload.get("result", []):
        state["telegram_offset"] = max(state.get("telegram_offset", 0), update["update_id"] + 1)
        message = update.get("message", {})
        chat = message.get("chat", {})
        text = (message.get("text") or "").strip().split("@")[0]
        allowed_chat = str(os.environ["TELEGRAM_CHAT_ID"])
        if str(chat.get("id")) != allowed_chat:
            changed = True
            continue
        if text == "/now":
            telegram_send("⏳ 최신 외신을 수집하고 있습니다. 다음 실행에서 결과를 전달합니다.")
            # Mark this update consumed. The workflow launches the collection in this same run.
            deliver_news("now")
        elif text in ("/start", "/help"):
            telegram_send(
                "🌐 <b>COXNEWS GLOBAL NEWS</b>\n"
                "매일 08:00 / 20:00 KST 자동 발송\n"
                "/now - 최신 외신 즉시 수집\n"
                "/help - 사용 안내"
            )
        changed = True

    if changed:
        # deliver_news("now") may have updated the sent-history meanwhile.
        # Reload it before persisting the Telegram update offset so we do not
        # accidentally overwrite the newly recorded delivery history.
        latest_state = load_state()
        latest_state["telegram_offset"] = max(
            int(latest_state.get("telegram_offset", 0)),
            int(state.get("telegram_offset", 0)),
        )
        save_json(STATE_FILE, prune_state(latest_state))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["morning", "evening", "now", "poll"])
    args = parser.parse_args()
    if args.command == "poll":
        poll_commands()
    else:
        count = deliver_news(args.command)
        print(f"Delivered {count} news items.")


if __name__ == "__main__":
    main()
