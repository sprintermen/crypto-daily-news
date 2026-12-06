import os
import xml.etree.ElementTree as ET
from datetime import datetime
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

# Тикеры Yahoo Finance: индексы, драгметаллы, перспективные бумаги и бумаги повышенного риска
MARKET_ASSETS = [
    ("^GSPC", "S&P 500 (индекс США)"),
    ("^IXIC", "NASDAQ Composite"),
    ("GC=F", "Золото (Gold Futures)"),
    ("SI=F", "Серебро (Silver Futures)"),
    ("NVDA", "NVIDIA (перспективная / ИИ)"),
    ("MSFT", "Microsoft (перспективная / облака)"),
    ("TSLA", "Tesla (волатильная / зона риска)"),
    ("BA", "Boeing (зона риска / долг и производство)"),
]

CRYPTO_RSS = [
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
]

STOCK_RSS = [
    ("CNBC Markets", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
]


def get_top5_prices() -> str:
    ids = ",".join(coin_id for coin_id, _ in TOP_COINS)
    url = "https://api.coingecko.com/api/v3/simple/price"
    params = {
        "ids": ids,
        "vs_currencies": "usd",
        "include_24hr_change": "true",
    }
    resp = requests.get(url, params=params, headers={"Accept": "application/json"}, timeout=20)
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


def get_yahoo_quote(symbol: str) -> str:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"interval": "1d", "range": "5d"}
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    result = data.get("chart", {}).get("result", [])
    if not result:
        return "нет данных"

    meta = result[0].get("meta", {})
    price = meta.get("regularMarketPrice")
    prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")

    if price is None:
        return "нет данных"

    if prev_close and prev_close != 0:
        pct = ((price - prev_close) / prev_close) * 100
        return f"${price:,.2f} ({pct:+.2f}%)"
    return f"${price:,.2f}"


def get_markets_and_metals() -> str:
    lines = []
    for symbol, label in MARKET_ASSETS:
        try:
            quote = get_yahoo_quote(symbol)
            lines.append(f"- {label} [{symbol}]: {quote}")
        except Exception:
            lines.append(f"- {label} [{symbol}]: временно недоступно")
    return "\n".join(lines)


def fetch_rss_list(feeds: list, limit_per_feed: int = 4) -> str:
    collected = []
    headers = {"User-Agent": "Mozilla/5.0 CryptoMarketDigestBot/1.0"}

    for source_name, feed_url in feeds:
        try:
            r = requests.get(feed_url, headers=headers, timeout=15)
            r.raise_for_status()
            root = ET.fromstring(r.content)
            items = root.findall(".//item")[:limit_per_feed]
            for item in items:
                title = (item.findtext("title") or "").strip()
                pub_date = (item.findtext("pubDate") or "").strip()
                if title:
                    collected.append(f"[{source_name}] {title} ({pub_date or 'свежее'})")
        except Exception as exc:
            collected.append(f"[{source_name}] Ошибка ленты: {exc}")

    return "\n".join(collected) if collected else "Свежих заголовков не получено."


def ask_gemini(
    crypto_prices: str,
    market_prices: str,
    crypto_news: str,
    stock_news: str,
    berlin_now_str: str,
    is_morning_7: bool,
) -> str:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Не задан секрет GEMINI_API_KEY")

    snapshot_note = (
        "Утренний срез на 07:00 по Берлину (Europe/Berlin)."
        if is_morning_7
        else f"Срез на {berlin_now_str} (основной ориентир расписания — 07:00 Europe/Berlin)."
    )

    prompt = f"""
Ты профессиональный мультирыночный финансовый аналитик. Составь ОДНО цельное, структурированное и понятное для обычного читателя сообщение на русском языке для Telegram.
Не используй символы Markdown (*, _, `), пиши чистым текстом с эмодзи и короткими абзацами, чтобы Telegram не ломал форматирование.
Не давай индивидуальных инвестиционных рекомендаций и гарантий доходности — давай объективный аналитический разбор.

Время среза: {snapshot_note}

1. ДАННЫЕ ПО КРИПТОВАЛЮТАМ (ТОП-5):
{crypto_prices}

2. ДАННЫЕ ПО ФОНДОВОМУ РЫНКУ, МЕТАЛЛАМ И АКЦИЯМ:
{market_prices}

3. СВЕЖИЕ КРИПТО-НОВОСТИ (за вчера и сейчас):
{crypto_news}

4. СВЕЖИЕ НОВОСТИ ФОНДОВОГО РЫНКА И МАКРОЭКОНОМИКИ:
{stock_news}

Сформируй отчёт строго из 5 компактных блоков в одном сообщении:

БЛОК 1. КРИПТОРЫНОК (ТОП-5 на {berlin_now_str}):
Выведи цены и изменение за 24ч по 5 монетам.

БЛОК 2. ФОНДОВЫЙ РЫНОК, ЗОЛОТО И СЕРЕБРО:
Выведи значения S&P 500, NASDAQ, цены на золото и серебро, а также кратко опиши общую ситуацию на фондовом рынке и главные фондовые новости.

БЛОК 3. ПЕРСПЕКТИВНЫЕ БУМАГИ И БУМАГИ В ЗОНЕ РИСКА:
Разбери котировки и кратко поясни:
- Почему выделенные перспективные бумаги (например, лидеры ИИ/облачного сектора) сейчас интересны рынку и какие у них драйверы;
- Какие риски сейчас давят на бумаги в зоне риска (волатильность, долговая нагрузка, регуляторы или слабый спрос).
Можешь также упомянуть 1–2 актуальные бумаги из сегодняшних новостей, если в ленте есть важные отчёты или события.

БЛОК 4. ГЛАВНЫЕ НОВОСТИ КРИПТОИНДУСТРИИ (вчера и сегодня):
Сжато перескажи 3–4 ключевых события без воды.

БЛОК 5. ВЫВОДЫ АНАЛИТИКА ПО НАПРАВЛЕНИЯМ:
По каждому ключевому событию и рынку (крипта, золото/серебро, акции) напиши короткий вывод: суть, характер фактора (позитив/негатив/нейтрально) и за чем следить дальше.
""".strip()

    models = ["gemini-3.5-flash-lite", "gemini-2.5-flash"]
    payload = {"contents": [{"parts": [{"text": prompt}]}]}

    last_error = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        resp = requests.post(
            url,
            params={"key": api_key},
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=50,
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

    crypto_prices = get_top5_prices()
    market_prices = get_markets_and_metals()
    crypto_news = fetch_rss_list(CRYPTO_RSS, limit_per_feed=4)
    stock_news = fetch_rss_list(STOCK_RSS, limit_per_feed=4)

    report_text = ask_gemini(
        crypto_prices=crypto_prices,
        market_prices=market_prices,
        crypto_news=crypto_news,
        stock_news=stock_news,
        berlin_now_str=berlin_now_str,
        is_morning_7=is_morning_7,
    )
    send_telegram_message(report_text)
    print("Мультирыночный дайджест успешно отправлен в Telegram.")


if __name__ == "__main__":
    main()
