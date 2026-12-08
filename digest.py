import json
import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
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

MARKET_ASSETS = [
    ("GC=F", "Золото (Gold)"),
    ("SI=F", "Серебро (Silver)"),
    ("^GSPC", "S&P 500"),
    ("^IXIC", "NASDAQ"),
    ("NVDA", "NVIDIA"),
    ("MSFT", "Microsoft"),
    ("TSLA", "Tesla"),
    ("BA", "Boeing"),
]

CRYPTO_RSS = [
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
]

STOCK_RSS = [
    ("CNBC Markets", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
]


def _format_ts(ts_sec: float, include_time: bool = True) -> str:
    fmt = "%d.%m %H:%M" if include_time else "%d.%m.%Y"
    return datetime.fromtimestamp(ts_sec, tz=BERLIN_TZ).strftime(fmt)


def _downsample(points: list, max_points: int = 80) -> list:
    if len(points) <= max_points:
        return points
    step = max(1, len(points) // max_points)
    sampled = points[::step]
    if sampled[-1] != points[-1]:
        sampled.append(points[-1])
    return sampled


def _fetch_coingecko_range(coin_id: str, days_param: str, include_time: bool, max_pts: int = 80) -> list:
    resp = requests.get(
        f"https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart",
        params={"vs_currency": "usd", "days": days_param},
        headers={"Accept": "application/json"},
        timeout=20,
    )
    resp.raise_for_status()
    prices_raw = resp.json().get("prices", [])
    points = [
        {"label": _format_ts(ts_ms / 1000, include_time=include_time), "value": round(float(val), 2)}
        for ts_ms, val in prices_raw
    ]
    return _downsample(points, max_points=max_pts)


def _fetch_yahoo_range(symbol: str, range_param: str, interval_param: str, include_time: bool, max_pts: int = 80) -> list:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"interval": interval_param, "range": range_param}
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    result = data.get("chart", {}).get("result", [])
    if not result:
        return []

    entry = result[0]
    timestamps = entry.get("timestamp") or []
    closes = (entry.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    points = []
    for ts, close_val in zip(timestamps, closes):
        if ts is not None and close_val is not None:
            points.append({
                "label": _format_ts(ts, include_time=include_time),
                "value": round(float(close_val), 2),
            })
    return _downsample(points, max_points=max_pts)


CMC_SYMBOLS = {
    "bitcoin": "BTC",
    "ethereum": "ETH",
    "solana": "SOL",
    "binancecoin": "BNB",
    "ripple": "XRP",
}

def fetch_cmc_snapshot(symbols):
    """Срез актуальных цен и изменений с CoinMarketCap (Basic API или Keyless)."""
    api_key = os.getenv("CMC_API_KEY", "").strip()
    symbol_str = ",".join(symbols)
    try:
        if api_key:
            url = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest"
            headers = {"X-CMC_PRO_API_KEY": api_key, "Accept": "application/json"}
        else:
            url = "https://pro-api.coinmarketcap.com/public-api/v1/cryptocurrency/quotes/latest"
            headers = {"Accept": "application/json"}

        resp = requests.get(
            url,
            params={"symbol": symbol_str, "convert": "USD"},
            headers=headers,
            timeout=20,
        )
        if resp.status_code != 200:
            return {}
        raw = resp.json().get("data", {})
        result = {}
        for sym in symbols:
            item = raw.get(sym)
            if isinstance(item, list) and item:
                item = item[0]
            if not isinstance(item, dict):
                continue
            quote = item.get("quote", {}).get("USD", {})
            if quote.get("price") is not None:
                result[sym] = {
                    "price": float(quote["price"]),
                    "change_1h": float(quote.get("percent_change_1h") or 0.0),
                    "change_24h": float(quote.get("percent_change_24h") or 0.0),
                    "change_7d": float(quote.get("percent_change_7d") or 0.0),
                    "market_cap": float(quote.get("market_cap") or 0.0),
                }
        return result
    except Exception:
        return {}


def _fetch_binance_klines(symbol, interval, limit, label_fmt):
    """Резервный источник графиков для монет, если CoinGecko отдал 429."""
    pair = f"{symbol}USDT"
    try:
        resp = requests.get(
            "https://api.binance.com/api/v3/klines",
            params={"symbol": pair, "interval": interval, "limit": limit},
            timeout=20,
        )
        if resp.status_code != 200:
            return []
        rows = resp.json()
        points = []
        for row in rows:
            ts_sec = row[0] / 1000.0
            close_price = float(row[4])
            dt = datetime.fromtimestamp(ts_sec, tz=BERLIN_TZ)
            points.append({"label": dt.strftime(label_fmt), "value": round(close_price, 4)})
        return points
    except Exception:
        return []


CMC_SYMBOLS = {
    "bitcoin": "BTC",
    "ethereum": "ETH",
    "solana": "SOL",
    "binancecoin": "BNB",
    "ripple": "XRP",
}


def fetch_cmc_snapshot(symbols):
    """Срез актуальных цен и изменений с CoinMarketCap (Basic API или Keyless)."""
    api_key = os.getenv("CMC_API_KEY", "").strip()
    symbol_str = ",".join(symbols)
    try:
        if api_key:
            url = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest"
            headers = {"X-CMC_PRO_API_KEY": api_key, "Accept": "application/json"}
        else:
            url = "https://pro-api.coinmarketcap.com/public-api/v1/cryptocurrency/quotes/latest"
            headers = {"Accept": "application/json"}

        resp = requests.get(
            url,
            params={"symbol": symbol_str, "convert": "USD"},
            headers=headers,
            timeout=20,
        )
        if resp.status_code != 200:
            return {}
        raw = resp.json().get("data", {})
        result = {}
        for sym in symbols:
            item = raw.get(sym)
            if isinstance(item, list) and item:
                item = item[0]
            if not isinstance(item, dict):
                continue
            quote = item.get("quote", {}).get("USD", {})
            if quote.get("price") is not None:
                result[sym] = {
                    "price": float(quote["price"]),
                    "change_1h": float(quote.get("percent_change_1h") or 0.0),
                    "change_24h": float(quote.get("percent_change_24h") or 0.0),
                    "change_7d": float(quote.get("percent_change_7d") or 0.0),
                    "market_cap": float(quote.get("market_cap") or 0.0),
                }
        return result
    except Exception:
        return {}


def _fetch_cc_series(fsym, mode, limit, label_fmt):
    """Загружает исторические точки с CryptoCompare (mode: 'hour' или 'day')."""
    endpoint = "histohour" if mode == "hour" else "histoday"
    url = f"https://min-api.cryptocompare.com/data/v2/{endpoint}"
    try:
        resp = requests.get(
            url,
            params={"fsym": fsym, "tsym": "USD", "limit": limit},
            headers={"Accept": "application/json"},
            timeout=20,
        )
        if resp.status_code != 200:
            return []
        payload = resp.json()
        rows = payload.get("Data", {}).get("Data", [])
        points = []
        for row in rows:
            ts_sec = row.get("time")
            close_price = row.get("close")
            if ts_sec is None or close_price is None:
                continue
            dt = datetime.fromtimestamp(ts_sec, tz=BERLIN_TZ)
            points.append({"label": dt.strftime(label_fmt), "value": round(float(close_price), 4)})
        return points
    except Exception:
        return []


def _fetch_cg_market_chart(cg_id, days, label_fmt, max_points=60):
    """Резервный источник графиков через CoinGecko /market_chart."""
    try:
        resp = requests.get(
            f"https://api.coingecko.com/api/v3/coins/{cg_id}/market_chart",
            params={"vs_currency": "usd", "days": str(days)},
            headers={"Accept": "application/json"},
            timeout=25,
        )
        if resp.status_code != 200:
            return []
        prices = resp.json().get("prices", [])
        if not prices:
            return []
        if len(prices) > max_points:
            step = max(1, len(prices) // max_points)
            prices = prices[::step]
        points = []
        for ts_ms, val in prices:
            dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=BERLIN_TZ)
            points.append({"label": dt.strftime(label_fmt), "value": round(float(val), 4)})
        return points
    except Exception:
        return []


CMC_SYMBOLS = {
    "bitcoin": "BTC",
    "ethereum": "ETH",
    "solana": "SOL",
    "binancecoin": "BNB",
    "ripple": "XRP",
}


def fetch_cmc_snapshot(symbols: list[str]) -> dict:
    api_key = os.getenv("CMC_API_KEY", "").strip()
    if not api_key:
        return {}
    try:
        resp = requests.get(
            "https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest",
            params={"symbol": ",".join(symbols), "convert": "USD"},
            headers={"X-CMC_PRO_API_KEY": api_key, "Accept": "application/json"},
            timeout=20,
        )
        if resp.status_code != 200:
            return {}
        raw = resp.json().get("data", {})
        out = {}
        for sym in symbols:
            item = raw.get(sym)
            if isinstance(item, list) and item:
                item = item[0]
            if not isinstance(item, dict):
                continue
            q = item.get("quote", {}).get("USD", {})
            if q.get("price") is not None:
                out[sym] = {
                    "price": float(q["price"]),
                    "change_1h": float(q.get("percent_change_1h") or 0.0),
                    "change_24h": float(q.get("percent_change_24h") or 0.0),
                    "change_7d": float(q.get("percent_change_7d") or 0.0),
                    "market_cap": float(q.get("market_cap") or 0.0),
                }
        return out
    except Exception:
        return {}


def _cc_history(fsym: str, mode: str, limit: int, label_fmt: str) -> list[dict]:
    endpoint = "histohour" if mode == "hour" else "histoday"
    try:
        resp = requests.get(
            f"https://min-api.cryptocompare.com/data/v2/{endpoint}",
            params={"fsym": fsym, "tsym": "USD", "limit": limit},
            headers={"Accept": "application/json"},
            timeout=20,
        )
        if resp.status_code != 200:
            return []
        rows = resp.json().get("Data", {}).get("Data", [])
        pts = []
        for r in rows:
            ts = r.get("time")
            close_p = r.get("close")
            if ts is None or close_p is None:
                continue
            dt = datetime.fromtimestamp(ts, tz=BERLIN_TZ)
            pts.append({"label": dt.strftime(label_fmt), "value": round(float(close_p), 4)})
        return pts
    except Exception:
        return []


def _cg_history(cg_id: str, days: int, label_fmt: str, max_points: int = 48) -> list[dict]:
    try:
        resp = requests.get(
            f"https://api.coingecko.com/api/v3/coins/{cg_id}/market_chart",
            params={"vs_currency": "usd", "days": str(days)},
            headers={"Accept": "application/json"},
            timeout=25,
        )
        if resp.status_code != 200:
            return []
        prices = resp.json().get("prices", [])
        if not prices:
            return []
        if len(prices) > max_points:
            step = max(1, len(prices) // max_points)
            prices = prices[::step]
        pts = []
        for ts_ms, val in prices:
            dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=BERLIN_TZ)
            pts.append({"label": dt.strftime(label_fmt), "value": round(float(val), 4)})
        return pts
    except Exception:
        return []


def get_crypto_data() -> tuple[str, dict]:
    symbols = list(CMC_SYMBOLS.values())
    cmc_snap = fetch_cmc_snapshot(symbols)

    cg_simple = {}
    if len(cmc_snap) < len(symbols):
        try:
            r = requests.get(
                "https://api.coingecko.com/api/v3/simple/price",
                params={
                    "ids": ",".join(CMC_SYMBOLS.keys()),
                    "vs_currencies": "usd",
                    "include_24hr_change": "true",
                    "include_market_cap": "true",
                },
                timeout=20,
            )
            if r.status_code == 200:
                cg_simple = r.json()
        except Exception:
            pass

    lines = []
    chart_series = {}

    for cg_id, sym in CMC_SYMBOLS.items():
        if sym in cmc_snap:
            price = cmc_snap[sym]["price"]
            ch24 = cmc_snap[sym]["change_24h"]
            src_label = "CoinMarketCap"
        else:
            info = cg_simple.get(cg_id, {})
            price = float(info.get("usd") or 0.0)
            ch24 = float(info.get("usd_24h_change") or 0.0)
            src_label = "CoinGecko"

        lines.append(f"- {sym}: ${price:,.2f} ({ch24:+.2f}% за 24ч) [{src_label}]")

        h_24 = _cc_history(sym, "hour", 24, "%H:%M")
        h_7d = _cc_history(sym, "hour", 168, "%d.%m %H:%M")
        d_1m = _cc_history(sym, "day", 30, "%d.%m")
        d_1y = _cc_history(sym, "day", 365, "%d.%m.%Y")
        d_5y = _cc_history(sym, "day", 1825, "%m.%Y")

        tf_1h = h_24[-12:] if len(h_24) >= 12 else h_24
        tf_1d = h_24
        tf_7d = h_7d[::3] if h_7d else []
        tf_1m = d_1m
        tf_1y = d_1y[::7] if d_1y else []
        tf_5y = d_5y[::30] if d_5y else []

        chart_src = f"{src_label} + CryptoCompare"

        if not tf_1d and not tf_1m:
            time.sleep(2.5)
            tf_1d = _cg_history(cg_id, 1, "%H:%M", 36)
            tf_1h = tf_1d[-12:] if len(tf_1d) >= 12 else tf_1d
            time.sleep(2.5)
            tf_7d = _cg_history(cg_id, 7, "%d.%m %H:%M", 36)
            time.sleep(2.5)
            tf_1m = _cg_history(cg_id, 30, "%d.%m", 30)
            time.sleep(2.5)
            tf_1y = _cg_history(cg_id, 365, "%d.%m.%Y", 48)
            time.sleep(2.5)
            tf_5y = _cg_history(cg_id, 1825, "%m.%Y", 48)
            chart_src = f"{src_label} + CoinGecko"

        chart_series[sym] = {
            "title": f"{sym} / USD",
            "source": chart_src,
            "timeframes": {
                "1h": tf_1h,
                "1d": tf_1d,
                "7d": tf_7d,
                "1m": tf_1m,
                "1y": tf_1y,
                "5y": tf_5y,
            },
        }
        time.sleep(0.5)

    return "\n".join(lines), chart_series
def get_yahoo_asset(symbol: str, label: str) -> tuple[str, dict]:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"interval": "1d", "range": "5d"}
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    result = data.get("chart", {}).get("result", [])
    if not result:
        return f"- {label} [{symbol}]: нет данных", {
            "title": f"{label} [{symbol}]",
            "source": "Yahoo Finance",
            "timeframes": {"1h": [], "1d": [], "7d": [], "1m": [], "1y": [], "5y": []},
        }

    meta = result[0].get("meta", {})
    price = meta.get("regularMarketPrice")
    prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")

    if price is not None:
        if prev_close and prev_close != 0:
            pct = ((price - prev_close) / prev_close) * 100
            line = f"- {label} [{symbol}]: ${price:,.2f} ({pct:+.2f}%)"
        else:
            line = f"- {label} [{symbol}]: ${price:,.2f}"
    else:
        line = f"- {label} [{symbol}]: нет данных"

    timeframes = {"1h": [], "1d": [], "7d": [], "1m": [], "1y": [], "5y": []}
    try:
        pts_1d = _fetch_yahoo_range(symbol, "1d", "5m", include_time=True, max_pts=80)
        timeframes["1d"] = pts_1d
        timeframes["1h"] = pts_1d[-12:] if len(pts_1d) > 12 else pts_1d

        timeframes["7d"] = _fetch_yahoo_range(symbol, "7d", "1h", include_time=True, max_pts=80)

        pts_1y_full = _fetch_yahoo_range(symbol, "1y", "1d", include_time=False, max_pts=260)
        timeframes["1m"] = pts_1y_full[-22:] if len(pts_1y_full) > 22 else pts_1y_full
        timeframes["1y"] = _downsample(pts_1y_full, max_points=80)

        timeframes["5y"] = _fetch_yahoo_range(symbol, "5y", "1wk", include_time=False, max_pts=80)
    except Exception:
        pass

    return line, {
        "title": f"{label} [{symbol}]",
        "source": "Yahoo Finance",
        "timeframes": timeframes,
    }


def get_markets_and_metals() -> tuple[str, dict]:
    lines = []
    market_charts = {}
    for symbol, label in MARKET_ASSETS:
        try:
            line, series = get_yahoo_asset(symbol, label)
            lines.append(line)
            market_charts[symbol] = series
        except Exception:
            lines.append(f"- {label} [{symbol}]: временно недоступно")
            market_charts[symbol] = {
                "title": f"{label} [{symbol}]",
                "source": "Yahoo Finance",
                "timeframes": {"1h": [], "1d": [], "7d": [], "1m": [], "1y": [], "5y": []},
            }
    return "\n".join(lines), market_charts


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
Ты профессиональный мультирыночный финансовый аналитик. Составь ОДНО цельное, структурированное и понятное сообщение на русском языке.
Не используй символы Markdown (*, _, `), пиши чистым текстом с эмодзи и короткими абзацами.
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
БЛОК 1. КРИПТОРЫНОК (ТОП-5 на {berlin_now_str})
БЛОК 2. ФОНДОВЫЙ РЫНОК, ЗОЛОТО И СЕРЕБРО
БЛОК 3. ПЕРСПЕКТИВНЫЕ БУМАГИ И БУМАГИ В ЗОНЕ РИСКА
БЛОК 4. ГЛАВНЫЕ НОВОСТИ КРИПТОИНДУСТРИИ (вчера и сегодня)
БЛОК 5. ВЫВОДЫ АНАЛИТИКА ПО НАПРАВЛЕНИЯМ
""".strip()

    models = ["gemini-3.5-flash-lite","gemini-4-hydrogen"]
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


def save_site_data(
    berlin_now_str: str,
    report_text: str,
    crypto_prices_text: str,
    market_prices_text: str,
    crypto_charts: dict,
    market_charts: dict,
) -> None:
    payload = {
        "updated_at": berlin_now_str,
        "updated_utc": datetime.now(timezone.utc).isoformat(),
        "report": report_text,
        "crypto_summary": crypto_prices_text,
        "market_summary": market_prices_text,
        "charts": {
            "crypto": crypto_charts,
            "markets": market_charts,
        },
    }
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def main() -> None:
    now_berlin = datetime.now(BERLIN_TZ)
    berlin_now_str = now_berlin.strftime("%d.%m.%Y %H:%M (%Z)")
    is_morning_7 = (now_berlin.hour == 7 and now_berlin.minute < 25)

    crypto_prices, crypto_charts = get_crypto_data()
    market_prices, market_charts = get_markets_and_metals()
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
    save_site_data(
        berlin_now_str=berlin_now_str,
        report_text=report_text,
        crypto_prices_text=crypto_prices,
        market_prices_text=market_prices,
        crypto_charts=crypto_charts,
        market_charts=market_charts,
    )
    print("Отчёт отправлен в Telegram и data.json обновлён.")


if __name__ == "__main__":
    main()
