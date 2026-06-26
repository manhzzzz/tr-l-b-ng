"""
Province Handler - Tra cứu tỉnh thành sau sáp nhập theo Nghị quyết 202/2025/QH15.
Trả lời offline, không cần Ollama hay web search.

Hỗ trợ:
- "18 là tỉnh nào" / "biển số 18 tỉnh nào"
- "Ninh Bình gồm những tỉnh nào"
- "Hà Nam thuộc tỉnh nào sau sáp nhập"
"""

import re
import logging

logger = logging.getLogger(__name__)

# ── 34 tỉnh mới theo Nghị quyết 202/2025/QH15 ─────────────────────────────
# key = tên tỉnh mới, value = danh sách tỉnh cũ (danh sách 1 phần tử = giữ nguyên)
PROVINCE_MERGERS: dict[str, list[str]] = {
    # Vùng 1: Trung du và miền núi phía Bắc
    "Lào Cai":      ["Lào Cai", "Yên Bái"],
    "Tuyên Quang":  ["Tuyên Quang", "Hà Giang"],
    "Thái Nguyên":  ["Thái Nguyên", "Bắc Kạn"],
    "Phú Thọ":      ["Phú Thọ", "Vĩnh Phúc", "Hòa Bình"],
    "Lai Châu":     ["Lai Châu"],
    "Điện Biên":    ["Điện Biên"],
    "Sơn La":       ["Sơn La"],
    "Lạng Sơn":     ["Lạng Sơn"],
    "Cao Bằng":     ["Cao Bằng"],
    # Vùng 2: Đồng bằng sông Hồng
    "Hà Nội":       ["Hà Nội"],
    "Hải Phòng":    ["Hải Phòng", "Hải Dương"],
    "Bắc Ninh":     ["Bắc Ninh", "Bắc Giang"],
    "Hưng Yên":     ["Hưng Yên", "Thái Bình"],
    "Ninh Bình":    ["Ninh Bình", "Hà Nam", "Nam Định"],
    "Quảng Ninh":   ["Quảng Ninh"],
    # Vùng 3: Bắc Trung Bộ
    "Huế":          ["Huế"],   # TP trực thuộc TW mới
    "Quảng Trị":    ["Quảng Trị", "Quảng Bình"],
    "Thanh Hóa":    ["Thanh Hóa"],
    "Nghệ An":      ["Nghệ An"],
    "Hà Tĩnh":      ["Hà Tĩnh"],
    # Vùng 4: Duyên hải Nam Trung Bộ & Tây Nguyên
    "Đà Nẵng":      ["Đà Nẵng", "Quảng Nam"],
    "Quảng Ngãi":   ["Quảng Ngãi", "Kon Tum"],
    "Gia Lai":      ["Gia Lai", "Bình Định"],
    "Đắk Lắk":     ["Đắk Lắk", "Phú Yên"],
    "Khánh Hòa":    ["Khánh Hòa", "Ninh Thuận"],
    "Lâm Đồng":     ["Lâm Đồng", "Đắk Nông", "Bình Thuận"],
    # Vùng 5: Đông Nam Bộ
    "Hồ Chí Minh":  ["Hồ Chí Minh", "Bình Dương", "Bà Rịa - Vũng Tàu"],
    "Đồng Nai":     ["Đồng Nai", "Bình Phước"],
    "Tây Ninh":     ["Tây Ninh", "Long An"],
    # Vùng 6: Đồng bằng sông Cửu Long
    "Cần Thơ":      ["Cần Thơ", "Sóc Trăng", "Hậu Giang"],
    "Vĩnh Long":    ["Vĩnh Long", "Bến Tre", "Trà Vinh"],
    "Đồng Tháp":    ["Đồng Tháp", "Tiền Giang"],
    "An Giang":     ["An Giang", "Kiên Giang"],
    "Cà Mau":       ["Cà Mau", "Bạc Liêu"],
}

# ── Map: tỉnh cũ → tỉnh mới ────────────────────────────────────────────────
OLD_TO_NEW: dict[str, str] = {}
for new, olds in PROVINCE_MERGERS.items():
    for old in olds:
        OLD_TO_NEW[old.lower()] = new

