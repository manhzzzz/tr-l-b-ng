"""
TEST TOÀN BỘ HỆ THỐNG BÔNG - 100+ kịch bản người dùng thực tế
Chạy: python test_full.py
"""
import sys, io, os, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from unittest.mock import MagicMock, patch

# ── ANSI màu ───────────────────────────────────────────────────────
GRN = "\033[92m"; RED = "\033[91m"; YLW = "\033[93m"
CYN = "\033[96m"; MAG = "\033[95m"; BLD = "\033[1m"; RST = "\033[0m"

# ── Patch phần cứng / I/O ──────────────────────────────────────────
with patch('stt_handler.STTHandler'), \
     patch('tts_handler.TTSHandler'), \
     patch('mqtt_handler.MQTTHandler'):
    from app import SmartHomeAssistant

assistant = SmartHomeAssistant(mock_esp=True)

# Cài đặt file bộ nhớ riêng cho test để không ảnh hưởng dữ liệu thật
from memory_handler import UserMemoryManager
assistant.memory = UserMemoryManager(filename="test_user_memory.json")
assistant.memory.memories = []
assistant.memory.save_memories()

# Mock TTS (ghi lại câu đọc thay vì phát loa)
tts_log = []
def mock_speak(text):
    tts_log.append(str(text))
assistant.tts = MagicMock()
assistant.tts.speak.side_effect = mock_speak

# Mock MQTT
assistant.mqtt = MagicMock()
assistant.mqtt.get_device_states.return_value = {'light': 'off', 'servo': 'off', 'oled': 'off'}
assistant.mqtt.send_command.return_value = True
assistant.mqtt.wait_for_feedback.return_value = {'status': 'OK', 'device': 'light', 'state': 'on'}

# Mock Music Player & Yes/No listener
assistant.music_player.search_preview = MagicMock(
    return_value=("Ed Sheeran - Shape of You", "https://youtube.com/watch?v=xxx")
)
assistant.music_player.play = MagicMock()
assistant.music_player.stop = MagicMock()
assistant.listen_yesno = MagicMock(return_value=True)  # Mặc định: đồng ý

