"""
Lottery Handler - Cào kết quả xổ số từ minhngoc.net.vn
Chỉ trả về đúng số giải được hỏi, format ngắn gọn cho Piper TTS.
"""

import requests
import logging
import re
from datetime import datetime, timedelta
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# Map từ khóa tỉnh/thành trong query → từ xuất hiện trong title box
PROVINCE_ALIASES = {
    # Miền Nam (21 tỉnh/thành)
    "hồ chí minh": ["TP. HCM", "HCM", "Sài Gòn"],
    "tp hcm":       ["TP. HCM", "HCM", "Sài Gòn"],
    "tphcm":        ["TP. HCM", "HCM", "Sài Gòn"],
    "sài gòn":      ["TP. HCM", "HCM", "Sài Gòn"],
    "đồng nai":     ["Đồng Nai"],
    "bình dương":   ["Bình Dương"],
    "vũng tàu":     ["Vũng Tàu", "Bà Rịa Vũng Tàu", "Bà Rịa - Vũng Tàu"],
    "bà rịa":       ["Vũng Tàu", "Bà Rịa Vũng Tàu", "Bà Rịa - Vũng Tàu"],
    "cần thơ":      ["Cần Thơ"],
    "tiền giang":   ["Tiền Giang"],
    "đà lạt":       ["Đà Lạt", "Lâm Đồng"],
    "lâm đồng":     ["Đà Lạt", "Lâm Đồng"],
    "long an":      ["Long An"],
    "bình phước":   ["Bình Phước"],
    "hậu giang":    ["Hậu Giang"],
    "kiên giang":   ["Kiên Giang"],
    "bến tre":      ["Bến Tre"],
    "bạc liêu":     ["Bạc Liêu"],
    "cà mau":       ["Cà Mau"],
    "đồng tháp":    ["Đồng Tháp"],
    "tây ninh":     ["Tây Ninh"],
    "an giang":     ["An Giang"],
    "vĩnh long":    ["Vĩnh Long"],
    "trà vinh":     ["Trà Vinh"],
    "sóc trăng":    ["Sóc Trăng"],
    "bình thuận":   ["Bình Thuận"],

    # Miền Trung (14 tỉnh/thành)
    "đà nẵng":      ["Đà Nẵng"],
    "huế":          ["Huế", "Thừa Thiên Huế"],
    "thừa thiên huế": ["Huế", "Thừa Thiên Huế"],
    "khánh hòa":    ["Khánh Hòa", "Nha Trang"],
    "nha trang":    ["Khánh Hòa", "Nha Trang"],
    "bình định":    ["Bình Định", "Quy Nhơn"],
    "quy nhơn":     ["Bình Định", "Quy Nhơn"],
    "quảng nam":    ["Quảng Nam"],
    "quảng ngãi":   ["Quảng Ngãi"],
    "quảng bình":   ["Quảng Bình"],
    "quảng trị":    ["Quảng Trị"],
    "gia lai":      ["Gia Lai", "Pleiku"],
    "pleiku":       ["Gia Lai", "Pleiku"],
    "đắk lắk":      ["Đắk Lắk", "Daklak", "Đắc Lắc"],
    "daklak":       ["Đắk Lắk", "Daklak", "Đắc Lắc"],
    "đắc lắc":      ["Đắk Lắk", "Daklak", "Đắc Lắc"],
    "đắk nông":     ["Đắk Nông", "Gia Nghĩa"],
    "đắc nông":     ["Đắk Nông", "Gia Nghĩa"],
    "kon tum":      ["Kon Tum"],
    "phú yên":      ["Phú Yên", "Tuy Hòa"],
    "tuy hòa":      ["Phú Yên", "Tuy Hòa"],
    "ninh thuận":   ["Ninh Thuận", "Phan Rang"],
    "phan rang":    ["Ninh Thuận", "Phan Rang"],

    # Miền Bắc (và các tỉnh còn lại tự động map)
    "hà nội":       ["Hà Nội"],
    "hải phòng":    ["Hải Phòng"],
    "quảng ninh":   ["Quảng Ninh"],
    "bắc ninh":     ["Bắc Ninh"],
    "thái bình":    ["Thái Bình"],
    "nam định":     ["Nam Định"],
    "lạng sơn":     ["Lạng Sơn"],
    "bắc giang":    ["Bắc Giang"],
    "bắc kạn":      ["Bắc Kạn"],
    "cao bằng":     ["Cao Bằng"],
    "hà giang":     ["Hà Giang"],
    "tuyên quang":  ["Tuyên Quang"],
    "thái nguyên":  ["Thái Nguyên"],
    "phú thọ":      ["Phú Thọ"],
    "vĩnh phúc":    ["Vĩnh Phúc"],
    "hải dương":    ["Hải Dương"],
    "hưng yên":     ["Hưng Yên"],
    "hà nam":       ["Hà Nam"],
    "ninh bình":    ["Ninh Bình"],
    "thanh hóa":    ["Thanh Hóa"],
    "nghệ an":      ["Nghệ An", "Vinh"],
    "vinh":         ["Nghệ An", "Vinh"],
    "hà tĩnh":      ["Hà Tĩnh"],
    "hòa bình":     ["Hòa Bình"],
    "sơn la":       ["Sơn La"],
    "điện biên":    ["Điện Biên"],
    "lai châu":     ["Lai Châu"],
    "lào cai":      ["Lào Cai"],
    "yên bái":      ["Yên Bái"],
}

