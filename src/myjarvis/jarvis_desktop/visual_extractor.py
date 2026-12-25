"""從模型回覆與 Chrome DOM 擷取結構化圖表／氣象遙測，並精簡對話氣泡文字。"""

from __future__ import annotations

import re
from typing import Any


def _normalize_prose(text: str) -> str:
    t = re.sub(r"(?:^|\n)\s*Google(?:\s*天氣|\s*天气)?\s*(?=\n|$)", "\n", text or "", flags=re.IGNORECASE)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _clean_prose(text: str, max_chars: int = 240) -> str:
    t = _normalize_prose(text)
    if len(t) <= max_chars:
        return t
    cut = t[:max_chars]
    for sep in ("。", "！", "？", "!", "?"):
        idx = cut.rfind(sep)
        if idx >= 40:
            return cut[: idx + 1].strip()
    return cut.strip() + "…"


def _extract_weather(source_text: str, reply_text: str, user_query: str) -> tuple[dict[str, Any] | None, str]:
    src = source_text or reply_text
    if not src or ("°" not in src and "氣溫" not in src and "天氣" not in src):
        return None, ""

    lines = [ln.strip() for ln in src.splitlines() if ln.strip()]
    day = "今日"
    location = "香港"
    for ln in lines[:6]:
        m = re.match(r"^(星期[一二三四五六日天]|週[一二三四五六日]|今日)\s*[·•・\-\s]\s*(.+)$", ln)
        if m:
            day = m.group(1).strip()
            location = m.group(2).strip()
            break

    cur_temp: int | None = None
    for m in re.finditer(r"(?<!\d)(\d{1,2})\s*°\s*C?", src):
        val = int(m.group(1))
        if -10 <= val <= 50:
            cur_temp = val
            break

    feels_m = re.search(r"體感\s*(\d{1,2})\s*°?", src)
    feels_like = int(feels_m.group(1)) if feels_m else None

    high_m = re.search(r"(?:高點|高点|最高)[:：\s]*(\d{1,2})", src)
    low_m = re.search(r"(?:低點|低点|最低)[:：\s]*(\d{1,2})", src)
    precip_m = re.search(r"(?:降水|降雨|降雨機率)[:：\s]*(\d{1,3})\s*%?", src)
    high = int(high_m.group(1)) if high_m else None
    low = int(low_m.group(1)) if low_m else None
    precip_pct = int(precip_m.group(1)) if precip_m else 0

    condition = "局部晴朗"
    for cond in ("局部晴朗", "部分時間有陽光", "大致天晴", "晴朗", "多雲", "陰天", "幾陣驟雨", "驟雨", "陣雨", "微雨", "雷暴"):
        if cond in src:
            condition = cond
            break

    # 擷取逐時預報（例如：3 下午 \n 0% \n 23°）
    hourly: list[dict[str, Any]] = []
    time_re = re.compile(r"^(\d{1,2}\s*(?:上午|下午|AM|PM|:00))$", re.IGNORECASE)
    pct_re = re.compile(r"^(\d{1,3})\s*%$")
    temp_re = re.compile(r"^(\d{1,2})\s*°$")

    i = 0
    while i < len(lines):
        tm = time_re.match(lines[i])
        if tm:
            t_label = tm.group(1).strip()
            p_val: int | None = None
            tmp_val: int | None = None
            for j in range(i + 1, min(i + 5, len(lines))):
                if p_val is None:
                    pm = pct_re.match(lines[j])
                    if pm:
                        p_val = int(pm.group(1))
                        continue
                if tmp_val is None:
                    tpm = temp_re.match(lines[j])
                    if tpm:
                        tmp_val = int(tpm.group(1))
                        i = j
                        break
            if tmp_val is not None:
                hourly.append({"time": t_label, "precip_pct": p_val if p_val is not None else 0, "temp": tmp_val})
        i += 1

    if cur_temp is None or (len(hourly) < 2 and (high is None or low is None)):
        return None, ""

    if high is None and hourly:
        high = max(h["temp"] for h in hourly)
    if low is None and hourly:
        low = min(h["temp"] for h in hourly)

    visual = {
        "kind": "weather",
        "title": f"{location} 即時氣象全息遙測",
        "location": location,
        "day": day,
        "current_temp": cur_temp,
        "feels_like": feels_like,
        "condition": condition,
        "high": high if high is not None else cur_temp,
        "low": low if low is not None else cur_temp,
        "precip_pct": precip_pct,
        "hourly": hourly[:12],
    }

    # 優先擷取 Google 天氣卡片之後的精簡廣東話總結句
    short = ""
    after_google = re.split(r"Google\s*(?:天氣|天气)?", src, maxsplit=1, flags=re.IGNORECASE)
    if len(after_google) == 2:
        cand = _clean_prose(after_google[1], max_chars=200)
        if len(cand) >= 8 and not cand.startswith("°"):
            short = cand

    if not short:
        feels_str = f"（體感 {feels_like}°C）" if feels_like is not None else ""
        short = (
            f"{location}而家氣溫係 {cur_temp}°C{feels_str}，{condition}；"
            f"今日氣溫介乎 {visual['low']}°C 至 {visual['high']}°C，降水機率 {precip_pct}%。"
        )
    return visual, short


