"""
Cấu hình tập trung cho hệ thống trợ lý nhà thông minh.
Chỉnh sửa các giá trị bên dưới cho phù hợp với thiết lập của bạn.

🆕 Chế độ Bán Local (Semi-Local):
  - STT: Ưu tiên Google (nhanh) → Fallback Faster-Whisper (offline)
  - TTS: Ưu tiên Edge-TTS (giọng đẹp) → Fallback Piper-TTS (offline)
  - LLM: Ollama local + Web Search (khi có mạng)
"""

# ============================================================
# MQTT Broker
# ============================================================
MQTT_BROKER = "localhost"       # IP của MQTT broker (Mosquitto)
MQTT_PORT = 1883
MQTT_KEEPALIVE = 60

# MQTT Topics
TOPIC_COMMAND = "home/command"          # Python → ESP32
TOPIC_FEEDBACK = "home/feedback"        # ESP32 → Python
TOPIC_DEVICE_STATUS = "home/status"     # Trạng thái thiết bị

# ============================================================
# Ollama LLM
# ============================================================
OLLAMA_MODEL = "qwen2.5:1.5b"    # Dùng Qwen 2.5 1.5B để tối ưu hiệu năng chạy trên CPU Pi 5
OLLAMA_HOST = "http://localhost:11434"

# ============================================================
# Thiết bị - Mapping tên tiếng Việt → device ID → GPIO pin
# ============================================================
DEVICES = {
    "light": {
        "names": ["đèn", "den", "bóng đèn", "light"],
        "pin": 4,
        "description": "Đèn"
    },
    "servo": {
        "names": ["cửa", "cua", "cửa ra vào", "servo", "cánh cửa", "door"],
        "pin": 18,
        "description": "Cửa"
    },
    "oled": {
        "names": ["tivi", "ti vi", "oled", "tv", "màn hình tivi", "màn hình", "television", "kênh", "kenh", "messi", "ronaldo"],
        "pin": 21,
        "description": "Tivi"
    }
}

# Danh sách thiết bị dạng text cho prompt Ollama
DEVICE_LIST = ", ".join(
    f"{dev_id} ({info['description']})" for dev_id, info in DEVICES.items()
)

# ============================================================
# Text-to-Speech (Piper Offline)
# ============================================================
TTS_LANG = "vi"                     # Ngôn ngữ TTS

import os
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Piper-TTS (TTS Offline)
PIPER_MODEL_PATH = os.path.join(BASE_DIR, "vi_VN-vais1000-medium.onnx") # Đã nâng cấp giọng đọc chuyên nghiệp
PIPER_CONFIG_PATH = os.path.join(BASE_DIR, "vi_VN-vais1000-medium.onnx.json")

# ============================================================
# Speech-to-Text (Local)
# ============================================================
STT_ENGINE = "auto"             # "auto" (Google→Whisper) | "google" | "faster-whisper"
STT_LANG = "vi-VN"              # Ngôn ngữ nhận dạng giọng nói
STT_TIMEOUT = 5                 # Thời gian chờ nghe (giây)
STT_PHRASE_LIMIT = 10           # Giới hạn thời gian nói (giây)

# Faster-Whisper (STT Offline)
STT_WHISPER_MODEL = "small"      # Model đa ngữ của OpenAI (chạy mix Anh-Việt tốt, nhẹ, nhanh)
STT_WHISPER_DEVICE = "cpu"      # "cpu" | "cuda" (nếu có GPU)
STT_WHISPER_COMPUTE = "int8"    # "int8" (nhẹ CPU) | "float16" (GPU)

# ============================================================
# Web Search (Khi có mạng)
# ============================================================
WEB_SEARCH_ENABLED = True       # Bật/tắt khả năng tìm kiếm web
WEB_SEARCH_MAX_RESULTS = 3     # Số kết quả tối đa mỗi lần tìm

# ============================================================
# Hệ thống
# ============================================================
FEEDBACK_TIMEOUT = 5        # Thời gian chờ phản hồi từ ESP32 (giây)
LOG_LEVEL = "INFO"