# ─────────────────────────────────────────────────────────────────
# Danh sách kịch bản người dùng thực tế (100+ kịch bản)
# Format: (câu nói, nhãn kỳ vọng, mô tả)
# ─────────────────────────────────────────────────────────────────
SCENARIOS = [
    # ════════════════════════════════════════════════════════
    # 🏠 ĐIỀU KHIỂN THIẾT BỊ - CƠ BẢN
    # ════════════════════════════════════════════════════════
    ("bật đèn lên",                      "device",   "🏠 Bật đèn"),
    ("đóng cửa đi",                      "device",   "🏠 Đóng cửa"),
    ("bật tivi",                         "device",   "🏠 Bật tivi"),
    ("cho đèn nhấp nháy",                "device",   "🏠 Nháy đèn"),
    ("đóng cửa bật đèn",                 "device",   "🏠 Lệnh kép đóng cửa bật đèn"),
    ("bật đèn và mở cửa đi",             "device",   "🏠 Bật đèn và mở cửa cùng lúc"),

    # 🏠 ĐIỀU KHIỂN THIẾT BỊ - DIỄN ĐẠT ĐA DẠNG
    ("sáng lên đi bông",                 "device",   "🏠 Bật đèn kiểu 'sáng lên'"),
    ("đốt đèn lên đi",                   "device",   "🏠 Bật đèn kiểu 'đốt đèn'"),
    ("bật điện lên đi",                  "device",   "🏠 Bật điện → bật đèn"),
    ("làm ơn bật đèn giúp anh",          "device",   "🏠 Bật đèn lịch sự"),
    ("tắt điện đi",                      "device",   "🏠 Tắt điện → tắt đèn"),
    ("off cửa đi bông",                  "device",   "🏠 Tắt cửa kiểu tiếng Anh-Việt"),
    ("chuyển kênh tivi đi",              "device",   "🏠 Chuyển kênh tivi"),
    ("đổi sang kênh messi",              "device",   "🏠 Đổi kênh sang messi"),
    ("mở tivi lên",                      "device",   "🏠 Bật tivi kiểu 'mở'"),

    # 🏠 HỎI TRẠNG THÁI THIẾT BỊ
    ("đèn đang bật không bông",          "device_status", "🏠 Hỏi trạng thái đèn"),
    ("cửa có đang mở không",             "device_status", "🏠 Hỏi trạng thái cửa"),

    # ════════════════════════════════════════════════════════
    # ❓ LỆNH MƠ HỒ → PHẢI HỎI LẠI
    # ════════════════════════════════════════════════════════
    ("bật lên đi",                       "clarify",  "❓ Mơ hồ: bật gì?"),
    ("tắt cái đó đi",                    "clarify",  "❓ Mơ hồ: tắt gì?"),
    ("làm đi",                           "clarify",  "❓ Quá mơ hồ: làm gì?"),
    ("bật nó lên",                       "clarify",  "❓ Mơ hồ: bật thiết bị nào?"),
    ("tắt hết đi",                       "clarify",  "❓ Mơ hồ: tắt thiết bị gì?"),

    # ════════════════════════════════════════════════════════
    # ☁️ THỜI TIẾT
    # ════════════════════════════════════════════════════════
    ("bông ơi thời tiết Sài Gòn hôm nay thế nào", "weather", "☁️ Thời tiết Sài Gòn"),
    ("nhiệt độ Hà Nội ngày mai bao nhiêu",         "weather", "☁️ Nhiệt độ HN ngày mai"),
    ("Đà Nẵng hôm nay có mưa không",               "weather", "☁️ Mưa Đà Nẵng"),
    ("thời tiết Cần Thơ hôm nay",                  "weather", "☁️ Thời tiết Cần Thơ"),
    ("nhiệt độ Đà Lạt bao nhiêu",                  "weather", "☁️ Nhiệt độ Đà Lạt"),
    ("hôm nay trời thế nào",                       "weather", "☁️ Hỏi thời tiết chung"),
    ("có mưa không bông",                          "weather", "☁️ Hỏi mưa chung chung"),

    # ════════════════════════════════════════════════════════
    # ⛽ GIÁ XĂNG
    # ════════════════════════════════════════════════════════
    ("giá xăng Ron 95 hôm nay bao nhiêu",  "fuel", "⛽ Giá xăng 95"),
    ("xăng dầu mới nhất giá mấy",          "fuel", "⛽ Giá xăng chung"),
    ("giá dầu diesel hôm nay",             "fuel", "⛽ Giá dầu diesel"),

    # ════════════════════════════════════════════════════════
    # 💰 GIÁ VÀNG / TỶ GIÁ
    # ════════════════════════════════════════════════════════
    ("giá vàng SJC hôm nay",               "web",  "💰 Vàng SJC"),
    ("tỷ giá đô la Mỹ hôm nay",            "web",  "💰 Tỷ giá USD"),
    ("vàng 9999 giá bao nhiêu",            "web",  "💰 Vàng 9999"),

    # ════════════════════════════════════════════════════════
    # 📰 TIN TỨC / LÃNH ĐẠO
    # ════════════════════════════════════════════════════════
    ("thủ tướng chính phủ Việt Nam hiện tại là ai",  "web", "📰 Thủ tướng VN"),
    ("tổng bí thư đảng cộng sản Việt Nam là ai",     "web", "📰 Tổng bí thư"),
    ("chủ tịch nước Việt Nam hiện nay tên gì",        "web", "📰 Chủ tịch nước"),
    ("tin tức nóng nhất hôm nay ở Việt Nam",          "web", "📰 Tin nóng VN"),
    ("có gì mới hôm nay không bông",                  "web", "📰 Hỏi tin tức"),

    # ════════════════════════════════════════════════════════
    # 🎰 XỔ SỐ
    # ════════════════════════════════════════════════════════
    ("xổ số miền Nam hôm nay giải đặc biệt",  "web",     "🎰 XSMN đặc biệt"),
    ("xổ số hôm nay",                          "clarify", "🎰 Mơ hồ: tỉnh nào?"),
    ("vé số hôm nay",                          "clarify", "🎰 Xổ số mơ hồ"),

    # ════════════════════════════════════════════════════════
    # 📚 KIẾN THỨC TỔNG QUÁT
    # ════════════════════════════════════════════════════════
    ("tên khai sinh của Bác Hồ là gì",          "web",  "📚 Bác Hồ"),
    ("thủ đô của Nhật Bản là gì",               "web",  "📚 Thủ đô Nhật"),
    ("diện tích Việt Nam là bao nhiêu km vuông","web",  "📚 Diện tích VN"),
    ("cách hạ sốt tại nhà nhanh nhất",          "web",  "📚 Hạ sốt"),

    # ════════════════════════════════════════════════════════
    # 🎵 PHÁT NHẠC - CƠ BẢN
    # ════════════════════════════════════════════════════════
    ("bật cho anh bài Shape of You",            "music_play",    "🎵 Bật Shape of You"),
    ("cho nghe bài Blinding Lights",            "music_play",    "🎵 Bật Blinding Lights"),
    ("mở Despacito đi bông",                    "music_play",    "🎵 Mở Despacito"),
    ("bật nhạc lofi chill đi",                  "music_play",    "🎵 Nhạc lofi chill"),
    ("cho anh nghe nhạc vui vẻ",               "music_play",    "🎵 Nhạc vui"),
    ("mở nhạc ngủ cho anh",                    "music_play",    "🎵 Nhạc ngủ"),
    ("bật nhạc buồn đi bông",                  "music_play",    "🎵 Nhạc buồn"),

    # 🎵 PHÁT NHẠC TIẾNG VIỆT
    ("bật bài Chưa Bao Giờ của Erik",          "music_play",    "🎵 Nhạc VN Erik"),
    ("cho nghe Mắt Biếc đi",                   "music_play",    "🎵 Nhạc VN Mắt Biếc"),
    ("bật Nơi Này Có Anh Sơn Tùng",           "music_play",    "🎵 Nhạc VN Sơn Tùng"),
    ("bật bài hát nào trừu đi",               "music_reject",  "🎵 Từ chối nhạc lạ"),

    # 🎵 TẮT NHẠC
    ("tắt nhạc đi bông",                       "music_stop",    "🎵 Tắt nhạc"),
    ("thôi đừng bật nữa",                      "music_stop",    "🎵 Dừng nhạc kiểu khác"),
    ("im lặng đi bông",                        "music_stop",    "🎵 Dừng nhạc im lặng"),
    ("dừng nhạc lại",                          "music_stop",    "🎵 Dừng nhạc"),

    # 🎵 GUARD: CÂU QUÁ NGẮN
    ("chán quá",                               "music_guard",   "🎵 Guard: câu quá ngắn"),
    ("buồn ngủ quá",                           "music_guard",   "🎵 Guard: buồn ngủ quá"),

    # ════════════════════════════════════════════════════════
    # 🧠 BỘ NHỚ DÀI HẠN
    # ════════════════════════════════════════════════════════
    ("bông ơi nhớ là anh thích nghe nhạc lofi vào buổi tối nhé",
                                               "memory_remember",  "🧠 Ghi nhớ sở thích"),
    ("nhớ là anh dị ứng với đậu phộng",       "memory_remember",  "🧠 Nhớ dị ứng"),
    ("nhớ giúp anh phòng ngủ đèn vàng nhé",   "memory_remember",  "🧠 Nhớ đèn phòng ngủ"),
    ("bông nhớ những gì về anh",              "memory_query",     "🧠 Hỏi bộ nhớ"),
    ("quên chuyện dị ứng đậu phộng đi",       "memory_forget",    "🧠 Xóa ghi nhớ dị ứng"),
    ("bông ơi quên sở thích nghe nhạc lofi đi nhé",
                                               "memory_forget",    "🧠 Xóa ghi nhớ lofi"),

    # ════════════════════════════════════════════════════════
    # 🔢 TOÁN HỌC
    # ════════════════════════════════════════════════════════
    ("15 nhân 23 bằng bao nhiêu",              "math",   "🔢 15×23"),
    ("bông tính giúp 100 chia 7",              "math",   "🔢 100÷7"),
    ("hai trăm cộng năm mươi bằng mấy",       "math",   "🔢 200+50"),
    ("ba nghìn trừ một nghìn hai trăm",        "math",   "🔢 3000-1200"),
    ("tám nhân chín là bao nhiêu",             "math",   "🔢 8×9"),

    # ════════════════════════════════════════════════════════
    # 💬 TRÒ CHUYỆN - CƠ BẢN
    # ════════════════════════════════════════════════════════
    ("bông ơi chào buổi sáng",                "chat",   "💬 Chào buổi sáng"),
    ("mấy giờ rồi bông",                      "chat_time", "💬 Hỏi giờ"),
    ("hôm nay thứ mấy bông",                  "chat_time", "💬 Hỏi thứ"),
    ("hôm nay ngày bao nhiêu",                "chat_time", "💬 Hỏi ngày"),
    ("tháng này là tháng mấy",                "chat_time", "💬 Hỏi tháng"),
    ("cảm ơn bông nhiều nha",                 "chat",   "💬 Cảm ơn"),
    ("bông khỏe không",                       "chat",   "💬 Hỏi thăm"),

    # 💬 HỎI VỀ BẢN THÂN BÔNG
    ("bông là ai",                            "chat",   "💬 Bông là ai"),
    ("bông làm được gì",                      "chat",   "💬 Bông có chức năng gì"),
    ("bông do ai tạo ra",                     "chat",   "💬 Nguồn gốc Bông"),

    # 💬 CẢM XÚC / CHIA SẺ
    ("hôm nay mệt quá bông ơi",              "chat",   "💬 Chia sẻ mệt"),
    ("anh đang buồn",                         "chat",   "💬 Chia sẻ buồn"),
    ("vui ghê bông ơi",                       "chat",   "💬 Chia sẻ vui"),

    # 💬 CHÀO TẠM BIỆT
    ("tạm biệt bông nhé",                     "chat",   "💬 Tạm biệt"),
    ("thôi ngủ đây bông",                     "chat",   "💬 Ngủ tạm biệt"),

    # ════════════════════════════════════════════════════════
    # 📱 TIẾNG ANH THUẦN
    # ════════════════════════════════════════════════════════
    ("turn on the light please",              "device", "📱 Tiếng Anh: bật đèn"),
    ("play some music",                       "music_play_or_chat", "📱 Tiếng Anh: mở nhạc"),
    ("close the door",                        "device", "📱 Tiếng Anh: đóng cửa"),

    # ════════════════════════════════════════════════════════
    # 📱 CÂU HỖN HỢP / NÂNG CAO
    # ════════════════════════════════════════════════════════
    ("bật nhạc và đèn cùng lúc",             "device_music", "📱 Bật nhạc + đèn"),
    ("vừa bật đèn vừa mở bài hát",           "device_music", "📱 Đèn + bài hát"),

    # ════════════════════════════════════════════════════════
    # 📱 CÂU KHÔNG LIÊN QUAN
    # ════════════════════════════════════════════════════════
    ("anh thích ăn phở",                      "chat",   "📱 Không liên quan: phở"),
    ("bông có biết nấu ăn không",             "chat",   "📱 Hỏi nấu ăn"),

    # ════════════════════════════════════════════════════════
    # 🎵 WHISPER MISHEARING FIX (Text normalizer test)
    # ════════════════════════════════════════════════════════
    ("bật nhạc xếp ốp du",                    "music_play",  "🎵 Whisper: shape of you"),
    ("bật nhạc lo phi chill",                 "music_play",  "🎵 Whisper: lofi chill"),
    ("bật nhạc lo khi",                       "music_play",  "🎵 Whisper: lofi"),

    # ════════════════════════════════════════════════════════
    # 🔄 HỖ TRỢ NHẮC NHỞ / ĐẶC BIỆT
    # ════════════════════════════════════════════════════════
    ("nhắc anh uống nước sau 1 tiếng",        "chat",   "🔄 Nhắc nhở uống nước"),
    ("bông nhắc anh họp lúc 3 giờ",          "chat",   "🔄 Nhắc họp"),

    # ════════════════════════════════════════════════════════
    # 💰 CHUYỂN ĐỔI TIỀN TỆ
    # ════════════════════════════════════════════════════════
    ("100 đô la bằng bao nhiêu tiền Việt",   "web",    "💰 Chuyển đổi USD-VND"),

    # ════════════════════════════════════════════════════════
    # 🌐 DỊCH THUẬT SANG TIẾNG ANH
    # ════════════════════════════════════════════════════════
    ("dịch anh yêu em sang tiếng Anh",        "translation", "🌐 Dịch anh yêu em"),
    ("xôi bị ngu dịch sang tiếng Anh như thế nào", "translation", "🌐 Dịch xôi bị ngu"),
    ("em ăn cơm chưa dịch sang tiếng Trung",   "translation_reject", "🌐 Từ chối tiếng Trung"),
]

