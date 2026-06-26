"""
Math Handler - Tính toán biểu thức toán học từ câu nói tiếng Việt.
Tránh nhờ Ollama tính toán (hay bị sai).
"""

import re
import logging

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────
# Bảng chuyển đổi số tiếng Việt → số nguyên
# ──────────────────────────────────────────────
_ONES = {
    "không": 0, "một": 1, "hai": 2, "ba": 3, "bốn": 4,
    "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9,
    # Biến thể thông tục
    "lăm": 5,   # "ba mươi lăm" = 35
    "mốt": 1,   # "hai mươi mốt" = 21
    "tư":  4,   # "hai mươi tư" = 24
}
_MULTIPLIERS = {
    "mươi": 10, "mười": 10,
    "trăm": 100,
    "nghìn": 1_000, "ngàn": 1_000,
    "triệu": 1_000_000,
    "tỷ": 1_000_000_000,
}

# Toán tử
_OPERATORS = {
    "cộng": "+", "thêm": "+", "thêm vào": "+",
    "trừ": "-",  "bớt": "-",  "trừ đi": "-",
    "nhân": "*", "lần": "*",  "nhân với": "*",
    "chia": "/", "chia cho": "/",
    "chia lấy dư": "%", "modulo": "%",
    "lũy thừa": "**", "mũ": "**", "bình phương": "**2",
}

# Từ kết thúc câu hỏi
_QUESTION_ENDINGS = [
    "bằng mấy", "là bao nhiêu", "bằng bao nhiêu",
    "được bao nhiêu", "ra bao nhiêu", "bằng", "là mấy",
]


def _get_word_value(word: str) -> float | None:
    if word in _ONES:
        return float(_ONES[word])
    try:
        return float(word.replace(",", "."))
    except ValueError:
        return None


