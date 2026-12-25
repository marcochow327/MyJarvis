"""網上搜尋與即時氣象遙測服務（無地域／本機限制，支援網頁詳情擷取）。"""

from __future__ import annotations

import concurrent.futures
import html
import re
from datetime import datetime
from typing import Any

import httpx

_GREETING_ONLY_RE = re.compile(
    r"^(?:你好|hi|hello|hey|多謝|唔該|thanks?|ok|好|收到|拜拜|bye|你係邊個|你叫咩名|測試|test)[!！。？?\s]*$",
    re.I,
)
_SEARCH_INTENT_RE = re.compile(
    r"(上網|搜尋|search|查|最新|今日|聽日|尋日|今年|新聞|天氣|溫度|温度|幾多度|幾度|落雨|股價|股票|匯率|"
    r"價錢|幾錢|比較|推薦|評價|攻略|餐廳|電影|賽果|時間|邊度|點去|點做|教學|詳情|介紹|邊個|咩係|點解|"
    r"detail|price|weather|news|stock|who|what|when|where|how)",
    re.I,
)
_WEATHER_RE = re.compile(
    r"(天氣|天气|溫度|温度|幾多度|几多度|幾度|几度|落雨|降雨|氣溫|气温|weather|forecast)",
    re.I,
)

_WMO_CANTONESE: dict[int, str] = {
    0: "晴朗",
    1: "大致天晴",
    2: "局部晴朗",
    3: "多雲",
    45: "有霧",
    48: "有霧",
    51: "毛毛雨",
    53: "毛毛雨",
    55: "毛毛雨",
    61: "微雨",
    63: "驟雨",
    65: "大雨",
    80: "幾陣驟雨",
    81: "驟雨",
    82: "狂風驟雨",
    95: "雷暴",
    96: "雷暴",
    99: "雷暴",
}


def is_weather_query(text: str) -> bool:
    return bool(_WEATHER_RE.search(text or ""))


def needs_web_search(text: str) -> bool:
    t = (text or "").strip()
    if not t or _GREETING_ONLY_RE.match(t):
        return False
    return bool(_SEARCH_INTENT_RE.search(t)) or len(t) >= 6


def resolve_followup_search_query(text: str, history: list[dict[str, Any]] | None = None) -> str:
    """Resolve short follow-up turns (e.g. '河內') using recent conversation context."""
    t = (text or "").strip()
    if not t or _GREETING_ONLY_RE.match(t) or is_weather_query(t) or len(t) > 16 or not history:
        return t
    prev_user = ""
    prev_assistant = ""
    for msg in reversed(history[-4:]):
        role = msg.get("role")
        content = str(msg.get("content") or "").strip()
        if not content:
            continue
        if role == "assistant" and not prev_assistant:
            prev_assistant = content
        elif role == "user" and not prev_user:
            prev_user = content
        if prev_user and prev_assistant:
            break
    if is_weather_query(prev_user) or is_weather_query(prev_assistant):
        return f"{t} {prev_user}".strip() if prev_user else f"{t} 天氣"
    if prev_user and needs_web_search(prev_user):
        return f"{prev_user} {t}".strip()
    return t


def search_web(query: str, max_results: int = 5) -> list[dict[str, str]]:
    from ddgs import DDGS

    results: list[dict[str, str]] = []
    with DDGS() as ddgs:
        try:
            items = list(ddgs.text(query, region="wt-wt", backend="duckduckgo,bing,yahoo", max_results=max_results))
        except Exception:
            items = list(ddgs.text(query, region="wt-wt", backend="duckduckgo", max_results=max_results))
        for item in items:
            results.append(
                {
                    "title": str(item.get("title", "")),
                    "href": str(item.get("href", "")),
                    "body": str(item.get("body", "")),
                }
            )
    return results