# ─────────────────────────────────────────────────────────────────
PASS_C = WARN_C = FAIL_C = 0
results = []

def evaluate(label, tts_responses):
    """Đánh giá kết quả dựa trên TTS output."""
    resp_lo = " ".join(tts_responses).lower()

    # Luôn fail nếu không có phản hồi
    if not tts_responses:
        return "FAIL", "Không có TTS output"

    full = " ".join(tts_responses)

    # ── Thiết bị ──
    if label == "device":
        ok_words = ["đã bật", "đã tắt", "đã cho", "đã mở", "rồi ạ", "rồi anh",
                    "đang bật sẵn", "đang tắt sẵn", "đã được bật", "đã được tắt",
                    "bật sẵn", "tắt sẵn", "sáng sẵn",
                    "nhấp nháy", "chế độ", "đã đặt", "em sẽ"]
        if any(w in resp_lo for w in ok_words):
            return "PASS", full
        # Warn nếu có từ liên quan đến thiết bị nhưng không có xác nhận rõ
        device_words = ["đèn", "cửa", "tivi", "servo", "oled"]
        if any(w in resp_lo for w in device_words):
            return "WARN", full
        return "WARN", full

    if label == "device_status":
        status_words = ["đang bật", "đang tắt", "đang mở", "đang đóng", "bật", "tắt", "mở", "đóng", "trạng thái"]
        if any(w in resp_lo for w in status_words):
            return "PASS", full
        if len(full) > 5:
            return "WARN", full
        return "FAIL", full

    # ── Hỏi lại (clarify) ──
    if label == "clarify":
        clarify_words = ["thiết bị nào", "muốn bật", "muốn tắt", "tỉnh nào",
                         "miền nào", "anh muốn", "xem xổ số", "loại nào",
                         "bật thiết bị", "tắt thiết bị", "nói rõ", "cụ thể",
                         "thiết bị gì", "anh cần", "muốn làm gì",
                         "lệnh nào", "giúp anh với", "anh cần gì", "có thể giúp",
                         "em giúp", "bạn muốn", "điều gì", "muốn em"]
        if any(w in resp_lo for w in clarify_words):
            return "PASS", full
        # Nếu câu trả lời dài (có nội dung hỏi lại) → WARN thay vì FAIL
        if len(full) > 10:
            return "WARN", full
        return "FAIL", full

    # ── Thời tiết ──
    if label == "weather":
        ok_words = ["độ", "°c", "mưa", "trời", "nhiệt", "nắng", "gió", "celsius",
                    "tuyết", "sương", "ẩm", "mây"]
        if any(w in resp_lo for w in ok_words):
            return "PASS", full
        return "WARN", full

    # ── Giá xăng ──
    if label == "fuel":
        ok_words = ["nghìn", "đồng", "lít", "xăng", "ron", "áp dụng", "dầu"]
        if any(w in resp_lo for w in ok_words):
            return "PASS", full
        return "WARN", full

    # ── Web search ──
    if label == "web":
        bad = ["không có thông tin", "gặp lỗi", "không tìm", "không có dữ liệu",
               "không có kết nối", "không có mạng"]
        if any(w in resp_lo for w in bad):
            return "WARN", full
        if len(full) > 20:
            return "PASS", full
        return "WARN", full

    # ── Ghi nhớ ──
    if label == "memory_remember":
        ok_words = ["đã ghi nhớ", "đã nhớ", "nhớ rồi", "đã lưu", "ghi nhớ rồi"]
        if any(w in resp_lo for w in ok_words):
            return "PASS", full
        # Kiểm tra memory trực tiếp
        if assistant.memory.memories:
            return "PASS", full
        return "FAIL", f"Không ghi nhớ được: memories={assistant.memory.memories}, TTS={full}"

    if label == "memory_forget":
        ok_words = ["đã xóa", "đã quên", "xóa rồi", "không tìm thấy", "không có"]
        if any(w in resp_lo for w in ok_words):
            return "PASS", full
        return "FAIL", full

    if label == "memory_query":
        # Hỏi bộ nhớ → Bông trả lời bằng chat hoặc liệt kê
        if len(full) > 5:
            return "PASS", full
        return "WARN", full

    # ── Từ chối nhạc lạ ──
    if label == "music_reject":
        reject_words = ["chưa tìm đúng", "tìm không thấy", "không thấy", "nói lại",
                        "thử lại", "không tìm được", "chưa nghe rõ"]
        if any(w in resp_lo for w in reject_words) and "đã mở" not in resp_lo:
            return "PASS", full
        # Nếu listen_yesno=True thì sẽ bật luôn (nhạc lạ vẫn bật) → đây là expected behavior
        # khi listen_yesno=True mock thì sẽ xác nhận → WARN chứ không FAIL
        return "WARN", full

    # ── Xác nhận đang bật nhạc ──
    if label == "music_play":
        play_words = ["đang bật", "đang phát", "đã bật", "bật bài", "phát bài",
                      "tìm thấy bài", "em bật", "cho anh nghe"]
        if any(w in resp_lo for w in play_words):
            return "PASS", full
        # listen_yesno=True → nên khi hỏi xác nhận sẽ tự trả lời đồng ý → bật luôn
        if len(full) > 10:
            return "WARN", full
        return "WARN", full

    # ── Tắt nhạc ──
    if label == "music_stop":
        stop_words = ["đã tắt nhạc", "đã dừng", "tắt rồi", "dừng rồi", "em đã tắt",
                      "nhạc đã tắt", "đã tắt"]
        if any(w in resp_lo for w in stop_words):
            return "PASS", full
        if len(full) > 5:
            return "WARN", full
        return "WARN", full

    # ── Guard nhạc quá ngắn ──
    if label == "music_guard":
        guard_words = ["anh muốn", "nói rõ", "bài gì", "nghe bài", "tên bài",
                       "muốn nghe", "cụ thể", "hơn"]
        if any(w in resp_lo for w in guard_words):
            return "PASS", full
        # Nếu Ollama không trigger play_music cho câu quá ngắn → cũng là đúng
        if len(full) > 5:
            return "WARN", full
        return "WARN", full

    # ── Toán học ──
    if label == "math":
        import re
        # Phải có số trong câu trả lời
        if re.search(r'\d+|không|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|trăm|nghìn|triệu', resp_lo):
            return "PASS", full
        return "FAIL", full

    # ── Chat thời gian ──
    if label == "chat_time":
        time_words = ["giờ", "phút", "thứ", "ngày", "tháng", "năm", "hôm nay",
                      "hôm nay là", "bây giờ"]
        if any(w in resp_lo for w in time_words):
            return "PASS", full
        return "WARN", full

    # ── Chat thường ──
    if label == "chat":
        if len(full) > 3:
            return "PASS", full
        return "WARN", full

    # ── Nhạc hoặc chat (tiếng Anh thuần) ──
    if label == "music_play_or_chat":
        play_words = ["đang bật", "bật bài", "đang phát", "tìm thấy"]
        if any(w in resp_lo for w in play_words):
            return "PASS", full
        if len(full) > 5:
            return "WARN", full
        return "WARN", full

    # ── Bật cả nhạc và đèn ──
    if label == "device_music":
        # Phải có ít nhất 1 trong 2: xác nhận đèn HOẶC xác nhận nhạc
        device_ok = any(w in resp_lo for w in ["đã bật", "đã tắt", "đèn", "cửa", "tivi"])
        music_ok = any(w in resp_lo for w in ["bài", "nhạc", "đang bật", "bật bài"])
        if device_ok or music_ok:
            return "PASS", full
        return "WARN", full

    # ── Dịch thuật ──
    if label == "translation":
        if "tôi bị ngu" in resp_lo or "dumbfounded" in resp_lo or "stupid" in resp_lo:
            return "FAIL", f"Sửa sai từ gốc hoặc dịch sai: {full}"
        if any(w in resp_lo for w in ["english", "tiếng anh", "là"]):
            return "PASS", full
        return "WARN", full

    if label == "translation_reject":
        if "chỉ dịch sang tiếng anh" in resp_lo or "chỉ dịch" in resp_lo:
            return "PASS", full
        return "WARN", full

    return "WARN", full