def _vi_to_number(text: str) -> float | None:
    """Chuyển chuỗi số tiếng Việt sang số thực. Trả None nếu không parse được."""
    text = text.strip().lower()
    # Thử parse trực tiếp số (ký tự số)
    try:
        return float(text.replace(",", "."))
    except ValueError:
        pass

    # Loại từ thừa
    text = re.sub(r'\b(lẻ|và|phẩy)\b', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()

    words = text.split()
    if not words:
        return None

    total = 0
    current = 0  # số đang xây dựng trong nhóm hiện tại
    has_value = False

    i = 0
    while i < len(words):
        w = words[i]

        # Thử xem w có phải số trực tiếp (ví dụ "5" hoặc "5.5") không
        is_num = False
        val_num = 0.0
        try:
            val_num = float(w.replace(",", "."))
            is_num = True
        except ValueError:
            pass

        if is_num:
            current += val_num
            has_value = True

        elif w in _ONES:
            # Số đơn vị
            val = _ONES[w]
            current += val
            has_value = True

        elif w in ("mươi", "mười"):
            # Hàng chục: kiểm tra từ liền trước
            prev_val = _get_word_value(words[i - 1]) if i > 0 else None
            if prev_val is not None and prev_val > 1 and prev_val < 10:
                # "hai mươi", "ba mươi", "2 mươi"... — từ trước đã được cộng vào current
                current = current - prev_val + prev_val * 10
            else:
                # "mười" standalone (10) hoặc "mười một"...
                current += 10
            has_value = True

        elif w == "trăm":
            if current == 0:
                current = 1
            current *= 100
            has_value = True

        elif w in ("nghìn", "ngàn"):
            if current == 0:
                current = 1
            total += current * 1_000
            current = 0
            has_value = True

        elif w == "triệu":
            if current == 0:
                current = 1
            total += current * 1_000_000
            current = 0
            has_value = True

        elif w == "tỷ":
            if current == 0:
                current = 1
            total += current * 1_000_000_000
            current = 0
            has_value = True

        else:
            # Từ không nhận ra → fail
            return None

        i += 1

    total += current
    return float(total) if has_value else None


def _number_to_vi(n: float) -> str:
    """Chuyển số sang chuỗi đọc tiếng Việt tự nhiên (không đọc từng chữ số)."""
    if isinstance(n, float):
        n = round(n, 3)
    if n == int(n):
        n = int(n)
        return _int_to_vi(n)
    # Số thập phân: đọc phần nguyên + phần lẻ (làm tròn tối đa 3 chữ số)
    int_part = int(n)
    dec_str = f"{n:.3f}".rstrip('0').split('.')[1]
    return f"{_int_to_vi(int_part)} phẩy {_int_to_vi(int(dec_str))}"


def _int_to_vi(n: int) -> str:
    """Chuyển số nguyên sang tiếng Việt."""
    if n < 0:
        return "âm " + _int_to_vi(-n)
    if n == 0:
        return "không"

    ONES_VN = ["", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
    TENS_VN  = ["", "mười", "hai mươi", "ba mươi", "bốn mươi", "năm mươi",
                "sáu mươi", "bảy mươi", "tám mươi", "chín mươi"]

    def _below_1000(num: int) -> str:
        h = num // 100
        t = (num % 100) // 10
        o = num % 10
        parts = []
        if h:
            parts.append(f"{ONES_VN[h]} trăm")
        if t:
            parts.append(TENS_VN[t])
            if o:
                if o == 1 and t > 1:
                    parts.append("mốt")
                elif o == 5:
                    parts.append("lăm")
                elif o == 4 and t > 1:
                    parts.append("tư")
                else:
                    parts.append(ONES_VN[o])
        elif o:
            parts.append(("lẻ " if h else "") + ONES_VN[o])
        return " ".join(parts).replace("  ", " ")

    result = ""
    if n >= 1_000_000_000:
        result += _int_to_vi(n // 1_000_000_000) + " tỷ "
        n %= 1_000_000_000
    if n >= 1_000_000:
        result += _int_to_vi(n // 1_000_000) + " triệu "
        n %= 1_000_000
    if n >= 1_000:
        result += _int_to_vi(n // 1_000) + " nghìn "
        n %= 1_000
    if n > 0:
        result += _below_1000(n)
    return result.strip()


def detect_math(text: str) -> str | None:
    """
    Phát hiện và tính toán biểu thức toán học trong câu tiếng Việt.
    Trả về chuỗi kết quả (TTS-friendly) hoặc None nếu không phải biểu thức toán.
    """
    t = text.lower().strip().rstrip(".")

    # Loại từ đầu câu không cần thiết
    t = re.sub(r'^(bông ơi|bống ơi|ơi bông|này bông|bông|bống)\s*', '', t)
    t = re.sub(r'^(cho tôi biết|cho biết|tính cho tôi|tính giúp|tính|hỏi)\s*', '', t)

    # Loại từ cuối câu hỏi
    for ending in _QUESTION_ENDINGS:
        t = re.sub(r'\s*' + re.escape(ending) + r'\s*$', '', t)
    t = t.strip()

    # ── Normalize ký hiệu toán học → từ tiếng Việt ──────────────────
    t = re.sub(r'(\d)\s*\^\s*(\d)', r'\1 mũ \2', t)           # 2^8  → "2 mũ 8"
    t = re.sub(r'(\d)\s*\*\*\s*(\d)', r'\1 mũ \2', t)         # 2**8 → "2 mũ 8"
    t = re.sub(r'(\d)\s*\*\s*(\d)', r'\1 nhân \2', t)         # 2*3  → "2 nhân 3"
    t = re.sub(r'(\d)\s+x\s+(\d)', r'\1 nhân \2', t)          # 2 x 3 → "2 nhân 3"
    t = re.sub(r'(\d)x(\d)', r'\1 nhân \2', t)                # 2x3 → "2 nhân 3"
    t = re.sub(r'(\d)\s*\+\s*(\d)', r'\1 cộng \2', t)         # 2+3  → "2 cộng 3"
    t = re.sub(r'(\d)\s*-\s*(\d)', r'\1 trừ \2', t)           # 5-3  → "5 trừ 3"
    t = re.sub(r'(\d)\s*/\s*(\d)', r'\1 chia \2', t)          # 6/3  → "6 chia 3"
    t = re.sub(r'(\d)\s*%\s*(\d)', r'\1 chia lấy dư \2', t)   # 7%3  → "7 chia lấy dư 3"
    # ─────────────────────────────────────────────────────────────────

    # Sắp xếp các toán tử theo độ dài giảm dần để tránh thay thế một phần
    sorted_ops = sorted(_OPERATORS.items(), key=lambda x: -len(x[0]))
    
    # Kiểm tra xem câu có chứa bất kỳ toán tử nào không
    has_operator = False
    for op_text, _ in sorted_ops:
        if op_text in t:
            has_operator = True
            break
            
    if not has_operator:
        return None

    # Thay thế toàn bộ từ khóa toán tử thành ký tự toán tử chuẩn
    for op_text, op_symbol in sorted_ops:
        t = t.replace(op_text, f" {op_symbol} ")

    # Tách các toán tử và toán hạng bằng regex
    op_regex = re.compile(r'(\*\*|\+|-|\*|/|%)')
    parts = op_regex.split(t)
    
    parsed_operands = []
    spoken_parts = []
    
    for idx, part in enumerate(parts):
        part = part.strip()
        if idx % 2 == 0:  # Toán hạng
            if not part:
                return None
            num = _vi_to_number(part)
            if num is None:
                return None
            parsed_operands.append(num)
            spoken_parts.append(_number_to_vi(num))
        else:  # Toán tử
            spoken_op = {
                "+": "cộng", "-": "trừ", "*": "nhân", "/": "chia", 
                "%": "chia lấy dư", "**": "mũ", "** 2": "bình phương"
            }.get(part, part)
            spoken_parts.append(spoken_op)

    # Tạo biểu thức để eval
    eval_expr_parts = []
    op_idx = 0
    for idx, part in enumerate(parts):
        part = part.strip()
        if idx % 2 == 0:
            eval_expr_parts.append(str(parsed_operands[op_idx]))
            op_idx += 1
        else:
            eval_expr_parts.append(part)
            
    eval_expr = "".join(eval_expr_parts)
    
    # Kiểm tra chia cho không trước khi eval
    for idx, part in enumerate(parts):
        if part.strip() in ("/", "%") and idx + 1 < len(parts):
            next_num = _vi_to_number(parts[idx+1].strip())
            if next_num == 0:
                return "Dạ, không thể chia cho không ạ."

    try:
        result = eval(eval_expr, {"__builtins__": {}}, {})
    except Exception as e:
        logger.warning(f"[Math] Lỗi tính toán: {e}")
        return None

    # Format kết quả
    result_vi = _number_to_vi(result)
    spoken_expression = " ".join(spoken_parts)

    return f"Dạ, {spoken_expression} bằng {result_vi} ạ."