def _parse_number(cell: str) -> tuple[float | None, str]:
    s = cell.replace(",", "").strip()
    m = re.match(r"^[-+]?\d+(?:\.\d+)?", s)
    if not m:
        return None, ""
    num = float(m.group(0))
    unit = s[m.end() :].strip()
    return num, unit


def _table_to_visual(title: str, headers: list[str], rows: list[list[str]]) -> dict[str, Any]:
    labels = [r[0] if r else f"項目 {idx + 1}" for idx, r in enumerate(rows)]
    series: list[dict[str, Any]] = []
    for col_idx in range(1, len(headers)):
        vals: list[float] = []
        unit = ""
        valid = 0
        for r in rows:
            cell = r[col_idx] if col_idx < len(r) else ""
            num, u = _parse_number(cell)
            if num is not None:
                vals.append(num)
                if u and not unit:
                    unit = u
                valid += 1
            else:
                vals.append(0.0)
        if valid >= 2:
            series.append({"name": headers[col_idx] or f"數值 {col_idx}", "values": vals, "unit": unit})

    if series and len(labels) >= 2:
        return {
            "kind": "chart",
            "title": title or "數據全息圖表投影",
            "chart_type": "bar",
            "labels": labels[:16],
            "series": series[:4],
            "headers": headers,
            "rows": rows[:20],
        }
    return {
        "kind": "table",
        "title": title or "數據矩陣投影",
        "headers": headers,
        "rows": rows[:25],
    }


def _extract_markdown_table(text: str, user_query: str) -> tuple[dict[str, Any] | None, str]:
    table_re = re.compile(
        r"(?:^|\n)(\|.+\|\r?\n\|[\s:\-|]+\|\r?\n(?:\|.+\|\r?\n?)+)",
        re.MULTILINE,
    )
    m = table_re.search(text or "")
    if not m:
        return None, ""
    block = m.group(1).strip()
    raw_lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    if len(raw_lines) < 3:
        return None, ""

    def _split_row(line: str) -> list[str]:
        return [c.strip() for c in line.strip("|").split("|")]

    headers = _split_row(raw_lines[0])
    rows = [_split_row(ln) for ln in raw_lines[2:]]
    if not headers or not rows:
        return None, ""

    visual = _table_to_visual(user_query[:24] if user_query else "數據全息圖表", headers, rows)
    stripped = (text[: m.start()] + "\n" + text[m.end() :]).strip()
    short = _clean_prose(stripped, max_chars=200) if stripped else "已將數據整理並投影至中央全息圖表區。"
    return visual, short


def _extract_metrics(text: str, user_query: str) -> dict[str, Any] | None:
    items: list[dict[str, Any]] = []
    for ln in (text or "").splitlines():
        m = re.match(r"^\s*(?:[-*•]|\d+\.)\s*([^：:]{2,24})[：:]\s*(.+)$", ln)
        if not m:
            continue
        label = m.group(1).strip()
        val_txt = m.group(2).strip()
        num, unit = _parse_number(val_txt)
        if num is not None:
            items.append({"label": label, "value_text": val_txt, "numeric_value": num, "unit": unit})
    if len(items) >= 3:
        return {
            "kind": "metrics",
            "title": user_query[:24] if user_query else "關鍵指標遙測",
            "items": items[:12],
        }
    return None


def extract_visual_and_clean_reply(
    reply: str,
    raw_text: str = "",
    dom_visuals: list[dict[str, Any]] | None = None,
    user_query: str = "",
) -> dict[str, Any]:
    """萃取全息投影圖表／遙測資料，並回傳精簡短文字與廣東話朗讀句。"""
    # 1. 氣象卡片優先
    weather_vis, weather_short = _extract_weather(raw_text, reply, user_query)
    if weather_vis is not None:
        return {
            "reply": weather_short,
            "spoken_text": weather_short[:160],
            "visual": weather_vis,
        }

    # 2. Chrome DOM 擷取到的表格或圖片
    for dv in dom_visuals or []:
        if dv.get("kind") == "table" and dv.get("headers") and dv.get("rows"):
            vis = _table_to_visual(dv.get("title") or user_query[:24], dv["headers"], dv["rows"])
            full_txt = _normalize_prose(reply) or "已將圖表數據投影至中央全息檢視區。"
            spoken = _clean_prose(full_txt, max_chars=200)
            return {"reply": full_txt, "spoken_text": spoken[:160], "visual": vis}
        if dv.get("kind") == "image" and dv.get("src"):
            full_txt = _normalize_prose(reply) or "已將圖表影像投影至中央全息檢視區。"
            spoken = _clean_prose(full_txt, max_chars=200)
            return {
                "reply": full_txt,
                "spoken_text": spoken[:160],
                "visual": {"kind": "image", "title": dv.get("title") or "全息圖表投影", "src": dv["src"]},
            }

    # 3. Markdown 表格
    md_vis, md_short = _extract_markdown_table(reply, user_query)
    if md_vis is not None:
        full_txt = _normalize_prose(reply) or md_short
        return {"reply": full_txt, "spoken_text": md_short[:160], "visual": md_vis}

    # 4. 結構化數據列表 / 一般回覆（保留完整文字，僅精簡語音朗讀）
    metrics_vis = _extract_metrics(reply, user_query)
    full_txt = _normalize_prose(reply)
    spoken = _clean_prose(full_txt, max_chars=200)
    return {"reply": full_txt, "spoken_text": spoken[:160], "visual": metrics_vis}