# Map từ khóa giải → nhãn trong cell minhngoc
PRIZE_ALIASES = {
    "đặc biệt": ["Giải ĐB", "Giải Đặc Biệt"],
    "db":        ["Giải ĐB"],
    "nhất":     ["Giải nhất"],
    "nhì":      ["Giải nhì"],
    "ba":       ["Giải ba"],
    "tư":       ["Giải tư"],
    "năm":      ["Giải năm"],
    "sáu":      ["Giải sáu"],
    "bảy":      ["Giải bảy"],
    "tám":      ["Giải 8", "Giải tám"],
}


def _detect_province(q: str):
    """Trả về list các alias tên tỉnh từ query."""
    for kw, aliases in PROVINCE_ALIASES.items():
        if kw in q:
            return kw, aliases
    return None, None


def _detect_prize(q: str):
    """Trả về list các nhãn giải từ query (compat cũ)."""
    for kw, labels in PRIZE_ALIASES.items():
        if kw in q:
            return kw, labels
    return "đặc biệt", ["Giải ĐB", "Giải Đặc Biệt"]


def _detect_prizes(q: str) -> list:
    """Trả về DANH SÁCH tất cả giải được đề cập trong query."""
    # Tất cả các giải (bỏ alias 'db' để tránh trùng 'đặc biệt')
    if any(k in q for k in ["tất cả", "hết", "toàn bộ", "mọi giải"]):
        return [(kw, labels) for kw, labels in PRIZE_ALIASES.items() if kw != "db"]
    found = [(kw, labels) for kw, labels in PRIZE_ALIASES.items() if kw in q]
    # Mặc định: chưa rõ → giải đặc biệt
    if not found:
        found = [("đặc biệt", ["Giải ĐB", "Giải Đặc Biệt"])]
    return found



def _parse_boxes(soup: BeautifulSoup, province_aliases: list, prize_labels: list):
    """
    Parse tất cả box_kqxs trong soup, tìm tỉnh và giải khớp.
    Trả về (tên_tỉnh, số_giải, ngày_thực_tế) hoặc None.
    """
    boxes = soup.find_all("div", class_="box_kqxs")
    for box in boxes:
        title_div = box.find("div", class_="title")
        if not title_div:
            continue
        title_text = title_div.get_text(strip=True)

        # Kiểm tra tỉnh có khớp không
        if province_aliases and not any(alias.lower() in title_text.lower() for alias in province_aliases):
            continue

        # Trích ngày thực tế từ title (ví dụ: 'TP. HCM-16/05/2026')
        date_match = re.search(r'(\d{2}/\d{2}/\d{4})$', title_text)
        actual_date = date_match.group(1) if date_match else None

        rows = box.find_all("tr")
        for row in rows:
            cells = [c.get_text(strip=True) for c in row.find_all("td")]
            if len(cells) >= 2:
                cell0 = cells[0]
                for label in prize_labels:
                    if label.lower() in cell0.lower():
                        prize_num = re.sub(r"[^\d]", "", cells[1] if len(cells) > 1 else "")[:8]
                        if prize_num:
                            province_name = re.sub(r"KẾT QUẢ XỔ SỐ\s*", "", title_text, flags=re.I)
                            province_name = re.sub(r"-.*", "", province_name).strip()
                            return province_name, prize_num, actual_date
    return None


def _scrape_prize(date_str: str, province_aliases: list, prize_labels: list):
    """
    Tử lần lượt nhiều nguồn để tìm kết quả xổ số.
    Trả về (ngày_thực_tế, tên_tỉnh, số_giải) hoặc None.
    Chỉ trả về nếu ngày trong box khớp đúng ngày URL (không dùng kết quả cũ).
    """
    sources = [
        f"https://www.minhngoc.net.vn/kqxs/mien-nam/{date_str}.html",
        f"https://www.minhngoc.net.vn/kqxs/mien-bac/{date_str}.html",
        f"https://www.minhngoc.net.vn/kqxs/mien-trung/{date_str}.html",
    ]
    # Chuyển date_str (DD-MM-YYYY) sang DD/MM/YYYY để so sánh với box title
    expected_date = date_str.replace("-", "/")

    for url in sources:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=8)
            if not resp.ok:
                continue
            soup = BeautifulSoup(resp.content, "html.parser")
            result = _parse_boxes(soup, province_aliases, prize_labels)
            if result:
                province_name, prize_num, actual_date = result
                # Chỉ chấp nhận nếu ngày khớp URL — tránh kết quả cũ tứ ngày trước
                if actual_date and actual_date != expected_date:
                    logger.debug(f"[Lottery] Bỏ qua: box ngày {actual_date} ≠ URL ngày {expected_date}")
                    continue
                logger.info(f"[Lottery] Tìm thấy từ {url}")
                return actual_date or expected_date, province_name, prize_num
        except Exception as e:
            logger.warning(f"[Lottery] Nguồn {url} lỗi: {e}")
            continue

    return None