def _fetch_page_excerpt(url: str, max_chars: int = 1200) -> str:
    if not url.startswith(("http://", "https://")):
        return ""
    try:
        r = httpx.get(
            url,
            timeout=4.0,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        )
        if r.status_code != 200:
            return ""
        ctype = r.headers.get("content-type", "").lower()
        if "text/html" not in ctype and "text/plain" not in ctype:
            return ""
        raw = re.sub(r"<(script|style|noscript)[^>]*>[\s\S]*?</\1>", " ", r.text, flags=re.I)
        raw = re.sub(r"<[^>]+>", " ", raw)
        raw = html.unescape(raw)
        raw = re.sub(r"\s+", " ", raw).strip()
        return raw[:max_chars]
    except Exception:
        return ""


def search_web_detailed(query: str, max_results: int = 5, fetch_top_pages: int = 2) -> list[dict[str, str]]:
    results = search_web(query, max_results=max_results)
    if not results or fetch_top_pages <= 0:
        return results
    top = results[:fetch_top_pages]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futs = {pool.submit(_fetch_page_excerpt, item["href"]): item for item in top}
        for fut, item in futs.items():
            try:
                excerpt = fut.result(timeout=4.5)
                if excerpt:
                    item["detail"] = excerpt
            except Exception:
                pass
    return results


def format_search_context(results: list[dict[str, str]]) -> str:
    if not results:
        return ""
    lines = ["以下係剛才上網搵到嘅最新參考資料（請直接根據呢啲資料，以簡潔繁體中文／香港廣東話回答）："]
    for idx, r in enumerate(results, 1):
        block = f"{idx}. {r['title']}\n   摘要：{r['body']}\n   來源：{r['href']}"
        if r.get("detail"):
            block += f"\n   詳細內文：{r['detail']}"
        lines.append(block)
    return "\n".join(lines)


def _format_hk_hour(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str)
        h = dt.hour
        if h == 0:
            return "12 上午"
        if h < 12:
            return f"{h} 上午"
        if h == 12:
            return "12 下午"
        return f"{h - 12} 下午"
    except Exception:
        return iso_str[-5:]