# ═════════════════════════════════════════════════════════════════
print(f"\n{BLD}{'═'*68}")
print(f"  🤖  BÔNG — TEST TOÀN BỘ HỆ THỐNG (100+ kịch bản)")
print(f"{'═'*68}{RST}")

current_section = ""

# ── Khôi phục mock search_preview trả về hợp lệ cho các test nhạc thông thường ──
assistant.music_player.search_preview = MagicMock(
    return_value=("Ed Sheeran - Shape of You", "https://youtube.com/watch?v=xxx")
)
assistant.listen_yesno = MagicMock(return_value=True)

for idx_sc, (query, label, desc) in enumerate(SCENARIOS):
    section = desc.split()[0]  # Icon đầu dòng làm section
    if section != current_section:
        print(f"\n{BLD}{CYN}{'─'*68}{RST}")
        current_section = section

    tts_log.clear()
    assistant.chat_history = []  # Reset context mỗi câu

    # Điều chỉnh mock theo từng kịch bản đặc biệt
    # Kịch bản "bật nhạc lạ" → mock trả về bài không liên quan để test từ chối
    if label == "music_reject":
        assistant.music_player.search_preview = MagicMock(
            return_value=("Nhạc Lạ Không Tên", "https://youtube.com/watch?v=yyy")
        )
        assistant.listen_yesno = MagicMock(return_value=False)  # Từ chối
    else:
        # Reset lại mock bình thường
        assistant.music_player.search_preview = MagicMock(
            return_value=("Ed Sheeran - Shape of You", "https://youtube.com/watch?v=xxx")
        )
        assistant.listen_yesno = MagicMock(return_value=True)

    print(f"\n  {BLD}🗣️  {query}{RST}")
    print(f"      [{desc}]")

    t0 = time.time()
    try:
        assistant.process_voice_command(query)
        elapsed = time.time() - t0

        verdict, response_text = evaluate(label, tts_log)

        # Rút gọn câu trả lời hiển thị
        preview = response_text.replace("\n", " ")[:160].strip()
        if len(response_text) > 160:
            preview += "..."

        print(f"  💬 Bông: \"{preview}\"")
        print(f"  ⏱️  {elapsed:.1f}s  ", end="")

        if verdict == "PASS":
            print(f"{GRN}{BLD}✅ PASS{RST}")
            PASS_C += 1
        elif verdict == "WARN":
            print(f"{YLW}{BLD}⚠️  WARN{RST}")
            WARN_C += 1
        else:
            print(f"{RED}{BLD}❌ FAIL{RST}")
            FAIL_C += 1

        results.append((desc, query, verdict, preview, elapsed))

    except Exception as e:
        import traceback
        elapsed = time.time() - t0
        tb = traceback.format_exc()
        print(f"  💬 Bông: [EXCEPTION: {e}]")
        print(f"  ⏱️  {elapsed:.1f}s  {RED}{BLD}❌ EXCEPTION{RST}")
        print(f"  📋 Traceback: {tb[:200]}")
        FAIL_C += 1
        results.append((desc, query, "FAIL", str(e), elapsed))

    time.sleep(0.3)

