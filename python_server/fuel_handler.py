"""
Fuel Handler - Cào giá xăng dầu với cơ chế fallback đa nguồn.
Nguồn 1 (chính): giaxanghomnay.com
Nguồn 2 (dự phòng): pvoil.com.vn
"""

import requests
import logging
import re
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9",
}

# Map tên kỹ thuật → tên đọc tự nhiên cho TTS
FUEL_DISPLAY_NAMES = {
    "Xăng RON 95-V":      "xăng chín mươi lăm",
    "Xăng RON 95-III":    "xăng chín mươi lăm",
    "Xăng E5 RON 92-II":  "xăng E5 chín mươi hai",
    "Xăng E10 RON 95-V":  "xăng E10 chín mươi lăm",
    "Xăng E10 RON 95-III":"xăng E10 chín mươi lăm",
    "DO 0,05S-II":        "dầu diesel",
    "DO 0,001S-V":        "dầu diesel cao cấp",
    "Dầu hỏa 2-K":        "dầu hỏa",
    "Dầu KO":             "dầu hỏa",
}

# Map từ khóa câu hỏi → key trong bảng
FUEL_KEYWORDS = {
    "ron 95":     ["Xăng RON 95-III", "Xăng RON 95-V"],
    "xăng 95":    ["Xăng RON 95-III", "Xăng RON 95-V"],
    "e5":         ["Xăng E5 RON 92-II"],
    "ron 92":     ["Xăng E5 RON 92-II"],
    "xăng 92":    ["Xăng E5 RON 92-II"],
    "e10":        ["Xăng E10 RON 95-III"],
    "diesel":     ["DO 0,05S-II"],
    "dầu diesel": ["DO 0,05S-II"],
    "dầu hỏa":   ["Dầu hỏa 2-K", "Dầu KO"],
    "dầu":        ["DO 0,05S-II"],
}

POPULAR_XANG = ["Xăng RON 95-III", "Xăng E5 RON 92-II"]
POPULAR_ALL  = ["Xăng RON 95-III", "Xăng E5 RON 92-II", "DO 0,05S-II"]


# ── Parsers ──────────────────────────────────────────────────────────────────

def _parse_effective_date(soup: BeautifulSoup) -> str:
    """
    Cào ngày áp dụng giá xăng từ trang web.
    Tìm các pattern như: 'áp dụng từ', 'có hiệu lực từ', 'điều chỉnh ngày', 'kỳ điều hành', ...
    Trả về chuỗi ngày dạng 'ngày DD/MM/YYYY' hoặc '' nếu không tìm thấy.
    """
    full_text = soup.get_text(separator=" ", strip=True)
    patterns = [
        r'(?:áp dụng từ|có hiệu lực từ|điều chỉnh từ|kỳ điều hành|từ ngày|hiệu lực ngày)\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})',
        r'(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})\s*(?:áp dụng|có hiệu lực|điều chỉnh)',
        r'(?:giá|bảng giá)\s+(?:xăng|xăng dầu|dầu)\s+(?:từ|từ ngày)?\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})',
    ]
    for pattern in patterns:
        m = re.search(pattern, full_text, re.IGNORECASE)
        if m:
            date_str = m.group(1).replace('-', '/').replace('.', '/')
            return f"ngày {date_str}"
    return ""


def _parse_fuel_table(soup: BeautifulSoup) -> dict:
    """Parser cho giaxanghomnay.com (bảng 4+ cột, cột 3 là giá vùng 1)."""
    prices = {}
    tables = soup.find_all("table")
    for table in tables[:2]:
        for row in table.find_all("tr"):
            cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
            if len(cells) >= 4:
                fuel_name = cells[0]
                for cell in cells[3:]:
                    price_str = re.sub(r"[^\d,.]", "", cell).strip()
                    if re.match(r"^\d{2,3},\d{3}$", price_str) or re.match(r"^\d{5,6}$", price_str):
                        prices[fuel_name] = price_str
                        break
    return prices


def _parse_fuel_pvoil(soup: BeautifulSoup) -> dict:
    """Parser dự phòng - chuẩn hóa key về tên chuẩn của FUEL_DISPLAY_NAMES."""
    prices = {}
    for table in soup.find_all("table"):
        for row in table.find_all("tr"):
            cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
            if len(cells) >= 2:
                name = cells[0]
                for cell in cells[1:]:
                    price_str = re.sub(r"[^\d,.]", "", cell).strip()
                    if re.match(r"^\d{2,3},\d{3}$", price_str) or re.match(r"^\d{5,6}$", price_str):
                        if "95" in name and "E5" not in name and "E10" not in name:
                            prices.setdefault("Xăng RON 95-III", price_str)
                        elif "E5" in name or "92" in name:
                            prices.setdefault("Xăng E5 RON 92-II", price_str)
                        elif "diesel" in name.lower() or "DO" in name:
                            prices.setdefault("DO 0,05S-II", price_str)
                        break
    return prices


