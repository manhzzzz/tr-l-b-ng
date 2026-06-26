"""
Gold Price Handler - Tra giá vàng từ BTMC API (Bảo Tín Minh Châu).
Trả giá nhiều loại vàng real-time, không JS render.

BTMC API trả giá theo VNĐ/chỉ (1 chỉ = 3.75g = 1/10 lượng) → nhân 10 ra /lượng.
Lưu ý: DOJI/PNJ không có API công khai → chỉ dùng dữ liệu BTMC.
"""

import logging
import requests

logger = logging.getLogger(__name__)

BTMC_API = "https://btmc.vn/api/BTMCAPI/getpricebtmc?key=3kd8ub1llcg9t45hnoh8hmn7t5kc2v"
HEADERS  = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

# ── Từ khóa nhận diện query giá vàng ──────────────────────────────────────────
GOLD_TRIGGERS = [
    "giá vàng", "vàng sjc", "vàng 9999", "vàng 24k", "vàng pnj", "vàng doji",
    "vàng miếng", "vàng nhẫn", "giá vàng hôm nay", "vàng bao nhiêu",
    "giá vàng sjc", "giá nhẫn", "nhẫn 9999", "vàng rồng thăng long",
    "vàng trang sức", "các loại vàng", "bảng giá vàng", "vàng 99.9",
    "vàng 999", "vàng btmc", "vàng nữ trang",
]


def is_gold_query(query: str) -> bool:
    """Kiểm tra câu hỏi có phải về giá vàng không."""
    return any(t in query.lower() for t in GOLD_TRIGGERS)


def _fmt_trieu(raw_chi: str) -> str:
    """
    Chuyển raw /chỉ → triệu đồng/lượng (TTS-friendly).
    VD: '15900000' → '159 triệu'
    """
    try:
        luong = int(raw_chi) * 10          # /lượng
        trieu = luong / 1_000_000
        if trieu == int(trieu):
            return f"{int(trieu)} triệu"
        return f"{trieu:.1f} triệu"
    except Exception:
        return raw_chi


def _is_gold(name: str) -> bool:
    """Kiểm tra có phải vàng thật không (loại bỏ bạc, đồng...)."""
    n = name.upper()
    if "VÀNG" not in n and "GOLD" not in n and "NHẪN" not in n:
        return False
    if any(x in n for x in ["BẠC", "ĐỒNG", "PLATINUM", "PALLADIUM"]):
        return False
    return True


def get_gold_price(query: str) -> str | None:
    """
    Tra giá vàng từ BTMC API.
    Trả về câu trả lời tiếng Việt hoặc None nếu lỗi.
    """
    q = query.lower()
    want_nhan    = any(k in q for k in ["nhẫn", "nhan", "rồng thăng long"])
    want_sjc     = any(k in q for k in ["sjc", "miếng", "thỏi"])
    want_trang   = any(k in q for k in ["trang sức", "nữ trang", "999.9", "9999", "99.9", "btmc"])
    want_all     = any(k in q for k in ["các loại", "bảng giá", "tất cả"]) or \
                   (not want_nhan and not want_sjc and not want_trang)

    try:
        resp = requests.get(BTMC_API, headers=HEADERS, timeout=7)
        resp.raise_for_status()
        items = resp.json()["DataList"]["Data"]

        sjc_buy  = sjc_sell  = sjc_time  = None
        nhan_buy = nhan_sell = nhan_time = None
        ts999_buy = ts999_sell = ts999_time = None  # Trang sức 999.9
        ts99_buy  = ts99_sell  = ts99_time  = None  # Trang sức 99.9

        for item in items:
            for k, v in item.items():
                if not k.startswith("@n_"):
                    continue
                row  = k[3:]
                name = v.upper()
                pb   = item.get(f"@pb_{row}", "")
                ps   = item.get(f"@ps_{row}", "")
                dt   = item.get(f"@d_{row}",  "")

                if not pb or not ps or ps == "0" or not _is_gold(name):
                    continue

                if sjc_buy is None and "VÀNG MIẾNG SJC" in name:
                    sjc_buy, sjc_sell, sjc_time = pb, ps, dt

                if nhan_buy is None and "NHẪN TRÒN TRƠN" in name:
                    nhan_buy, nhan_sell, nhan_time = pb, ps, dt

                if ts999_buy is None and "999.9" in name and "TRANG SỨC" in name:
                    ts999_buy, ts999_sell, ts999_time = pb, ps, dt

                if ts99_buy is None and "99.9" in name and "TRANG SỨC" in name and "999.9" not in name:
                    ts99_buy, ts99_sell, ts99_time = pb, ps, dt

            # Dừng sớm nếu đã có đủ
            if sjc_buy and nhan_buy and ts999_buy and ts99_buy:
                break

        # ── Tạo câu trả lời ──────────────────────────────────────────────────
        parts = []
        update_time = sjc_time or nhan_time or ts999_time or "hôm nay"

        if (want_sjc or want_all) and sjc_buy:
            parts.append(
                f"Vàng miếng SJC: mua {_fmt_trieu(sjc_buy)} / bán {_fmt_trieu(sjc_sell)} đồng/lượng"
            )
        if (want_nhan or want_all) and nhan_buy:
            parts.append(
                f"Vàng nhẫn Rồng Thăng Long: mua {_fmt_trieu(nhan_buy)} / bán {_fmt_trieu(nhan_sell)} đồng/lượng"
            )
        if (want_trang or want_all) and ts999_buy:
            parts.append(
                f"Vàng trang sức 999.9: mua {_fmt_trieu(ts999_buy)} / bán {_fmt_trieu(ts999_sell)} đồng/lượng"
            )
        if (want_trang or want_all) and ts99_buy:
            parts.append(
                f"Vàng trang sức 99.9: mua {_fmt_trieu(ts99_buy)} / bán {_fmt_trieu(ts99_sell)} đồng/lượng"
            )

        if not parts:
            return None

        reply = (
            f"Dạ, bảng giá vàng Bảo Tín Minh Châu cập nhật lúc {update_time}:\n"
            + "\n".join(f"- {p}" for p in parts)
            + "\nNguồn: BTMC anh nhé."
        )
        logger.info(f"[Gold] {reply}")
        return reply

    except requests.RequestException as e:
        logger.error(f"[Gold] Lỗi kết nối BTMC: {e}")
        return None
    except Exception as e:
        logger.error(f"[Gold] Lỗi xử lý: {e}")
        return None
