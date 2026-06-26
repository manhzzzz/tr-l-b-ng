"""
Text Normalizer - Lớp dự đoán & sửa lỗi STT trước khi gửi tới Ollama.
Không dùng AI/mạng — pure rule-based, cực nhanh (~1ms).

Pipeline: STT raw text → normalize() → corrected text → Ollama
"""

import re
import logging

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────
# 1. Từ điển sửa lỗi cứng (phonetic + Whisper common errors)
# ─────────────────────────────────────────────────────────────────
WORD_CORRECTIONS = {
    # ── Wake word ──
    "bồng ơi": "bông ơi", "bổng ơi": "bông ơi", "bống ơi": "bông ơi",
    "bồng anh": "bông ơi", "bổng anh": "bông ơi", "bông anh": "bông ơi",
    "à bồng": "bông ơi",  "ơi bồng": "bông ơi",  "e bồng": "bông ơi",
    "ơi bông": "bông ơi",
    "song hòa": "bông ơi",
    "sông hòa": "bông ơi",
    "bông hoa": "bông ơi",
    "đông ơi": "bông ơi",
    "bông ai": "bông ơi",
    "bống ai": "bông ơi",
    "phông ơi": "bông ơi",

    # ── Trộn lẫn Anh-Việt (Phonetic English Mappings) ──
    "quê tinh phô lớp":     "waiting for love",
    "quây tinh phô lớp":    "waiting for love",
    "quê tinh pho lớp":     "waiting for love",
    "uây tinh phô":          "waiting for love",
    "uây tinh pho":          "waiting for love",
    "lo khi trêu":          "lofi chill",
    "lo khi chiêu":         "lofi chill",
    "lo khi":               "lofi",
    "lo phi chiêu":         "lofi chill",
    "lo phi chill":         "lofi chill",
    "xếp ốp du":             "shape of you",
    "sếp ốp du":             "shape of you",
    "xép ốp du":             "shape of you",
    "ri míc":               "remix",
    "ri mích":              "remix",
    "ri mic":               "remix",
    "ê đê mờ":              "edm",
    "e đê em":              "edm",

    # ── Xổ số ──
    "sở số": "xổ số", "sổ số": "xổ số", "xổ số kiên tiếp": "xổ số kiến thiết",
    "kiên tiếp": "kiến thiết", "kiên thiết": "kiến thiết",
    "vé số": "xổ số",

    # ── Giá vàng / tiền tệ ──
    "fgc": "sjc", "esc": "sjc", "ese": "sjc", "fjc": "sjc",
    "sj c": "sjc", "s j c": "sjc", "sc j": "sjc",
    "pnh": "pnj", "pn j": "pnj",
    "giá đôi": "giá đô", "giá đồi": "giá đô",

    # ── Xăng dầu ──
    "rôn": "ron", "rông": "ron", "giá xen": "giá xăng",

    # ── Thời tiết ──
    "thời tiết hôm mai": "thời tiết ngày mai",
    "trời mưa không": "thời tiết hôm nay",

    # ── Đơn vị đo lường (Whisper nghe sai) ──
    "km buồn": "km vuông",    # "km vuông" → Whisper nghe thành "km buồn"
    "ki-lô-mét buồn": "km vuông",
    "cm buồn": "cm vuông",
    "m buồn": "mét vuông",
    "mét buồn": "mét vuông",
    "ki lô mét buồn": "km vuông",

    # ── Danh nhân / Lịch sử (Whisper nghe sai) ──
    "bắt hồ": "Bác Hồ",     # "Bác Hồ" → Whisper nghe thành "bắt hồ"
    "bắc hồ": "Bác Hồ",
    "bắc hò": "Bác Hồ",
    "bắc hó": "Bác Hồ",
    "bắt nồi": "Bác Hồ",
    "bắt cồ": "Bác Hồ",
    "bác cồ": "Bác Hồ",
    "bác hò": "Bác Hồ",

    # ── Địa lý (Whisper nghe sai) ──
    "đồng nay": "Đồng Nai",
    "sài gòn": "Sài Gòn",

    # ── Thiết bị nhà thông minh ──
    "đóng đèn": "tắt đèn",
    "bật điện": "bật đèn", "tắt điện": "tắt đèn",
    "mở servo": "mở cửa", "đóng servo": "đóng cửa",
    "mở cổng": "mở cửa", "đóng cổng": "đóng cửa",
    "mở ti vi": "mở tivi", "đóng ti vi": "tắt tivi",
    "đóng tivi": "tắt tivi",
    "bật ti vi": "bật tivi", "tắt ti vi": "tắt tivi",
    "mở oled": "mở tivi", "đóng oled": "tắt tivi",
    "mở tv": "mở tivi", "đóng tv": "tắt tivi",
    "mở màn hình": "mở tivi", "đóng màn hình": "tắt tivi",
    # Tiếng Anh-Việt pha trộn (Whisper hay nhận dạng)
    "off tivi": "tắt tivi", "off đèn": "tắt đèn", "off cửa": "đóng cửa",
    "on tivi": "mở tivi", "on đèn": "bật đèn", "on cửa": "mở cửa",
    # Ngữ cảnh đèn (colloquial)
    "sáng lên đi": "bật đèn", "sáng lên": "bật đèn",
    "đốt đèn": "bật đèn", "thắp đèn": "bật đèn",
    "làm ơn bật đèn": "bật đèn",
    "làm ơn tắt đèn": "tắt đèn",

    # ── Nhạc ──
    "phát nhạc": "bật nhạc", "mở nhạc": "bật nhạc",
    "dừng nhạc": "tắt nhạc", "ngừng nhạc": "tắt nhạc", "ngưng nhạc": "tắt nhạc",
    "im lặng đi": "tắt nhạc", "im đi": "tắt nhạc",
    "thôi đừng bật nữa": "tắt nhạc",
    "bài hát tiếp theo": "bài tiếp",
    "bài hát trước đó": "bài trước",
    # Mood nhạc
    "nhạc buồn": "nhạc buồn", "nhạc vui": "nhạc vui vẻ",
    "nhạc ngủ": "nhạc ngủ nhẹ nhàng",

    # ── Lệnh chung ──
    "cho tôi biết": "cho biết",
    "hãy": "",
}

