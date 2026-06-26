"""
Exchange Rate Handler - Tra tỷ giá ngoại tệ trực tiếp từ Vietcombank XML API.
Không cần web search / Ollama — trả kết quả chính xác 100%.
"""

import logging
import re
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# ── Endpoint chính thức của Vietcombank (giới hạn 1 request/5 phút, nhẹ nhàng) ──
VCB_URL = "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx?b=10"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0"
}

# ── Bảng từ khóa → CurrencyCode ──
CURRENCY_KEYWORDS = {
    "USD": ["đô la mỹ", "dollar mỹ", "usd", "dollar", "đô la", "đô mỹ", "usd", "dollars"],
    "EUR": ["euro", "eur", "đồng euro"],
    "JPY": ["yên nhật", "yen nhật", "jpy", "yên", "yen"],
    "GBP": ["bảng anh", "pound", "gbp", "bảng"],
    "CNY": ["nhân dân tệ", "tệ", "cny", "yuan", "tệ trung quốc", "đồng nhân dân tệ"],
    "AUD": ["đô úc", "dollar úc", "aud", "đô la úc"],
    "SGD": ["đô singapore", "sgd", "dollar singapore"],
    "KRW": ["won hàn", "krw", "won", "korean won"],
    "THB": ["baht thái", "thb", "baht"],
    "HKD": ["đô hồng kông", "hkd", "hong kong dollar"],
    "CHF": ["franc thụy sỹ", "chf", "franc"],
    "CAD": ["đô canada", "cad", "dollar canada"],
}

# ── Từ khóa nhận diện query tỷ giá ──
EXCHANGE_TRIGGERS = [
    "tỷ giá", "ty gia", "hối đoái", "quy đổi", "đổi tiền", "đổi đô",
    "bao nhiêu tiền việt", "tiền việt", "vnd", "vnđ",
    "mua vào", "bán ra", "chuyển khoản ngoại tệ",
]


def _detect_currency(query: str) -> str | None:
    """Phát hiện loại tiền tệ từ câu hỏi. Trả về CurrencyCode hoặc None."""
    q = query.lower()
    for code, keywords in CURRENCY_KEYWORDS.items():
        if any(kw in q for kw in keywords):
            return code
    return None


def is_exchange_query(query: str) -> bool:
    """Kiểm tra câu hỏi có phải về tỷ giá ngoại tệ không."""
    q = query.lower()
    has_trigger = any(t in q for t in EXCHANGE_TRIGGERS)
    has_currency = _detect_currency(q) is not None
    return has_trigger or has_currency


def get_exchange_rate(query: str) -> str | None:
    """
    Tra tỷ giá từ Vietcombank XML API.
    Trả về câu trả lời tiếng Việt hoặc None nếu không tìm thấy.
    """
    currency = _detect_currency(query)
    if currency is None:
        # Mặc định tìm USD nếu không rõ
        if any(t in query.lower() for t in EXCHANGE_TRIGGERS):
            currency = "USD"
        else:
            return None

    try:
        resp = requests.get(VCB_URL, headers=HEADERS, timeout=8)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.content, "xml")

        # Tìm currency code
        exrate = soup.find("Exrate", {"CurrencyCode": currency})
        if not exrate:
            logger.warning(f"[Exchange] Không tìm thấy mã tiền tệ: {currency}")
            return None

        name = exrate.get("CurrencyName", currency).strip()
        buy  = exrate.get("Buy", "-").strip()
        transfer = exrate.get("Transfer", "-").strip()
        sell = exrate.get("Sell", "-").strip()

        # Lấy thời điểm cập nhật
        dt_tag = soup.find("DateTime")
        updated = dt_tag.get_text(strip=True) if dt_tag else "hôm nay"

        logger.info(f"[Exchange] {currency}: Buy={buy} Transfer={transfer} Sell={sell}")

        # Kiểm tra hỏi về quy đổi X đô thành VND
        amount_match = re.search(r"(\d[\d,\.]*)\s*(?:đô|dollar|usd|euro|eur|yên|yen|pound|gbp)", query.lower())
        if amount_match and sell != "-":
            try:
                amount_str = amount_match.group(1).replace(",", "").replace(".", "")
                amount = float(amount_str)
                sell_num = float(sell.replace(",", ""))  # VCB dùng ',' ngăn hàng
                total = amount * sell_num
                total_str = f"{total:,.0f}".replace(",", ".")
                sell_clean = f"{sell_num:,.0f}".replace(",", ".")
                return (
                    f"Dạ, theo tỷ giá Vietcombank, {amount_str} {name} tương đương khoảng "
                    f"{total_str} đồng Việt Nam (tỷ giá bán: {sell_clean} đồng/{currency}) anh nhé."
                )
            except Exception:
                pass  # Fallback về thông tin tỷ giá thường

        # Format trả lời — parse float rồi format lại để tránh '26.131.00'
        def _fmt(raw: str) -> str:
            if raw == "-":
                return "không niêm yết"
            try:
                return f"{float(raw.replace(',', '')):,.0f}".replace(",", ".")
            except Exception:
                return raw

        buy_fmt      = _fmt(buy)
        transfer_fmt = _fmt(transfer)
        sell_fmt     = _fmt(sell)

        if currency == "JPY":
            unit = "100 JPY"
        else:
            unit = f"1 {currency}"

        return (
            f"Dạ, tỷ giá {name} ({unit}) tại Vietcombank cập nhật lúc {updated}:\n"
            f"- Mua tiền mặt: {buy_fmt} đồng\n"
            f"- Chuyển khoản: {transfer_fmt} đồng\n"
            f"- Bán ra: {sell_fmt} đồng anh nhé."
        )

    except requests.RequestException as e:
        logger.error(f"[Exchange] Lỗi kết nối Vietcombank: {e}")
        return None
    except Exception as e:
        logger.error(f"[Exchange] Lỗi xử lý: {e}")
        return None