# ── Alias tìm kiếm → tên chuẩn trong PROVINCE_MERGERS ─────────────────────
# Bao gồm tên viết tắt, viết không dấu, cách gọi thường ngày
PROVINCE_ALIASES: dict[str, str] = {
    # Tên không dấu → tên chuẩn
    "lao cai": "Lào Cai",
    "tuyen quang": "Tuyên Quang",
    "ha giang": "Tuyên Quang",        # cũ → mới
    "thai nguyen": "Thái Nguyên",
    "bac kan": "Thái Nguyên",
    "phu tho": "Phú Thọ",
    "vinh phuc": "Phú Thọ",
    "hoa binh": "Phú Thọ",
    "lai chau": "Lai Châu",
    "dien bien": "Điện Biên",
    "son la": "Sơn La",
    "lang son": "Lạng Sơn",
    "cao bang": "Cao Bằng",
    "ha noi": "Hà Nội",
    "hanoi": "Hà Nội",
    "hai phong": "Hải Phòng",
    "hai duong": "Hải Phòng",
    "bac ninh": "Bắc Ninh",
    "bac giang": "Bắc Ninh",
    "hung yen": "Hưng Yên",
    "thai binh": "Hưng Yên",
    "ninh binh": "Ninh Bình",
    "ha nam": "Ninh Bình",
    "nam dinh": "Ninh Bình",
    "quang ninh": "Quảng Ninh",
    "hue": "Huế",
    "thua thien hue": "Huế",
    "quang tri": "Quảng Trị",
    "quang binh": "Quảng Trị",
    "thanh hoa": "Thanh Hóa",
    "nghe an": "Nghệ An",
    "ha tinh": "Hà Tĩnh",
    "da nang": "Đà Nẵng",
    "quang nam": "Đà Nẵng",
    "quang ngai": "Quảng Ngãi",
    "kon tum": "Quảng Ngãi",
    "gia lai": "Gia Lai",
    "binh dinh": "Gia Lai",
    "dak lak": "Đắk Lắk",
    "phu yen": "Đắk Lắk",
    "khanh hoa": "Khánh Hòa",
    "ninh thuan": "Khánh Hòa",
    "lam dong": "Lâm Đồng",
    "dak nong": "Lâm Đồng",
    "binh thuan": "Lâm Đồng",
    "ho chi minh": "Hồ Chí Minh",
    "sai gon": "Hồ Chí Minh",
    "tphcm": "Hồ Chí Minh",
    "hcm": "Hồ Chí Minh",
    "binh duong": "Hồ Chí Minh",
    "ba ria vung tau": "Hồ Chí Minh",
    "vung tau": "Hồ Chí Minh",
    "dong nai": "Đồng Nai",
    "binh phuoc": "Đồng Nai",
    "tay ninh": "Tây Ninh",
    "long an": "Tây Ninh",
    "can tho": "Cần Thơ",
    "soc trang": "Cần Thơ",
    "hau giang": "Cần Thơ",
    "vinh long": "Vĩnh Long",
    "ben tre": "Vĩnh Long",
    "tra vinh": "Vĩnh Long",
    "dong thap": "Đồng Tháp",
    "tien giang": "Đồng Tháp",
    "an giang": "An Giang",
    "kien giang": "An Giang",
    "ca mau": "Cà Mau",
    "bac lieu": "Cà Mau",
    "yen bai": "Lào Cai",
}

# ── Danh sách tên đầy đủ có dấu → tên chuẩn (tên mới + tên cũ) ────────────
_DIACRITIC_ALIASES: dict[str, str] = {
    # Tên tỉnh cũ → tỉnh mới (có dấu đầy đủ)
    "Yên Bái": "Lào Cai",
    "Hà Giang": "Tuyên Quang",
    "Bắc Kạn": "Thái Nguyên",
    "Vĩnh Phúc": "Phú Thọ",
    "Hòa Bình": "Phú Thọ",
    "Hải Dương": "Hải Phòng",
    "Bắc Giang": "Bắc Ninh",
    "Thái Bình": "Hưng Yên",
    "Hà Nam": "Ninh Bình",
    "Nam Định": "Ninh Bình",
    "Quảng Bình": "Quảng Trị",
    "Quảng Nam": "Đà Nẵng",
    "Kon Tum": "Quảng Ngãi",
    "Bình Định": "Gia Lai",
    "Phú Yên": "Đắk Lắk",
    "Ninh Thuận": "Khánh Hòa",
    "Đắk Nông": "Lâm Đồng",
    "Bình Thuận": "Lâm Đồng",
    "Bình Dương": "Hồ Chí Minh",
    "Bà Rịa - Vũng Tàu": "Hồ Chí Minh",
    "Bình Phước": "Đồng Nai",
    "Long An": "Tây Ninh",
    "Sóc Trăng": "Cần Thơ",
    "Hậu Giang": "Cần Thơ",
    "Bến Tre": "Vĩnh Long",
    "Trà Vinh": "Vĩnh Long",
    "Tiền Giang": "Đồng Tháp",
    "Kiên Giang": "An Giang",
    "Bạc Liêu": "Cà Mau",
}
for old, new in _DIACRITIC_ALIASES.items():
    OLD_TO_NEW[old.lower()] = new

# ── Mã số tỉnh / biển số xe sau sáp nhập ──────────────────────────────────
# Nguồn: người dùng xác nhận theo Nghị quyết 202/2025/QH15
# TODO: Bổ sung đầy đủ khi có bảng mã chính thức
PROVINCE_CODES: dict[int, str] = {
    18: "Ninh Bình",
    # Thêm các mã khác khi xác nhận được
}


# ═══════════════════════════════════════════════════════════════════════════
# Hàm chính
# ═══════════════════════════════════════════════════════════════════════════

