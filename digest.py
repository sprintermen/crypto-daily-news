import os
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests

BERLIN_TZ = ZoneInfo("Europe/Berlin")

TOP_COINS = [
    ("bitcoin", "BTC"),
    ("ethereum", "ETH"),
    ("solana", "SOL"),
    ("binancecoin", "BNB"),
    ("ripple", "XRP"),
]

RSS_FEEDS = [
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Decrypt", "https://decrypt.co/feed"),
]


def get_top5_prices() -> str:
    ids = ",".join(coin_id for coin_id, _ in TOP_COINS)
    url = "https://api.coingecko.com/api/v3/simple/price"
    params = {
        "ids": ids,
        "vs_currencies": "usd",
        "include_24hr_change": "true",
    }
    headers = {"Accept": "application/json"}
    cg_key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if cg_key:
        headers["x-cg-demo-api-key"] = cg_key

    resp = requests.get(url, params=params, headers=headers, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    lines = []
    for coin_id, ticker in TOP_COINS:
        item = data.get(coin_id, {})
        price = item.get("usd")
        change_24h = item.get("usd_24h_change")
        if price is not None:
            chg_str = f"{change_24h:+.2f}%" if isinstance(change_24h, (int, float)) else "н/д"
            lines.append(f"- {ticker}: ${price:,.2f} (24ч: {chg_str})")
        else:
            lines.append(f"- {ticker}: нет данных")
    return "\n".join(lines)


def get_recent_news(limit_per_feed: int = 5) -> str:
    now_berlin = datetime.now(BERLIN_TZ)
    cutoff = now_berlin - timedelta(hours=36)
    collected = []

    headers = {"User-Agent": "Mozilla/5.0 CryptoDigestBot/1.0"}

    for source_name, feed_url in RSS_FEEDS:
        try:
            r = requests.get(feed_url, headers=headers, timeout=15)
            r.raise_for_status()
            root = ET.fromstring(r.content)
            items = root.findall(".//item")[:limit_per_feed]
            for item in items:
                title = (item.findtext("title") or "").strip()
                pub_date = (item.findtext("pubDate") or "").strip()
                link = (item.findtext("link") or "").strip()
                if title:
                    collected.append(
                        f"[{source_name}] {title} | Дата: {pub_date or 'не указана'} | {link}"
                    )
        except Exception as exc:
            collected.append(f"[{source_name}] Ошибка чтения ленты: {exc}")

    if not collected:
        return "Новостей из RSS-лент не получено."
    return "\n".join(collected[:18])


def ask_gemini(prices_text: str, news_text: str, berlin_now_str: str, is_morning_7: bool) -> str:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Не задан секрет GEMINI_API_KEY")

    snapshot_note = (
        "Это утренний срез ровно на 07:00 по Берлину (Europe/Berlin)."
        if is_morning_7
        else f"Текущее время по Берлину: {berlin_now_str}. Обязательно укажи, что срез на 07:00 по Берлину фиксируется в утреннем окне 07:00 Europe/Berlin, а сейчас выведены актуальные данные на момент запуска."
    )

    prompt = f"""
Ты опытный крипто-аналитик. На основе данных ниже составь ОДНО цельное, понятное для обычного читателя сообщение на русском языке для отправки в Telegram.
Не используй сложную разметку Markdown с символами *, _, ` — пиши чистым текстом с эмодзи и короткими абзацами, чтобы Telegram отобразил всё без ошибок.

Контекст времени: {snapshot_note}

Данные по топ-5 криптовалютам:
{prices_text}

Сырые новости и заголовки (за вчерашний день и актуальные на текущее время):
{news_text}

Обязательная структура ответа (ровно 3 блока в одном сообщении):
1. ЦЕНЫ ТОП-5 КРИПТОВАЛЮТ (срез на 07:00 по Берлину):
Выведи 5 монет, текущую цену, изменение за 24ч и краткую пометку по времени среза (07:00 Europe/Berlin).

2. СВОДКА НОВОСТЕЙ (вчерашний день и на текущее время):
Сожми главные события без воды простым языком: что было вчера и что актуально сейчас.

3. ВЫВОДЫ АНАЛИТИКА ПО КАЖДОМУ НАПРАВЛЕНИЮ / НОВОСТИ:
По каждой ключевой новости или направлению напиши короткий вывод аналитика: в чём смысл, какой фактор (позитивный, негативный, нейтральный) и на что смотреть дальше. Без финансовых гарантий и призывов к действию.
""".strip()

    models = ["gemini-2.5-flash", "gemini-2.0-flash-lite"]
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
    }

    last_error = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        resp = requests.post(
            url,
            params={"key": api_key},
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=45,
        )
        if resp.status_code == 200:
            body = resp.json()
            candidates = body.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts).strip()
                if text:
                    return text
        last_error = f"Модель {model}: HTTP {resp.status_code} — {resp.text[:300]}"

    raise RuntimeError(f"Не удалось получить ответ от Gemini API. {last_error}")


def send_telegram_message(text: str) -> None:
    token = os.environ.get("TG_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TG_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("Не заданы секреты TG_BOT_TOKEN или TG_CHAT_ID")

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    # Лимит сообщения в Telegram — 4096 символов; при необходимости разбиваем на части
    chunk_size = 3900
    for i in range(0, len(text), chunk_size):
        part = text[i : i + chunk_size]
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": part},
            headers={"Content-Type": "application/json"},
            timeout=20,
        )
        resp.raise_for_status()


def main() -> None:
    now_berlin = datetime.now(BERLIN_TZ)
    berlin_now_str = now_berlin.strftime("%d.%m.%Y %H:%M (%Z)")
    is_morning_7 = (now_berlin.hour == 7 and now_berlin.minute < 20)

    prices_text = get_top5_prices()
    news_text = get_recent_news()
    report_text = ask_gemini(prices_text, news_text, berlin_now_str, is_morning_7)
    send_telegram_message(report_text)
    print("Отчёт успешно сформирован и отправлен в Telegram.")


if __name__ == "__main__":
    main()