# ─────────────────────────────────────────────────────────────────
# 2. Pattern regex để chuẩn hóa cấu trúc câu
# ─────────────────────────────────────────────────────────────────
REGEX_PATTERNS = [
    # Safe word boundary for "ông ơi" -> "bông ơi"
    (r"\bông ơi\b", "bông ơi"),

    # New pattern: "cho anh/em/tôi nhạc X (đến/đi)" -> "bật nhạc X" (using negative lookbehind)
    (r"(?<!bật\s)(?<!mở\s)(?<!phát\s)cho (?:anh|em|tôi) (?:bản |bài )?nhạc\s+(?:nào\s+)?(.+?)(?:\s+(?:đến|đi))?[.!?]*$", r"bật nhạc \1"),
    
    # New pattern: "bật/mở/phát cho anh/em/tôi nhạc X (đến/đi)" -> "bật nhạc X"
    (r"(?:bật|mở|phát) cho (?:anh|em|tôi) (?:nghe )?(?:bản |bài )?nhạc\s+(?:nào\s+)?(.+?)(?:\s+(?:đến|đi))?[.!?]*$", r"bật nhạc \1"),

    # "bật/mở/phát cho tôi bài X" → "bật bài X"  (specific trước)
    (r"(?:bật|mở|phát) cho tôi (?:nghe )?bài (.+)", r"bật bài \1"),
    # "cho tôi nghe bài X" → "bật bài X"
    (r"^cho tôi nghe bài (.+)", r"bật bài \1"),
    # "cho tôi bài X" → "bật bài X"  (^ để không match substring)
    (r"^cho tôi bài (.+)", r"bật bài \1"),
    # "cho biết X là gì" → "X là gì"  (bỏ cụm dư)
    (r"^(dạ )?cho (tôi |anh |em )?biết ", ""),
    # "giải đặc biệt hôm nay của X" → chuẩn hóa
    (r"giải đặc biệt (hôm nay )?của (.+)", r"kết quả xổ số \2 giải đặc biệt"),
    # "X hôm nay bao nhiêu" → "giá X hôm nay"
    (r"^(vàng|xăng|dầu) hôm nay", r"giá \1 hôm nay"),
    # Xóa ký tự lạ ở đầu/cuối
    (r"^[^\w\s]+", ""),
    (r"[^\w\s?!.]+$", ""),
]