def _normalize(text: str) -> str:
    """Chuẩn hóa không dấu, thường."""
    import unicodedata
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _find_new_province(query_lo: str) -> str | None:
    """Tìm tên tỉnh mới trong PROVINCE_MERGERS từ query (có thể là tên cũ hoặc mới)."""
    q_norm = _normalize(query_lo)

    # 1. Tên chuẩn của tỉnh mới
    for name in PROVINCE_MERGERS:
        if _normalize(name) in q_norm:
            return name

    # 2. Alias không dấu
    for alias, new in PROVINCE_ALIASES.items():
        if alias in q_norm:
            return new

    # 3. Tên có dấu của tỉnh cũ
    for old_name, new in _DIACRITIC_ALIASES.items():
        if old_name.lower() in query_lo:
            return new

    return None


def is_province_query(text: str) -> bool:
    """Kiểm tra nhanh xem câu hỏi có phải về tỉnh thành sau sáp nhập không."""
    t     = text.lower()
    t_nrm = _normalize(t)   # không dấu, thường

    triggers_vi = [
        "tỉnh nào", "thành phố nào", "biển số", "mã tỉnh",
        "gồm những tỉnh", "gồm tỉnh", "sáp nhập", "hợp nhất",
        "thuộc tỉnh", "là tỉnh", "là thành phố",
        "sau khi sáp nhập", "sau sáp nhập",
    ]
    triggers_nrm = [_normalize(k) for k in triggers_vi]

    if any(k in t for k in triggers_vi):
        return True
    if any(k in t_nrm for k in triggers_nrm):
        return True

    # Câu dạng "X là tỉnh nào" hay "X tinh nao" với X là số 1-2 chữ số
    if re.search(r'\b\d{1,2}\b', t_nrm) and any(
        k in t_nrm for k in ["la tinh", "la thanh pho", "tinh nao", "bien so", "ma tinh"]
    ):
        return True

    return False


def get_province_info(query: str) -> str | None:
    """
    Trả lời câu hỏi về tỉnh thành sau sáp nhập.
    Trả None nếu không tìm thấy thông tin phù hợp.
    """
    t     = query.lower()
    t_nrm = _normalize(t)   # không dấu, để so sánh fallback

    def _has_kw(kw_list: list[str]) -> bool:
        """Kiểm tra keyword có dấu hoặc không dấu đều pass."""
        return any(k in t or _normalize(k) in t_nrm for k in kw_list)

    # ── Trường hợp 1: Hỏi mã số → tên tỉnh ("18 là tỉnh nào") ─────────────
    code_match = re.search(r'\b(\d{1,2})\b', t)
    if code_match and _has_kw(["là tỉnh", "là thành phố", "tỉnh nào", "biển số", "mã", "tinh nao", "bien so"]):
        code = int(code_match.group(1))
        if code in PROVINCE_CODES:
            prov = PROVINCE_CODES[code]
            old_list = PROVINCE_MERGERS.get(prov, [prov])
            if len(old_list) == 1:
                return f"Dạ, mã {code} là tỉnh {prov} (giữ nguyên, không sáp nhập) anh nhé."
            else:
                merged = ", ".join(old_list[1:])
                return (f"Dạ, mã {code} là tỉnh {prov} sau khi sáp nhập "
                        f"từ {old_list[0]} và {merged} theo Nghị quyết 202/2025/QH15 anh nhé.")
        else:
            return None  # Không có trong bảng → để web search xử lý

    # ── Trường hợp 2: Hỏi tỉnh mới gồm những tỉnh nào ──────────────────────
    new_prov = _find_new_province(t)
    if new_prov and _has_kw(["gồm", "hợp nhất", "sáp nhập", "gom", "hop nhat", "sap nhap"]):
        old_list = PROVINCE_MERGERS.get(new_prov, [])
        if not old_list:
            return None
        if len(old_list) == 1:
            return f"Dạ, tỉnh {new_prov} giữ nguyên, không sáp nhập với tỉnh nào anh nhé."
        merged = " và ".join(old_list)
        return (f"Dạ, tỉnh {new_prov} mới được hợp nhất từ {merged} "
                f"theo Nghị quyết 202/2025/QH15 anh nhé.")

    # ── Trường hợp 3: Hỏi tỉnh cũ thuộc đâu sau sáp nhập ───────────────────
    if _has_kw(["thuộc tỉnh", "thuộc thành phố", "sáp nhập vào", "nhập vào", "về tỉnh",
                "thuoc tinh", "sap nhap vao", "nhap vao"]):
        new_prov_2 = _find_new_province(t)
        if new_prov_2:
            old_list = PROVINCE_MERGERS.get(new_prov_2, [])
            if len(old_list) == 1:
                return f"Dạ, tỉnh {new_prov_2} giữ nguyên, không sáp nhập anh nhé."
            # Xác định tỉnh cũ nào được hỏi
            q_norm = _normalize(t)
            asked_old = None
            for old in old_list[1:]:
                if _normalize(old) in q_norm:
                    asked_old = old
                    break
            if asked_old:
                return (f"Dạ, tỉnh {asked_old} đã sáp nhập vào tỉnh {new_prov_2} "
                        f"theo Nghị quyết 202/2025/QH15 anh nhé.")
            else:
                merged = " và ".join(old_list)
                return (f"Dạ, tỉnh {new_prov_2} mới gồm {merged} "
                        f"theo Nghị quyết 202/2025/QH15 anh nhé.")

    return None