def fetch_live_weather(query: str) -> tuple[str, dict[str, Any] | None]:
    """從 Open-Meteo 獲取即時氣溫、體感、濕度、降水機率及逐時預報。"""
    lat, lon, location = 22.3193, 114.1694, "香港"
    city_map = {
        "東京": (35.6762, 139.6503, "東京"),
        "台北": (25.0330, 121.5654, "台北"),
        "倫敦": (51.5072, -0.1276, "倫敦"),
        "紐約": (40.7128, -74.0060, "紐約"),
        "上海": (31.2304, 121.4737, "上海"),
        "北京": (39.9042, 116.4074, "北京"),
        "大阪": (34.6937, 135.5023, "大阪"),
        "首爾": (37.5665, 126.9780, "首爾"),
        "新加坡": (1.3521, 103.8198, "新加坡"),
        "澳門": (22.1987, 113.5439, "澳門"),
        "深圳": (22.5431, 114.0579, "深圳"),
        "廣州": (23.1291, 113.2644, "廣州"),
        "河內": (21.0285, 105.8542, "河內"),
        "胡志明市": (10.8231, 106.6297, "胡志明市"),
        "峴港": (16.0544, 108.2022, "峴港"),
        "越南": (21.0285, 105.8542, "越南（河內）"),
        "曼谷": (13.7563, 100.5018, "曼谷"),
        "清邁": (18.7883, 98.9853, "清邁"),
        "吉隆坡": (3.1390, 101.6869, "吉隆坡"),
        "悉尼": (-33.8688, 151.2093, "悉尼"),
        "墨爾本": (-37.8136, 144.9631, "墨爾本"),
        "溫哥華": (49.2827, -123.1207, "溫哥華"),
        "多倫多": (43.6532, -79.3832, "多倫多"),
        "洛杉磯": (34.0522, -118.2437, "洛杉磯"),
        "三藩市": (37.7749, -122.4194, "三藩市"),
        "巴黎": (48.8566, 2.3522, "巴黎"),
        "羅馬": (41.9028, 12.4964, "羅馬"),
        "柏林": (52.5200, 13.4050, "柏林"),
        "馬德里": (40.4168, -3.7038, "馬德里"),
        "京都": (35.0116, 135.7681, "京都"),
        "福岡": (33.5902, 130.4017, "福岡"),
        "札幌": (43.0618, 141.3545, "札幌"),
        "高雄": (22.6273, 120.3014, "高雄"),
        "台中": (24.1477, 120.6736, "台中"),
        "杭州": (30.2741, 120.1551, "杭州"),
        "成都": (30.5728, 104.0668, "成都"),
        "重慶": (29.5630, 106.5516, "重慶"),
        "南京": (32.0603, 118.7969, "南京"),
        "武漢": (30.5928, 114.3055, "武漢"),
    }
    for cname, coords in city_map.items():
        if cname in (query or ""):
            lat, lon, location = coords
            break

    is_tomorrow = any(k in (query or "").lower() for k in ("聽日", "明天", "明日", "tomorrow"))
    try:
        r = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation_probability,weather_code",
                "hourly": "temperature_2m,precipitation_probability",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "auto",
                "forecast_days": 2 if is_tomorrow else 1,
            },
            timeout=6.0,
        )
        if r.status_code != 200:
            return "", None
        data = r.json()
    except Exception:
        return "", None

    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    hourly_raw = data.get("hourly") or {}

    cur_temp = round(float(cur.get("temperature_2m", 0)))
    feels_like = round(float(cur.get("apparent_temperature", cur_temp)))
    humidity = int(cur.get("relative_humidity_2m", 0))
    precip_pct = int(cur.get("precipitation_probability", 0) or (daily.get("precipitation_probability_max") or [0])[0])
    wcode = int(cur.get("weather_code", 2))
    condition = _WMO_CANTONESE.get(wcode, "部分時間有陽光")

    daily_max = daily.get("temperature_2m_max") or [cur_temp]
    daily_min = daily.get("temperature_2m_min") or [cur_temp]
    daily_precip = daily.get("precipitation_probability_max") or [precip_pct]
    daily_wcode = daily.get("weather_code") or [wcode]
    day_idx = 1 if (is_tomorrow and len(daily_max) >= 2) else 0
    day_label = "聽日" if day_idx == 1 else "今日"

    high = round(float(daily_max[day_idx]))
    low = round(float(daily_min[day_idx]))
    if day_idx == 1:
        precip_pct = int(daily_precip[day_idx] or 0)
        condition = _WMO_CANTONESE.get(int(daily_wcode[day_idx] or wcode), condition)

    times = hourly_raw.get("time") or []
    temps = hourly_raw.get("temperature_2m") or []
    probs = hourly_raw.get("precipitation_probability") or []

    now_iso = str(cur.get("time", ""))[:13]
    start_idx = 0
    for idx, t in enumerate(times):
        if str(t)[:13] >= now_iso:
            start_idx = idx
            break

    hourly_list: list[dict[str, Any]] = []
    for idx in range(start_idx, min(start_idx + 8, len(times))):
        hourly_list.append(
            {
                "time": _format_hk_hour(str(times[idx])),
                "precip_pct": int(probs[idx]) if idx < len(probs) and probs[idx] is not None else 0,
                "temp": round(float(temps[idx])) if idx < len(temps) and temps[idx] is not None else cur_temp,
            }
        )

    visual = {
        "kind": "weather",
        "title": f"{location} {day_label}氣象全息遙測",
        "location": location,
        "day": day_label,
        "current_temp": cur_temp,
        "feels_like": feels_like,
        "condition": condition,
        "high": high,
        "low": low,
        "precip_pct": precip_pct,
        "hourly": hourly_list,
    }
    ctx = (
        f"以下係 {location} 最新即時氣象遙測數據（Open-Meteo）：\n"
        f"- 目前氣溫：{cur_temp}°C（體感 {feels_like}°C），相對濕度：{humidity}%\n"
        f"- {day_label}預報：{condition}，最高 {high}°C，最低 {low}°C，降水機率 {precip_pct}%\n"
        "請用 1 至 2 句簡短自然嘅香港廣東話直接回答用戶。"
    )
    return ctx, visual