def _read_prize_number(num_str: str) -> str:
    """Đọc từng chữ số của mã giải thưởng (xổ số đọc rời từng số)."""
    digits = {
        "0": "không", "1": "một", "2": "hai", "3": "ba",
        "4": "bốn", "5": "năm", "6": "sáu", "7": "bảy",
        "8": "tám", "9": "chín"
    }
    return " ".join(digits.get(c, c) for c in num_str)

# Cache kết quả cũ khi đang hỏi xác nhận (dùng cho follow-up "có")
_pending_lottery_result: str = ""

def get_pending_lottery() -> str:
    """Lấy và xóa kết quả đang chờ xác nhận. Trả chuỗi rỗng nếu không có."""
    global _pending_lottery_result
    r = _pending_lottery_result
    _pending_lottery_result = ""
    return r


def get_lottery(query: str) -> str:
    """Hàm chính: phân tích query → cào đúng giải → trả chuỗi TTS ngắn gọn.
    Ưu tiên kết quả HÔM NAY. Nếu không có → hỏi xác nhận trước khi trả kết quả cũ.
    """
    q = query.lower()

    province_kw, province_aliases = _detect_province(q)
    prizes = _detect_prizes(q)
    province_display = province_kw.title() if province_kw else "tỉnh này"

    LABEL_VN = {
        "đặc biệt": "giải đặc biệt", "db": "giải đặc biệt",
        "nhất": "giải nhất",  "nhì": "giải nhì",  "ba": "giải ba",
        "tư": "giải tư",   "năm": "giải năm",  "sáu": "giải sáu",
        "bảy": "giải bảy",  "tám": "giải tám",
    }

    def _collect(date_str: str) -> list[str]:
        """Lấy tất cả giải cho ngày date_str, trả list kết quả text."""
        out = []
        for prize_kw, prize_labels in prizes:
            r = _scrape_prize(date_str, province_aliases, prize_labels)
            if r:
                actual_date, province_name, prize_num = r
                label_vn = LABEL_VN.get(prize_kw, "giải đặc biệt")
                out.append(f"{label_vn} {province_name} ngày {actual_date} là {_read_prize_number(prize_num)}")
        return out

    # ── Pha 0: Phát hiện ngày cụ thể trong query ──
    specified_date_str = None
    date_match = re.search(r'\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b', q)
    if date_match:
        d, m, y = date_match.groups()
        specified_date_str = f"{int(d):02d}-{int(m):02d}-{y}"
    elif "hôm qua" in q:
        yesterday = datetime.now() - timedelta(days=1)
        specified_date_str = yesterday.strftime("%d-%m-%Y")
    elif "hôm kia" in q:
        before_yesterday = datetime.now() - timedelta(days=2)
        specified_date_str = before_yesterday.strftime("%d-%m-%Y")

    if specified_date_str:
        spec_results = _collect(specified_date_str)
        if spec_results:
            body = "; ".join(spec_results)
            return f"Dạ, {body} anh nhé." if len(spec_results) > 1 else f"Dạ, {spec_results[0]} anh nhé."
        else:
            return f"Dạ em không tìm thấy kết quả xổ số {province_display} ngày {specified_date_str.replace('-', '/')} ạ."

    # ── Pha 1: Tìm HÔM NAY ──
    today_str = datetime.now().strftime("%d-%m-%Y")
    today_results = _collect(today_str)
    if today_results:
        body = "; ".join(today_results)
        return f"Dạ, {body} anh nhé." if len(today_results) > 1 else f"Dạ, {today_results[0]} anh nhé."

    # ── Pha 2: Hôm nay không có xổ → tìm gần nhất (1–6 ngày trước) ──
    recent_results = []
    for delta in range(1, 7):
        date = datetime.now() - timedelta(days=delta)
        date_str = date.strftime("%d-%m-%Y")
        recent_results = _collect(date_str)
        if recent_results:
            break

    if recent_results:
        global _pending_lottery_result
        # Chuẩn bị câu trả lời đầy đủ → lưu cache
        body = "; ".join(recent_results)
        full_answer = f"Dạ, {body} anh nhé." if len(recent_results) > 1 else f"Dạ, {recent_results[0]} anh nhé."
        _pending_lottery_result = full_answer

        # Lấy ngày từ kết quả đầu tiên để thông báo
        sample_date = recent_results[0].split("ngày ")[-1].split(" là")[0]
        # Hỏi xác nhận → câu kết thúc ? để kích hoạt follow-up mode
        return (
            f"Hôm nay {province_display} chưa có xổ số ạ. "
            f"Kết quả gần nhất là ngày {sample_date}, anh có muốn nghe không?"
        )

    return f"Dạ em không tìm được kết quả xổ số {province_display} trong 7 ngày gần đây, anh thử lại sau nhé."