# ─────────────────────────────────────────────────────────────────
# 3. Chuẩn hóa số viết chữ → số
# ─────────────────────────────────────────────────────────────────
NUMBER_WORDS = {
    "không": 0, "một": 1, "hai": 2, "ba": 3, "bốn": 4,
    "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9,
    "mười": 10, "mươi": 10,
}


def _normalize_numbers(text: str) -> str:
    """Chuyển số viết chữ đơn giản thành chữ số (ví dụ cho năm/mã số)."""
    # "chín lăm" → "95" chỉ trong ngữ cảnh RON (không làm đổi tất cả)
    text = re.sub(r"\bchín mươi lăm\b", "95", text)
    text = re.sub(r"\bchín mươi hai\b", "92", text)
    return text


# ─────────────────────────────────────────────────────────────────
# 4. Phát hiện ngôn ngữ đơn giản
# ─────────────────────────────────────────────────────────────────
ENGLISH_INDICATORS = re.compile(
    r"\b(the|is|are|was|were|for|love|song|music|play|stop|"
    r"turn|on|off|light|fan|air|what|how|when|where|why)\b",
    re.IGNORECASE
)


def _detect_mixed_language(text: str) -> str:
    """Nếu câu là tiếng Anh thuần → giữ nguyên, không cố sửa."""
    vietnamese_chars = len(re.findall(r"[àáảãạăắặẳẵằâấầẩẫậđèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵ]", text, re.I))
    if vietnamese_chars == 0 and ENGLISH_INDICATORS.search(text):
        logger.debug("[Normalizer] Phát hiện câu tiếng Anh, bỏ qua correction.")
        return text
    return None  # None = cần correction bình thường


# ─────────────────────────────────────────────────────────────────
# 5. Map tên bài nhạc phổ biến bị Whisper phiên âm sai
# ─────────────────────────────────────────────────────────────────
SONG_TITLE_MAP = {
    "quê tinh phô lớp":     "waiting for love",
    "quây tinh phô lớp":    "waiting for love",
    "quê tinh pho lớp":     "waiting for love",
    "uây tinh phô":          "waiting for love",
    "uây tinh pho":          "waiting for love",
    "lo khi trêu":          "lofi chill",
    "lo khi chiêu":         "lofi chill",
    "lo khi":               "lofi",
    "lo phi chiêu":         "lofi chill",
    "lo phi chill":         "lofi chill",
    "xếp ốp du":             "shape of you",
    "sếp ốp du":             "shape of you",
    "xép ốp du":             "shape of you",
    "ri míc":               "remix",
    "ri mích":              "remix",
    "ri mic":               "remix",
    "ê đê mờ":              "edm",
    "e đê em":              "edm",
    "bài muộn rồi sao mà còn": "muộn rồi mà sao còn",
    # Tiếng Anh bị phiên âm Việt
    "bờ lin ding lai":      "Blinding Lights",
    "blai ding lai":        "Blinding Lights",
    "bờ-lin-ding lai":      "Blinding Lights",
    "đi xpa xi tô":         "Despacito",
    "đê xpa xi tô":         "Despacito",
    "đê spa xi tô":         "Despacito",
    "chưa bao giờ erik":    "Chưa Bao Giờ Erik",
    "nơi này có anh sơn tùng": "Nơi Này Có Anh Sơn Tùng MTP",
    "mắt biếc phim":       "Mắt Biếc OST",
}


