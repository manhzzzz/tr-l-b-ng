<div align="center">
  <h1>🏠 Smart Home Voice Assistant — Bông</h1>
  <p><b>Trợ Lý Nhà Thông Minh Cục Bộ, Đa Ngôn Ngữ (Kiến trúc v5.0)</b></p>

  ![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python&logoColor=white)
  ![Whisper](https://img.shields.io/badge/STT-Whisper_small_(Multilingual)-orange?logo=openai)
  ![Ollama](https://img.shields.io/badge/LLM-Ollama_Qwen2.5:1.5b-white?logo=ollama&logoColor=black)
  ![MQTT](https://img.shields.io/badge/Protocol-MQTT-red?logo=mqtt)
  ![ESP32](https://img.shields.io/badge/Hardware-ESP32-green?logo=espressif)
  ![Test](https://img.shields.io/badge/Tests-104%2F107_|_97%25_PASS-brightgreen)
  ![Offline](https://img.shields.io/badge/Mode-100%25_Local_Offline-blueviolet)
</div>

---

**"Bông"** là trợ lý nhà thông minh chạy hoàn toàn cục bộ (100% offline capable), được tối ưu cho tiếng Việt và tiếng Anh trộn lẫn (code-switching). Hệ thống điều khiển thiết bị qua ESP32/MQTT, tra cứu thông tin thời gian thực, phát nhạc YouTube, và ghi nhớ sở thích người dùng lâu dài.

---

## 📑 Mục Lục

- [1. Kiến Trúc Hệ Thống](#-1-kiến-trúc-hệ-thống)
  - [1.1 Cấu Hình Ngoại Vi Phần Cứng (ESP32 GPIO Mapping)](#-11-cấu-hình-ngoại-vi-phần-cứng-esp32-gpio-mapping)
- [2. Tính Năng Nổi Bật](#-2-tính-năng-nổi-bật)
- [3. Cấu Trúc File Dự Án](#-3-cấu-trúc-file-dự-án)
- [4. Hướng Dẫn Cài Đặt A-Z](#-4-hướng-dẫn-cài-đặt-a-z)
- [5. Kịch Bản Giao Tiếp Mẫu](#-5-kịch-bản-giao-tiếp-mẫu)
- [6. Hệ Thống Kiểm Thử](#-6-hệ-thống-kiểm-thử)
- [7. Triển Khai Trên Raspberry Pi 5](#-7-triển-khai-trên-raspberry-pi-5)
- [8. Đo Lường Hiệu Năng & TPS](#-8-đo-lường-hiệu-năng--tps)
- [9. Tối Ưu Hóa Tốc Độ Phản Hồi (Prompt Caching)](#-9-tối-ưu-hóa-tốc-độ-phản-hồi-prompt-caching)

---

## 🧭 1. Kiến Trúc Hệ Thống

```mermaid
graph TD
    A[🎤 Micro + WebRTC VAD] -->|Pre-buffer 600ms| B[🔊 STT Routing: Google STT / Fallback Whisper]
    B -->|Văn bản thô| C[✏️ Text Normalizer]
    C -->|Chuẩn hóa| D{🔍 Fast-Path Router}
    D -->|Regex: Toán / Ghi nhớ| E[⚡ Thực thi tức thì 0.0s]
    D -->|Lệnh phức tạp| F[🤖 Ollama: Qwen2.5:1.5b/3b]
    F -->|turn_on/off/blink| G[📡 MQTT → ESP32]
    F -->|web_search| H[🌐 Web Search + AI tóm tắt]
    F -->|play_music| I[🎵 YouTube Player]
    F -->|remember/forget| J[🧠 Long-Term Memory]
    G -->|Phản hồi phần cứng| K[🔊 TTS Routing: Edge-TTS / Fallback Piper]
    H --> K
    I -->|Phát nền| L[🔈 Loa]
    K --> L
```

### 🔌 1.1 Cấu Hình Ngoại Vi Phần Cứng (ESP32 GPIO Mapping)

Hệ thống sử dụng board **ESP32** làm node IoT điều khiển trực tiếp các linh kiện ngoại vi thông qua giao thức MQTT. Sơ đồ đấu nối chân GPIO thực tế trùng khớp 100% giữa mã nguồn nhúng (`esp32_iot.ino`) và cấu hình server Python (`config.py`):

| Tên Thiết Bị | ID Thiết Bị | Chân GPIO (ESP32) | Chế Độ Tín Hiệu | Mô Tả & Chức Năng Vật Lý |
|---|---|---|---|---|
| **Đèn LED** | `light` | **GPIO 2** | Active High | LED tích hợp (Onboard LED). Sáng khi nhận lệnh `turn_on`, tắt khi `turn_off`. |
| **Cửa Servo** | `servo` | **GPIO 18** | PWM (Servo Motor) | Điều khiển góc mở cửa: **0° (Đóng cửa)** và **90° (Mở cửa)**. |
| **Màn Hình Tivi** | `oled` | **I2C SDA=21, SCL=22** | I2C (SSD1306, 0x3C) | Màn hình OLED 128x64 giả lập Tivi. Hỗ trợ hiển thị giao diện đồ họa chi tiết theo kênh phát. |

#### 📺 Chi Tiết Giao Diện Hiển Thị Của OLED Tivi (`oled`)
Màn hình OLED hiển thị các nội dung tương ứng theo trạng thái hoạt động:
* **Khi Bật Kênh 1 (`tv_channel = 1` - Kênh CR7 TV):** Vẽ khung viền tivi, tiêu đề `"KENH 1: CR7 TV"`, vẽ mô phỏng áo đấu số `7` của Cristiano Ronaldo, quả bóng đá và dòng chữ chúc mừng `"SIUUUU!"`.
* **Khi Bật Kênh 2 (`tv_channel = 2` - Kênh M10 TV):** Vẽ khung viền tivi, tiêu đề `"KENH 2: M10 TV"`, vẽ mô phỏng áo đấu số `10` của Lionel Messi, vương miện hoàng gia, quả bóng đá và dòng chữ danh hiệu `"G.O.A.T"`.
* **Khi Tắt Tivi (`turn_off`):** Hiển thị màn hình đen chữ chạy `"Tivi Dang Tat..."` trong 1 giây trước khi xóa trắng màn hình hoàn toàn để tiết kiệm năng lượng.

#### 📡 Tập Lệnh Điều Khiển Ngoại Vi (MQTT Payload)
ESP32 đăng ký nhận tin nhắn dưới dạng JSON từ topic `home/command` và phản hồi trạng thái qua `home/feedback`:
* `{"action": "turn_on", "device": "<id>"}`: Bật thiết bị (mở cửa servo 90 độ, bật sáng LED, hoặc vẽ giao diện tivi).
* `{"action": "turn_off", "device": "<id>"}`: Tắt thiết bị (đóng cửa servo về 0 độ, tắt LED, hiển thị tắt oled).
* `{"action": "toggle", "device": "<id>"}`: Đảo trạng thái hiện tại của thiết bị.
* `{"action": "blink", "device": "<id>"}`: Thực hiện chu kỳ nhấp nháy thiết bị 3 lần liên tiếp (bật 200ms, tắt 200ms).
* `{"action": "change_channel", "device": "oled"}`: Chuyển kênh tivi qua lại giữa CR7 TV và M10 TV.
* `{"action": "status", "device": "<id>"}`: Truy vấn trạng thái thiết bị và gửi trả JSON trạng thái `on` / `off`.

---

## 💡 2. Tính Năng Nổi Bật

### 🎙️ STT Đa Ngôn Ngữ (Hybrid Online/Offline)
- **Tự động định tuyến STT (Auto STT Routing):** Ưu tiên sử dụng **Google Speech API (Online)** để nhận diện siêu nhanh và chính xác. Tự động fallback về **Faster-Whisper (Offline)** cục bộ khi mất kết nối mạng.
- **Whisper Cục bộ Đa ngữ:** Sử dụng model Whisper `small` (hoặc `medium` tùy cấu hình) để nhận diện chính xác các câu trộn tiếng Anh/Việt (code-switching) như *"bật nhạc lofi chill"*, *"mở bài Shape of You"*.
- **Text Normalizer** thông minh sửa các lỗi phiên âm Whisper phổ biến: `"lo phi"` → `"lofi"`, `"xếp ốp du"` → `"Shape of You"`, `"ri míc"` → `"remix"`.
- **Bảo toàn ngữ cảnh chủ ngữ**: Text Normalizer giữ lại các cụm từ như `"bạn có thể"`, `"bông là"`, tránh việc lọc bỏ quá mức làm biến đổi ngữ nghĩa khiến mô hình LLM hiểu lầm.
- **WebRTC VAD Pre-buffer 600ms**: Tích hợp bộ đệm ghi âm 600ms trước khi phát hiện giọng nói để không bị mất chữ đầu câu.

### 🤖 LLM Cục Bộ (Qwen2.5:1.5b / 3b via Ollama)
- Phân tích ý định và tạo lệnh JSON từ câu nói tự nhiên.
- **Hỏi lại khi mơ hồ**: *"bật lên đi"* → Bông hỏi *"Dạ anh muốn bật thiết bị nào ạ?"*
- **Chống ảo giác thông tin (Anti-Hallucination)**: 
  + Không tự bịa số liệu, bắt buộc dùng `web_search` cho mọi sự kiện hiện tại, hành chính, thời tiết.
  + **Lọc rác đầu vào**: Hệ thống tự động chặn đứng và bỏ qua các câu vô nghĩa do lỗi nhiễu âm thanh của Whisper (như *"tạch hôm nay"*, *"in seconds"*, *"alo"*) mà không cần tốn tài nguyên gọi LLM xử lý.
  + **Cách ly ngữ cảnh (Context Isolation)**: Chống hiện tượng LLM tự động ghép nối các địa danh/sự kiện cũ vào câu hỏi mới (chống "nhớ dai bậy bạ").

### 🎵 Trình Phát Nhạc YouTube Thông Minh
- Tìm và phát nhạc nền từ YouTube (yt-dlp), không hiện cửa sổ.
- **Music Intent Guard**: Câu quá ngắn/mơ hồ như *"chán quá"* sẽ hỏi xác nhận thay vì tự động bật nhạc.
- **Xác minh độ tương đồng**: Nếu tên bài tìm được ≥ 40% khớp → phát ngay. Dưới 40% → hỏi người dùng xác nhận.
- `_clean_title`: Tự động cắt ngắn tên playlist dài để TTS đọc tự nhiên (giới hạn 60 ký tự).
- Tìm trong 20 kết quả YouTube, tự bỏ qua Live Stream, chấp nhận video tới 3 tiếng.

### 🌐 Tra Cứu Thời Gian Thực
| Loại | Nguồn | Tốc độ |
|---|---|---|
| ☁️ Thời tiết | **wttr.in** (chính) / **Open-Meteo API** (fallback) | ~1s |
| ⛽ Giá xăng | **giaxanghomnay.com** (chính) / **pvoil.com.vn** (fallback) | ~2s |
| 🎰 Xổ số | **minhngoc.net.vn** (chính thức) | ~2s |
| 💱 Tỷ giá ngoại tệ | **Vietcombank XML API** (chính thức) | ~1s |
| 🪙 Giá vàng SJC / Nhẫn 9999 | **BTMC API** (Bảo Tín Minh Châu) | ~1s |
| 📰 Tin tức / Lãnh đạo / Kiến thức | **DuckDuckGo Lite** / **Google News RSS** (fallback) | ~3-7s |

- **Bộ lọc hợp nhất xăng dầu an toàn (Fuel Consolidation Safety)**: Ngăn chặn việc LLM sinh ra các lệnh tra cứu giá xăng dầu bị ảo giác hoặc chồng chéo lên nhau khi người dùng nói các câu lệnh chung chung không chứa từ khóa về xăng dầu. Hệ thống chỉ thực hiện hợp nhất từ khóa khi câu phát thoại thực tế của người dùng chứa các chỉ dẫn cụ thể về nhiên liệu (ví dụ: `ron 95`, `xăng`, `dầu`, `diesel`...).
- **Chuẩn hóa & Lọc rác tìm kiếm Lãnh đạo Chính trị (Leader Query & Anti-Hallucination Search)**: 
  + **Chuẩn hóa từ khóa chuẩn tĩnh:** Với các câu hỏi về lãnh đạo quốc gia (Chủ tịch Quốc hội, Thủ tướng, Tổng Bí thư, Chủ tịch nước), hệ thống tự động ánh xạ truy vấn về dạng từ khóa cốt lõi chuẩn (như `"chủ tịch quốc hội"`, `"thủ tướng chính phủ"`) từ câu nói gốc (ground truth) thay vì dùng query thô của LLM, giúp loại bỏ các hậu tố gây nhiễu công cụ tìm kiếm.
  + **Bộ lọc kết quả rác (Junk Search Filter):** Tự động phát hiện nếu kết quả tìm kiếm (Bing/DDG) chứa quá 30% trang định nghĩa từ điển hoặc không chứa từ khóa liên quan trực tiếp đến chức danh chính trị. Khi phát hiện kết quả rác, hệ thống ngay lập tức chuyển sang chế độ fallback dùng Google News RSS để tìm tin tức chính thống mới nhất, loại bỏ hoàn toàn việc LLM ảo giác hoặc suy diễn bừa bãi thông tin lãnh đạo.

### 🧠 Bộ Nhớ Dài Hạn
- Ghi nhớ / xóa bỏ sở thích bằng câu nói tự nhiên.
- Lưu vào `user_memory.json`, bền vững qua các phiên.
- Tích hợp vào system prompt Ollama để cá nhân hóa hành động (vd: tự động bật lofi khi người dùng yêu cầu nhạc vào buổi tối).

### 🔊 TTS Fallback
- 🟢 **Online**: Edge-TTS (giọng Neural tự nhiên, cực nhanh).
- 🔴 **Offline**: Piper-TTS (`vi_VN-vais1000-medium.onnx`) — 100% cục bộ, không cần mạng.
- 🗣️ **Smart Language Routing**: Tự động định tuyến tiếng Việt chuẩn tới Piper offline và tiếng Anh / tiếng Việt trộn lẫn tới Edge-TTS online. Lọc thông minh để tránh định tuyến nhầm các câu tiếng Việt có chứa các từ đồng âm với tiếng Anh (như "may mắn", "an toàn", "to lớn").

### ⚡ Fast-Path Router (Không dùng LLM - phản hồi 0ms)
- **Giải toán offline**: Nhận diện và tính toán các phép toán cơ bản (+, -, *, /, %, lũy thừa) và **hỗ trợ biểu thức đa toán tử** (ví dụ: `2^2 + 2^4`). Chuyển số và ký hiệu sang tiếng Việt chuẩn, đọc đúng quy tắc tự nhiên (như `15` đọc là *"mười lăm"* thay vì *"mười lẻ năm"*).
- **Hỏi đáp tính năng & thông tin trợ lý**: Trả lời ngay các câu hỏi về bản thân và chức năng của Bông (*"bông làm được gì"*, *"bạn có thể giúp gì"*, *"bông là ai"*) một cách đầy đủ và sinh động hoàn toàn offline.
- **Từ chối dịch thuật**: Tự động chặn các yêu cầu dịch sang ngôn ngữ không phải tiếng Anh (Trung, Nhật, Hàn...) và trả lời trực tiếp offline.
- **Tắt nhạc / im lặng**: Dừng nhạc ngay lập tức không qua LLM.
- **Trạng thái thiết bị**: Đọc trực tiếp trạng thái đèn/cửa từ MQTT cache.

---

## 📁 3. Cấu Trúc File Dự Án

```
smart-home-voice/
├── README.md
├── esp32_iot/              # Code Arduino cho ESP32
│   └── *.ino
└── python_server/          # Server Python chính
    ├── app.py              # Vòng lặp chính, SmartHomeAssistant, MusicPlayer
    ├── config.py           # Cấu hình tập trung (model, MQTT, thiết bị...)
    ├── stt_handler.py      # Nhận diện giọng nói (Google STT / Faster-Whisper + VAD)
    ├── tts_handler.py      # Đọc văn bản (Edge-TTS / Piper)
    ├── ollama_handler.py   # LLM parser + system prompt
    ├── text_normalizer.py  # Sửa lỗi phiên âm Whisper, chuẩn hóa văn bản thô
    ├── web_search.py       # Tìm kiếm web, lọc rác & AI tóm tắt
    ├── weather_handler.py  # Tra thời tiết (wttr.in / Open-Meteo fallback)
    ├── fuel_handler.py     # Tra giá xăng dầu (giaxanghomnay.com / pvoil fallback)
    ├── lottery_handler.py  # Tra xổ số (minhngoc.net.vn scraping)
    ├── gold_handler.py     # Tra giá vàng (Bảo Tín Minh Châu API)
    ├── exchange_handler.py # Tra tỷ giá ngoại tệ (Vietcombank XML API)
    ├── province_handler.py # Chuẩn hóa tên tỉnh thành phố (xổ số / thời tiết)
    ├── math_handler.py     # Giải toán cục bộ (Fast-Path Router)
    ├── memory_handler.py   # Bộ nhớ dài hạn (JSON)
    ├── mqtt_handler.py     # Kết nối MQTT broker (Mosquitto)
    ├── requirements.txt    # Thư viện Python cần thiết
    ├── user_memory.json    # Bộ nhớ người dùng (auto-generated)
    ├── test_full.py        # Bộ kiểm thử 107 kịch bản tự động
    └── vi_VN-vais1000-medium.onnx  # Model TTS tiếng Việt offline
```

---

## 🛠️ 4. Hướng Dẫn Cài Đặt A-Z

### Yêu Cầu Phần Mềm

| Phần Mềm | Ghi Chú |
|---|---|
| **Python 3.10+** | [python.org](https://www.python.org/) — tích chọn "Add to PATH" |
| **Ollama** | [ollama.com](https://ollama.com/) — sau khi cài: `ollama run qwen2.5:1.5b` |
| **Mosquitto MQTT** | Broker chạy port 1883 cho ESP32 |
| **ffmpeg** (khuyến nghị) | Cần để xử lý audio tốt hơn |

### Bước 1: Clone & Cài Thư Viện

```bash
cd python_server
pip install -r requirements.txt
```

### Bước 2: Tải Model Whisper

Lần chạy đầu tiên, hệ thống tự động tải Whisper `small` (~500MB). Chờ dòng *"Model loaded"* xuất hiện.

Nếu muốn độ chính xác cao hơn (khuyến nghị cho Raspberry Pi 5 8GB):
```python
# Trong config.py, đổi:
STT_WHISPER_MODEL = "medium"   # ~1.5GB, cực chính xác Anh-Việt
```

### Bước 3: Cấu Hình ESP32

1. Mở `esp32_iot/*.ino` bằng Arduino IDE.
2. Cài thư viện **PubSubClient** (Nick O'Leary).
3. Điền `WIFI_SSID`, `WIFI_PASSWORD`, `MQTT_SERVER_IP` (IP máy tính chạy Python).
4. Nạp vào ESP32.

### Bước 4: Chạy Hệ Thống

```bash
# Giả lập ESP32 (không cần phần cứng thật)
python app.py --mock-esp

# Kết nối phần cứng thật
python app.py
```

### Cấu Hình Nhanh (`config.py`)

```python
STT_WHISPER_MODEL = "small"     # "small" / "medium" / "large-v3"
OLLAMA_MODEL      = "qwen2.5:1.5b"
WAKE_WORDS        = ["bông ơi", "bông"]
DEVICE_LIST       = "light (Đèn), servo (Cửa), oled (Tivi)"
WEB_SEARCH_ENABLED = True
```

---

## ✨ 5. Kịch Bản Giao Tiếp Mẫu

**🏠 Điều Khiển Thiết Bị**
```
Bạn: "bông ơi bật đèn lên"
Bông: "Dạ em đã bật đèn cho anh rồi ạ."

Bạn: "đóng cửa bật đèn"
Bông: (Đóng cửa + Bật đèn cùng lúc qua MQTT)
      "Dạ em đã đóng cửa và bật đèn rồi ạ."

Bạn: "bật lên đi"
Bông: "Dạ anh muốn bật thiết bị nào ạ? Em có đèn, cửa, hoặc tivi."
```

**🎵 Phát Nhạc (Tiếng Anh trộn Tiếng Việt)**
```
Bạn: "bật nhạc lofi chill cho anh"
Bông: "Em tìm thấy bài 'Nhạc Chill TikTok', đây có phải bài anh muốn nghe không ạ?"
Bạn: "bật đi"
Bông: "Dạ đang bật cho anh ạ." (phát nhạc nền)

Bạn: "mở bài Shape of You"
Bông: "Dạ em đang bật bài 'Ed Sheeran - Shape of You' cho anh ạ."

Bạn: "chán quá"   ← câu quá ngắn, không rõ ý định nhạc
Bông: "Dạ anh muốn em bật bài 'Chán Quá' ạ? Anh nói rõ hơn được không..."
```

**🧠 Bộ Nhớ Dài Hạn**
```
Bạn: "nhớ là anh thích nghe nhạc lofi vào buổi tối nhé"
Bông: "Dạ em đã ghi nhớ: 'Nghe nhạc lofi vào buổi tối' rồi ạ."
(Sau đó buổi tối, nếu bảo "bật nhạc đi" Bông sẽ tự chọn lofi)

Bạn: "quên sở thích nghe nhạc lofi đi nhé"
Bông: "Dạ em đã xóa ghi nhớ về nhạc lofi rồi ạ."
```

**🌐 Tra Cứu Thông Tin**
```
Bạn: "giá xăng Ron 95 hôm nay bao nhiêu"
Bông: "Dạ xăng RON 95 hôm nay có giá 23.200 đồng mỗi lít anh nhé."

Bạn: "thời tiết Sài Gòn hôm nay thế nào"
Bông: "Dạ hôm nay Thành phố Hồ Chí Minh nhiệt độ khoảng 33 độ C, trời nắng ạ."
```

---

## 📊 6. Hệ Thống Kiểm Thử

Bộ test tự động `test_full.py` bao gồm **107 kịch bản** mô phỏng người dùng thực tế:

| Nhóm | Số kịch bản |
|---|---|
| 🏠 Điều khiển thiết bị (đơn, kép, mơ hồ, nhấp nháy, trạng thái, lệnh phức) | 22 |
| 🎵 Nhạc (tiếng Anh, tiếng Việt, thể loại, Whisper lỗi phiên âm, tắt nhạc, guard) | 20 |
| 💬 Trò chuyện (chào, hỏi giờ/ngày, cảm ơn, cảm xúc, giới thiệu Bông, tạm biệt) | 17 |
| 🧠 Bộ nhớ (ghi nhớ, xóa, hỏi lại bộ nhớ) | 10 |
| 🌐 Tra cứu web (thời tiết, xăng, vàng, lãnh đạo, kiến thức, xổ số, tỷ giá) | 20 |
| 🔢 Toán học (cộng/trừ/nhân/chia, biểu thức nhiều toán tử, lũy thừa) | 9 |
| ❓ Lệnh mơ hồ/biên (tiếng Anh thuần, câu rất ngắn, không liên quan, nhắc nhở, dịch thuật) | 9 |
| **Tổng** | **107** |

### Kết quả kiểm thử mới nhất:
```text
════════════════════════════════════════════════════════════════════
  📊 KẾT QUẢ CUỐI: 107 kịch bản test
  ✅ PASS : 104  (97%)
  ⚠️  WARN :   3  (cần cải thiện)
  ❌ FAIL :   0
════════════════════════════════════════════════════════════════════
```

```bash
# Chạy toàn bộ test:
python test_full.py
```

---

## 🍓 7. Triển Khai Trên Raspberry Pi 5

Hệ thống được thiết kế tối ưu cho **Raspberry Pi 5 (8GB RAM)**:

| Thành phần | RAM chiếm dụng |
|---|---|
| Ollama (Qwen2.5:3b) | ~1.9 GB |
| Whisper `small` (int8) | ~0.5 GB |
| Whisper `medium` (int8) | ~1.5 GB |
| OS + khác | ~1.5 GB |
| **Tổng (small)** | **~4 GB / 8 GB** ✅ |
| **Tổng (medium)** | **~5 GB / 8 GB** ✅ |

Hướng dẫn cài đặt chi tiết cho Pi 5: xem file `INSTALL_PI5.md`.

**Cài thêm cho Pi (Linux):**
```bash
sudo apt install mpv mosquitto mosquitto-clients
pip install -r requirements.txt
```

**Trên Pi, Bông sử dụng `mpv` để phát nhạc** thay vì PowerShell như trên Windows — được xử lý tự động trong code.

---

## ⚡ 8. Đo Lường Hiệu Năng & TPS (Tokens Per Second)

Để kiểm tra tốc độ thực thi và lượng tài nguyên token tiêu thụ của mô hình LLM Ollama cục bộ trong mỗi lần gọi, bạn có thể dựa vào các thông số hiệu năng mà thư viện `ollama` trả về trực tiếp trong đối tượng phản hồi (`response`).

### 📊 Các Chỉ Số Hiệu Năng Từ Ollama
Ollama trả về các số liệu thống kê hữu ích dưới dạng thời gian chạy bằng **nanoseconds (ns)**:

1. **`prompt_eval_count`**: Số lượng tokens đầu vào (input prompt).
2. **`prompt_eval_duration`**: Thời gian xử lý & nạp prompt đầu vào (tính bằng ns).
3. **`eval_count`**: Số lượng tokens sinh ra ở đầu ra (output response).
4. **`eval_duration`**: Thời gian mô hình thực hiện sinh các tokens đầu ra (tính bằng ns).
5. **`total_duration`**: Tổng thời gian xử lý toàn bộ request (tính bằng ns).

---

### 🧮 Công Thức Tính Toán TPS (Tokens Per Second)

Để chuyển đổi thời gian từ nanosecond sang giây ($s$), ta chia cho $10^9$ (hoặc $1.000.000.000$).

*   **Tốc độ xử lý Prompt đầu vào:**
    $$\text{TPS}_{\text{prompt}} = \frac{\text{prompt\_eval\_count}}{\text{prompt\_eval\_duration} / 10^9}$$

*   **Tốc độ sinh câu trả lời:**
    $$\text{TPS}_{\text{generation}} = \frac{\text{eval\_count}}{\text{eval\_duration} / 10^9}$$

*   **Tốc độ trung bình tổng thể:**
    $$\text{TPS}_{\text{overall}} = \frac{\text{prompt\_eval\_count} + \text{eval\_count}}{\text{total\_duration} / 10^9}$$

---

### 💻 Hướng Dẫn Tích Hợp Vào Mã Nguồn

Bạn có thể chèn đoạn code sau vào các hàm gọi API Ollama trong file [ollama_handler.py](file:///c:/Users/ADMIN/smart-home-voice/python_server/ollama_handler.py) (ví dụ tại hàm `generate_command`):

```python
# Đo lường hiệu năng token và ghi logs
try:
    p_eval_count = response.get('prompt_eval_count', 0)
    p_eval_dur = response.get('prompt_eval_duration', 0) / 1e9  # đổi sang giây
    eval_count = response.get('eval_count', 0)
    eval_dur = response.get('eval_duration', 0) / 1e9          # đổi sang giây
    total_dur = response.get('total_duration', 0) / 1e9        # đổi sang giây
    
    p_tps = p_eval_count / p_eval_dur if p_eval_dur > 0 else 0
    g_tps = eval_count / eval_dur if eval_dur > 0 else 0
    overall_tps = (p_eval_count + eval_count) / total_dur if total_dur > 0 else 0
    
    print(f"\n📊 [Ollama Metrics]")
    print(f"   - Prompt: {p_eval_count} tokens | Thời gian: {p_eval_dur:.2f}s | Tốc độ: {p_tps:.1f} Token/s")
    print(f"   - Generation: {eval_count} tokens | Thời gian: {eval_dur:.2f}s | Tốc độ: {g_tps:.1f} Token/s")
    print(f"   - Tổng request: {total_dur:.2f}s | Tốc độ trung bình: {overall_tps:.1f} Token/s\n")
except Exception as e:
    print(f"Không thể đo lường metrics: {e}")
```

Khi tích hợp đoạn code này, mỗi lần chạy lệnh qua Ollama, terminal console sẽ in ra thống kê chi tiết tốc độ giúp bạn dễ dàng theo dõi hiệu năng của model (ví dụ khi chạy `qwen2.5:3b` trên máy cá nhân hoặc Raspberry Pi).


---

## ⚡ 9. Tối Ưu Hóa Tốc Độ Phản Hồi (Prompt Caching)

Hệ thống được tối ưu hóa đặc biệt cho CPU yếu của Raspberry Pi 5 bằng cách kích hoạt cơ chế **Prompt Caching** tự động của Ollama (llama.cpp backend).

### 🔍 Nguyên Lý & Cơ Chế Hoạt Động
Ollama sẽ lưu giữ cache KV (Key-Value) của prompt nếu tiền tố (prefix) của prompt không đổi qua các lượt gọi. 
- **Trước khi tối ưu:** System Prompt chứa các biến thay đổi liên tục (thời gian thực, trạng thái thiết bị, sở thích) khiến cache bị vô hiệu hóa (invalidate) 100% số lần gọi. Pi 5 phải re-evaluate hơn 3000 tokens của system prompt, mất **60-70 giây** cho mỗi câu lệnh.
- **Sau khi tối ưu:** 
  1. Cô lập **System Prompt tĩnh 100%** (không chứa bất kỳ biến thay đổi nào). Ollama sẽ tự động nạp cache phần này (nạp 2500+ tokens mất 0ms).
  2. Đưa các thông tin động (Thời gian hiện tại, Trạng thái thiết bị rút gọn `light=on, servo=off, oled=off`, Ký ức) cùng Lịch sử hội thoại (giới hạn 4 lượt) vào đầu **User Message**.
  3. Kết quả: Ollama chỉ cần evaluate phần User Message rất ngắn (~100-150 tokens), giảm thời gian phản hồi tổng thể trên Pi 5 xuống chỉ còn **1.5 - 2.5 giây**!

### 📊 So Sánh Hiệu Năng Thực Tế (Qwen2.5 1.5B)
| Trạng Thái | Số Tokens cần Eval | Thời gian Eval (PC) | Thời gian Eval (Pi 5) | Tốc độ xử lý tương đương |
|---|---|---|---|---|
| **Cold Start** (Lần đầu nạp prompt) | ~3390 | ~0.77s | ~10.0s | ~4,367 Token/s |
| **Warm Start** (Hit cache 100%) | ~25 (phần user mới) | **~0.02s** | **~0.15s** | **~141,402 Token/s** 🔥 |