# Danh sách nguồn dữ liệu theo thứ tự ưu tiên
FUEL_SOURCES = [
    ("https://giaxanghomnay.com",              _parse_fuel_table),
    ("https://www.pvoil.com.vn/bieu-gia-xang-dau", _parse_fuel_pvoil),
]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _price_to_speech(price_str: str) -> str:
    """Chuyển '24,970' thành '24 nghìn 970 đồng một lít' cho Piper TTS."""
    clean = re.sub(r"[^\d]", "", price_str)
    if not clean:
        return price_str
    n = int(clean)
    nghin = n // 1000
    le = n % 1000
    if le == 0:
        return f"{nghin} nghìn đồng một lít"
    return f"{nghin} nghìn {le} đồng một lít"


def _fetch_prices() -> tuple[dict, str]:
    """Thử lần lượt các nguồn, trả (prices, effective_date) từ nguồn đầu tiên thành công."""
    for url, parser_fn in FUEL_SOURCES:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=8)
            if not resp.ok:
                logger.warning(f"[Fuel] {url} → HTTP {resp.status_code}, thử nguồn khác")
                continue
            soup = BeautifulSoup(resp.content, "html.parser")
            prices = parser_fn(soup)
            if prices:
                effective_date = _parse_effective_date(soup)
                logger.info(f"[Fuel] Lấy giá từ {url} ({len(prices)} loại), ngày áp dụng: '{effective_date}'")
                return prices, effective_date
            logger.warning(f"[Fuel] {url} parse rỗng, thử nguồn khác")
        except Exception as e:
            logger.warning(f"[Fuel] Lỗi {url}: {e}, thử nguồn khác")
    return {}, ""


# ── Hàm chính ─────────────────────────────────────────────────────────────────

# Câu hỏi về ngày áp dụng
_DATE_KEYWORDS = [
    "ngày nào", "từ ngày", "ngày bao nhiêu", "hiệu lực", "áp dụng",
    "khi nào", "mấy ngày", "ngày mấy", "bắt đầu",
]


def get_fuel_price(query: str) -> str:
    """Cào giá xăng dầu và trả chuỗi văn nói tự nhiên cho TTS."""
    prices, effective_date = _fetch_prices()
    if not prices:
        return "Dạ em không lấy được giá xăng dầu lúc này, anh thử lại sau nhé."

    q = query.lower()

    # === Hỏi ngày áp dụng ===
    asking_date = any(kw in q for kw in _DATE_KEYWORDS)
    if asking_date:
        if effective_date:
            return f"Dạ, bảng giá xăng dầu hiện tại áp dụng từ {effective_date} anh nhé."
        else:
            return "Dạ, em không tìm thấy thông tin ngày áp dụng trên trang giá xăng lúc này anh nhé."

    # === Hỏi loại cụ thể ===
    matched_fkeys = []
    for keyword, fuel_keys in FUEL_KEYWORDS.items():
        if keyword in q:
            # Nếu từ khóa là "dầu", tránh trùng với các cụm từ chứa "xăng dầu" hoặc "dầu hỏa"
            if keyword == "dầu" and any(x in q for x in ["xăng dầu", "dầu hỏa"]):
                continue
            for fkey in fuel_keys:
                if fkey in prices:
                    display = FUEL_DISPLAY_NAMES.get(fkey, fkey)
                    # Tránh trùng lặp display name (e.g. RON 95-III và RON 95-V đều là "xăng chín mươi lăm")
                    if not any(FUEL_DISPLAY_NAMES.get(x, x) == display for x in matched_fkeys):
                        matched_fkeys.append(fkey)
                    break # Chỉ lấy tối đa 1 fkey cho mỗi keyword

    if matched_fkeys:
        date_suffix = f", áp dụng từ {effective_date}" if effective_date else ""
        lines = []
        for fkey in matched_fkeys:
            display = FUEL_DISPLAY_NAMES.get(fkey, fkey)
            price_str = _price_to_speech(prices[fkey])
            lines.append(f"{display} hôm nay giá {price_str}")
        
        if len(lines) == 1:
            return f"Dạ, {lines[0]}{date_suffix} anh nhé."
        else:
            body = ", ".join(lines[:-1]) + " và " + lines[-1]
            return f"Dạ, {body}{date_suffix} anh nhé."

    # === Phân biệt "hỏi xăng" vs "hỏi xăng dầu" ===
    if "xăng dầu" in q or "dầu diesel" in q or "giá dầu" in q or "dầu" in q or q.strip().startswith("dầu"):
        popular = POPULAR_ALL
    else:
        popular = POPULAR_XANG

    lines = [
        f"{FUEL_DISPLAY_NAMES.get(fkey, fkey)} {_price_to_speech(prices[fkey])}"
        for fkey in popular if fkey in prices
    ]

    if not lines:
        return "Dạ em không lấy được giá xăng dầu lúc này, anh thử lại sau nhé."

    date_suffix = f", áp dụng từ {effective_date}" if effective_date else ""
    if len(lines) == 1:
        return f"Dạ, giá {lines[0]}{date_suffix}."
    body = ", ".join(lines[:-1]) + " và " + lines[-1]
    return f"Dạ, giá xăng hôm nay: {body}{date_suffix}."