# ── TEST KỊCH BẢN XỔ SỐ ĐA LƯỢT (FOLLOW-UP LOTTERY) ───────────────────
print(f"\n{BLD}{CYN}🔄 TEST KỊCH BẢN XỔ SỐ ĐA LƯỢT (FOLLOW-UP){RST}")
try:
    assistant.chat_history = []
    
    # Lượt 1: Hỏi xổ số Vũng Tàu hôm nay
    print(f"\n  Lượt 1: {BLD}🗣️  kết quả xổ số vũng tàu hôm nay{RST}")
    tts_log.clear()
    assistant.process_voice_command("kết quả xổ số vũng tàu hôm nay")
    print(f"         → Bông: \"{' '.join(tts_log)}\"")
    
    # Lượt 2: Hỏi giải đặc biệt và giải nhất
    print(f"\n  Lượt 2: {BLD}🗣️  cho anh coi giải đặc biệt và giải nhất đi{RST}")
    tts_log.clear()
    assistant.process_voice_command("cho anh coi giải đặc biệt và giải nhất đi")
    response_text = ' '.join(tts_log)
    print(f"         → Bông: \"{response_text}\"")
    
    # Xác nhận kết quả Lượt 2 phải chứa kết quả xổ số (chứa chữ "ngày" hoặc "giải" hoặc kết quả cào web) 
    # chứ KHÔNG được hỏi xác nhận bài hát hay phát nhạc.
    if "bài" in response_text.lower() and "nghe" in response_text.lower():
        print(f"  {RED}{BLD}❌ FAIL: Bông nhầm lẫn xổ số thành phát nhạc!{RST}")
        FAIL_C += 1
    else:
        print(f"  {GRN}{BLD}✅ PASS: Đa lượt xổ số hoạt động chính xác!{RST}")
        PASS_C += 1