def _fix_music_title(text: str) -> str:
    """Sửa tên bài nhạc bị phiên âm sai trong lệnh 'bật bài X'."""
    # Bổ sung capture wake word bông ơi ở đầu để không bị bỏ sót
    m = re.match(r"^(bông ơi\s+)?(bật|mở|phát|play)\s+(?:bài|nhạc|bản nhạc)?\s*(.+)$", text, re.IGNORECASE)
    if not m:
        return text
    wake = m.group(1) or ""
    prefix = m.group(2)
    title  = m.group(3).strip().rstrip(".")
    for wrong, right in SONG_TITLE_MAP.items():
        if wrong in title or title == wrong:
            logger.info(f"[Normalizer] Song fix: \'{title}\' → \'{right}\'")
            try:
                print(f"  🎵 [Normalizer] Sửa tên bài: \'{title}\' → \'{right}\'")
            except UnicodeEncodeError:
                msg = f"  🎵 [Normalizer] Sửa tên bài: \'{title}\' → \'{right}\'"
                import sys
                enc = sys.stdout.encoding or 'utf-8'
                print(msg.encode(enc, errors='replace').decode(enc))
            return f"{wake}{prefix} nhạc {right}"
    return text


def normalize(raw_text: str) -> str:
    """
    Sửa lỗi và chuẩn hóa văn bản STT trước khi gửi Ollama.
    Input:  raw STT text (có thể sai âm, lẫn lộn)
    Output: corrected text sạch hơn
    """
    if not raw_text or not raw_text.strip():
        return raw_text

    original = raw_text.strip()
    text = original.lower()

    # Bước 0: Dọn dẹp rác do Whisper nghe nhầm tiếng ồn thành tiếng Anh (hallucinations)
    whisper_garbage = [
        "in seconds.", "in seconds", "thank you.", "thank you", 
        "thanks.", "thanks", "bye bye.", "bye bye", "bye.", "bye"
    ]
    for junk in whisper_garbage:
        if text.endswith(junk):
            text = text[:-len(junk)].strip()

    # Bỏ qua nếu là tiếng Anh thuần
    english_check = _detect_mixed_language(text)
    if english_check is not None:
        return text  # Không trả về original vì có thể đã bị dọn rác

    # Bước 1: Chuẩn hóa số
    text = _normalize_numbers(text)

    # Bước 2: Từ điển sửa lỗi cứng
    for wrong, right in WORD_CORRECTIONS.items():
        if wrong in text:
            text = text.replace(wrong, right)

    # Bước 3: Regex patterns
    for pattern, replacement in REGEX_PATTERNS:
        try:
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE).strip()
        except Exception:
            pass

    # Bước 4: Sửa tên bài nhạc (sau khi regex chuẩn hóa)
    text = _fix_music_title(text)

    # Bước 5: Dọn khoảng trắng thừa
    text = re.sub(r"\s+", " ", text).strip()
    # Bỏ dấu chấm câu lặp
    text = re.sub(r"([.!?])\1+", r"\1", text)

    # Log nếu có thay đổi
    if text != original.lower():
        logger.info(f"[Normalizer] '{original}' → '{text}'")
        try:
            print(f"  ✏️  [Normalizer] Sửa: '{original}' → '{text}'")
        except UnicodeEncodeError:
            msg = f"  ✏️  [Normalizer] Sửa: '{original}' → '{text}'"
            import sys
            enc = sys.stdout.encoding or 'utf-8'
            print(msg.encode(enc, errors='replace').decode(enc))

    return text