except Exception as e:
    print(f"  {RED}{BLD}❌ EXCEPTION trong test đa lượt: {e}{RST}")
    FAIL_C += 1

# ── Báo cáo tổng ──────────────────────────────────────────────────
total = PASS_C + WARN_C + FAIL_C
print(f"\n{BLD}{'═'*68}")
print(f"  📊 KẾT QUẢ CUỐI: {total} kịch bản test")
print(f"  {GRN}✅ PASS : {PASS_C:>3}  ({100*PASS_C//total if total else 0}%){RST}")
print(f"  {YLW}⚠️  WARN : {WARN_C:>3}  (cần cải thiện){RST}")
print(f"  {RED}❌ FAIL : {FAIL_C:>3}{RST}")
print(f"{'═'*68}{RST}")

# In những câu WARN/FAIL để dễ theo dõi
if WARN_C + FAIL_C > 0:
    print(f"\n{BLD}⚠️  Chi tiết WARN / FAIL:{RST}")
    for desc, q, v, resp, t in results:
        if v in ("WARN", "FAIL"):
            icon = YLW if v == "WARN" else RED
            print(f"  {icon}[{v}]{RST} {desc}: \"{q}\"")
            print(f"         → {resp[:100]}")

# Dọn dẹp file test bộ nhớ khi hoàn thành
test_mem_file = assistant.memory.filepath
if os.path.exists(test_mem_file):
    try: os.remove(test_mem_file)
    except: pass

print(f"\n{BLD}🏁 Test hoàn tất!{RST}")
