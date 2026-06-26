"""
╔══════════════════════════════════════════════════════════╗
║     🏠  TRỢ LÝ NHÀ THÔNG MINH - VOICE CONTROL  🏠     ║
║            🆕 CHẾ ĐỘ BÁN LOCAL (SEMI-LOCAL)             ║
║                                                          ║
║  STT (Auto) → Ollama → MQTT/WebSearch → TTS (Auto)      ║
╚══════════════════════════════════════════════════════════╝

Luồng xử lý chính:
1. 🎤 Người dùng nói → STT chuyển thành text (Google / Whisper auto)
2. 🤖 Ollama phân tích → sinh lệnh JSON
3. 📡 MQTT gửi lệnh → ESP32  |  🔍 Web Search (nếu cần)
4. 📟 ESP32 thực thi → phản hồi OK
5. 💬 Sinh câu trả lời
6. 🔊 TTS phát loa (Edge-TTS / Piper auto)
"""

import logging
import sys
import time
import signal
import threading
import subprocess
from datetime import datetime
try:
    import yt_dlp
except ImportError:
    pass

from config import FEEDBACK_TIMEOUT, LOG_LEVEL, WEB_SEARCH_ENABLED
from stt_handler import STTHandler
from ollama_handler import generate_command, generate_response, generate_web_answer, ask_knowledge, test_ollama_connection
from mqtt_handler import MQTTHandler
from tts_handler import TTSHandler
from web_search import search_web, format_results_for_llm, check_internet
from weather_handler import get_weather
from lottery_handler import get_lottery, get_pending_lottery
from fuel_handler import get_fuel_price
from exchange_handler import get_exchange_rate, is_exchange_query
from gold_handler import get_gold_price, is_gold_query
from text_normalizer import normalize as normalize_text
from math_handler import detect_math
from province_handler import is_province_query, get_province_info
from memory_handler import UserMemoryManager

def detect_assistant_info(text: str) -> str | None:
    t = text.lower().strip()
    
    # Check if the query is about the assistant's capabilities
    capabilities_keywords = [
        "làm được gì", "làm được những gì", "có thể làm gì", "có thể làm được gì",
        "có chức năng gì", "chức năng của", "giúp gì được", "giúp được gì"
    ]
    is_capabilities = any(kw in t for kw in capabilities_keywords)
    
    # Check if the query is about the assistant's identity
    identity_keywords = ["là ai", "tên gì", "tên là gì", "ai tạo ra", "do ai tạo", "tên của em", "tên của bạn"]
    is_identity = any(kw in t for kw in identity_keywords)
    
    # Ensure it's about the assistant, not someone else
    about_assistant = any(w in t for w in ["bông", "bống", "bạn", "em", "trợ lý"]) or is_capabilities
    
    if is_capabilities and about_assistant:
        return (
            "Dạ, em có thể giúp anh điều khiển Đèn, Cửa và Tivi OLED; tra cứu thời tiết, giá xăng dầu, tỷ giá USD; "
            "xem kết quả xổ số; ghi nhớ thông tin; tính toán toán học và dịch thuật sang tiếng Anh anh nhé."
        )
        
    if is_identity and about_assistant:
        if "tạo" in t:
            return "Dạ, em là trợ lý thông minh Bông, được tạo ra để đồng hành và giúp đỡ anh trong cuộc sống hàng ngày ạ."
        else:
            return "Dạ, em là Bông, trợ lý nhà thông minh của anh ạ."
            
    return None


def generate_offline_response(text: str, feedbacks: list) -> str | None:
    if not feedbacks:
        return None
    
    for fb in feedbacks:
        if fb.get("status") != "OK":
            return None  # Fallback to Ollama if there's any error/timeout
            
    phrases = []
    text_lo = text.lower()
    
    for fb in feedbacks:
        dev = fb.get("device")
        state = fb.get("state")
        
        if dev == "light":
            if state == "on":
                if any(k in text_lo for k in ["nhấp nháy", "nhap nhay", "nháy", "nhay", "chớp", "chop"]):
                    phrases.append("nhấp nháy đèn")
                elif any(k in text_lo for k in ["mở", "mo"]):
                    phrases.append("mở đèn")
                else:
                    phrases.append("bật đèn")
            else:
                phrases.append("tắt đèn")
        elif dev == "servo":
            if state == "on":
                phrases.append("mở cửa")
            else:
                phrases.append("đóng cửa")
        elif dev == "oled":
            if "channel" in fb or any(k in text_lo for k in ["kênh", "kenh", "chuyển", "chuyen"]):
                ch = fb.get("channel", "")
                if "ronaldo" in ch.lower() or "cr7" in ch.lower():
                    phrases.append("chuyển sang kênh Ronaldo trên tivi")
                elif "messi" in ch.lower() or "m10" in ch.lower():
                    phrases.append("chuyển sang kênh Messi trên tivi")
                else:
                    phrases.append("chuyển kênh tivi")
            elif state == "on":
                if any(k in text_lo for k in ["mở", "mo"]):
                    phrases.append("mở tivi")
                else:
                    phrases.append("bật tivi")
            else:
                phrases.append("tắt tivi")
        else:
            return None  # Unknown device
            
    if not phrases:
        return None
        
    if len(phrases) == 1:
        action_str = phrases[0]
    else:
        action_str = " và ".join([", ".join(phrases[:-1]), phrases[-1]])
        
    return f"Dạ em đã {action_str} cho anh rồi ạ."



# ============================================================
# Logging Setup
# ============================================================
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL),
    format='%(asctime)s [%(name)s] %(levelname)s: %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger("SmartHome")

class MusicPlayer:
    """Trình phát nhạc YouTube ngầm dạng không cửa sổ"""
    def __init__(self):
        self.process = None

    def search_preview(self, query: str, with_filter: bool = True):
        """
        Tìm kiếm nhanh trên YouTube (KHÔNG download).
        Trả về (title, url) của kết quả đầu tiên khả dụng, hoặc None nếu không tìm thấy.
        Metadata ytsearch20 đã đủ thông tin — không cần re-fetch từng URL.
        """
        import os
        base_dir  = os.path.dirname(os.path.abspath(__file__))
        base_name = os.path.join(base_dir, "temp_bg_music")
        ydl_opts = {
            'format': '140/m4a[abr>0]/bestaudio[ext=m4a]/bestaudio',
            'outtmpl': f'{base_name}.%(ext)s',
            'quiet': True,
            'no_warnings': True,
            'socket_timeout': 10,
        }
        
        # Bộ lọc tùy chỉnh: kiểm tra độ dài và bỏ qua live stream
        def make_filter(max_dur: int):
            def custom_filter(info_dict, *, incomplete):
                if info_dict.get('is_live') or info_dict.get('live_status') == 'is_live':
                    return 'Video is a live stream'
                duration = info_dict.get('duration')
                if duration is not None and duration > max_dur:
                    return f'Video is too long ({duration}s)'
                return None
            return custom_filter

        if with_filter:
            ydl_opts['match_filter'] = make_filter(600)
        else:
            ydl_opts['match_filter'] = make_filter(10800)

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(f"ytsearch20:{query}", download=False)
            if not info:
                return None
            all_entries = [e for e in (info.get('entries') or []) if e and e.get('id')]
            if not all_entries:
                if with_filter:
                    return self.search_preview(query, with_filter=False)
                return None
            
            # Ưu tiên video có availability = 'public' (hoặc không có trường này = mặc định public)
            # Loại bỏ video rõ ràng không khả dụng từ metadata
            _BAD_AVAIL = {'private', 'premium_only', 'subscriber_only', 'needs_auth', 'unlisted'}
            good_entries = [
                e for e in all_entries
                if e.get('availability') not in _BAD_AVAIL
            ]
            entries = good_entries if good_entries else all_entries

            e = entries[0]
            return e.get('title', ''), e.get('webpage_url', '')
        except Exception as ex:
            logger.warning(f"[Music] search_preview lỗi: {ex}")
            return None

    def play(self, query: str):
        self.stop()
        threading.Thread(target=self._play_bg, args=(query,), daemon=True).start()

    def _play_bg(self, query: str):
        try:
            import os, glob
            base_dir  = os.path.dirname(os.path.abspath(__file__))
            base_name = os.path.join(base_dir, "temp_bg_music")

            # Xóa mọi file temp_bg_music.* cũ
            for old in glob.glob(f"{base_name}.*"):
                try: os.remove(old)
                except: pass

            def _build_opts(with_filter: bool) -> dict:
                opts = {
                    'format': '140/m4a[abr>0]/bestaudio[ext=m4a]/bestaudio',
                    'outtmpl': f'{base_name}.%(ext)s',
                    'quiet': True,
                    'no_warnings': True,
                    'socket_timeout': 15,
                }
                
                # Bộ lọc tùy chỉnh: kiểm tra độ dài và bỏ qua live stream
                def make_filter(max_dur: int):
                    def custom_filter(info_dict, *, incomplete):
                        if info_dict.get('is_live') or info_dict.get('live_status') == 'is_live':
                            return 'Video is a live stream'
                        duration = info_dict.get('duration')
                        if duration is not None and duration > max_dur:
                            return f'Video is too long ({duration}s)'
                        return None
                    return custom_filter

                if with_filter:
                    opts['match_filter'] = make_filter(600)
                else:
                    opts['match_filter'] = make_filter(10800)
                return opts

            def _get_entry(search: str, with_filter: bool):
                """Tải và trả về (entry, ydl_opts) hoặc (None, None).
                Tự động bỏ qua video bị khóa vùng/private/premium dựa trên metadata."""
                opts = _build_opts(with_filter)
                is_url = search.startswith("http") and "youtube.com" in search
                query_str = search if is_url else f"ytsearch20:{search}"
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(query_str, download=False)
                if not info:
                    return None, None
                if is_url or 'entries' not in info:
                    return info if info.get('id') else None, opts
                entries = info.get('entries') or []
                valid = [e for e in entries if e and e.get('id')]
                # Ưu tiên video public — lọc bỏ video rõ ràng không khả dụng từ metadata
                _BAD_AVAIL = {'private', 'premium_only', 'subscriber_only', 'needs_auth'}
                good = [e for e in valid if e.get('availability') not in _BAD_AVAIL]
                chosen = good[0] if good else (valid[0] if valid else None)
                return chosen, opts

            print(f"\n[Music] Đang tìm '{query}'...")

            # Lần 1: tìm với filter thời lượng < 600s
            entry, opts = _get_entry(query, with_filter=True)

            # Lần 2: nếu bị lọc hết → thử lại với giới hạn rộng hơn (30 phút)
            if not entry:
                print("[Music] Không tìm thấy với filter chuẩn, thử lại với giới hạn rộng hơn (30 phút)...")
                entry, opts = _get_entry(query, with_filter=False)

            if not entry:
                print(f"[Music] Không tìm thấy bài '{query}' phù hợp (hoặc bài hát dài quá 30 phút) trên YouTube.")
                return

            # Tải file thực tế
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([entry['webpage_url']])

            # Lấy đường dẫn file
            with yt_dlp.YoutubeDL(opts) as ydl2:
                music_path = ydl2.prepare_filename(entry)

            if not os.path.exists(music_path):
                # Chon file da tai xong - bo qua .part va .ytdl (dang tai do)
                # Ghi chu: .NA la duoi hop le khi yt-dlp khong xac dinh duoc dinh dang
                matches = [m for m in glob.glob(f"{base_name}.*") if not m.endswith(('.part', '.ytdl'))]
                if not matches:
                    print(f"[Music] File khong ton tai sau tai: {music_path}")
                    return
                music_path = matches[0]

            size_kb = os.path.getsize(music_path) // 1024
            title = entry.get('title', query)
            print(f"🎧 [Music] Đang phát: '{title}' ({size_kb} KB)")

            safe_path = music_path
            if os.name == 'nt':
                ps_script = (
                    f"Add-Type -AssemblyName presentationCore; "
                    f"$p = New-Object System.Windows.Media.MediaPlayer; "
                    f"$p.Open([System.Uri]::new('{safe_path}')); "
                    f"$p.Play(); "
                    f"Start-Sleep -Milliseconds 500; "
                    f"while ($p.NaturalDuration.HasTimeSpan -eq $false) {{ Start-Sleep -Milliseconds 100 }}; "
                    f"$dur = $p.NaturalDuration.TimeSpan.TotalMilliseconds; "
                    f"Start-Sleep -Milliseconds ($dur + 500)"
                )
                self.process = subprocess.Popen(
                    ["powershell", "-WindowStyle", "Hidden", "-Command", ps_script],
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
            else:  # Linux / Raspberry Pi
                # Thử lần lượt: mpv → vlc → aplay (wav) / mpg123 (mp3)
                players = [
                    ["mpv", "--no-video", "--really-quiet", safe_path],
                    ["vlc", "--intf", "dummy", "--play-and-exit", safe_path],
                    ["mpg123", "-q", safe_path],
                ]
                launched = False
                for player_cmd in players:
                    try:
                        self.process = subprocess.Popen(
                            player_cmd,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL
                        )
                        launched = True
                        break
                    except FileNotFoundError:
                        continue
                if not launched:
                    print("[Music] Không tìm thấy trình phát nạc (cài mpv: sudo apt install mpv)")
        except Exception as e:
            print(f"Lỗi tải nhạc nền: {e}")

    def stop(self):
        if self.process:
            self.process.kill()
            self.process = None
        # Xóa file tạm ngay lập tức để giải phóng dung lượng bộ nhớ
        import os, glob
        base_dir  = os.path.dirname(os.path.abspath(__file__))
        base_name = os.path.join(base_dir, "temp_bg_music")
        for old in glob.glob(f"{base_name}.*"):
            try: os.remove(old)
            except: pass

class SmartHomeAssistant:
    """Trợ lý nhà thông minh - điều khiển bằng giọng nói (Semi-Local)."""
    
    def __init__(self, mock_esp=False):
        self.mock_esp = mock_esp
        self.stt = STTHandler()
        self.tts = TTSHandler()
        self.mqtt = MQTTHandler(on_feedback_callback=self._on_device_feedback)
        self.running = False
        self.music_player = MusicPlayer()
        self.chat_history = []  # Bộ nhớ lưu tối đa 2 đoạn hội thoại gần nhất
        self.memory = UserMemoryManager()
    
    def _on_device_feedback(self, feedback: dict):
        """Callback khi nhận phản hồi từ ESP32."""
        status = feedback.get("status", "?")
        device = feedback.get("device", "?")
        state  = feedback.get("state", "?")
        logger.info(f"📟 ESP32 → {device}: {status} (state={state})")

    @staticmethod
    def _song_similarity(a: str, b: str) -> float:
        """Đo độ tương đồng giữa 2 tên bài (0.0 → hoàn toàn khác, 1.0 → giống hệt)."""
        from difflib import SequenceMatcher
        a, b = a.lower().strip(), b.lower().strip()
        # Tính theo từ chung
        words_a = set(a.split())
        words_b = set(b.split())
        common = words_a & words_b
        union  = words_a | words_b
        jaccard = len(common) / max(len(union), 1)
        # Kết hợp với sequence match
        seq = SequenceMatcher(None, a, b).ratio()
        return (jaccard + seq) / 2

    @staticmethod
    def _clean_title(title: str) -> str:
        """Don ten bai YouTube de TTS doc duoc: xoa tag thua, cat ngan neu qua dai."""
        import re
        # Buoc 1: Xoa phan sau dau |
        title = re.sub(r'\s*\|.*$', '', title).strip()
        # Buoc 2: Xoa tu khoa noise o cuoi
        title = re.sub(
            r'\s*(official\s*(music\s*)?video|official\s*mv|official\s*audio|'
            r'lyric(s)?\s*video|lyrics|music\s*video|\bmv\b|audio|video\s*clip)\s*$',
            '', title, flags=re.I
        ).strip()
        # Buoc 3: Xoa (ft. X) va (feat. X)
        title = re.sub(r'\s*\(\s*f(?:ea)?t\.?[^)]*\)', '', title, flags=re.I).strip()
        # Buoc 4: Don ky tu thua
        title = re.sub(r'\s{2,}', ' ', title).strip(' |-')
        # Buoc 5: Neu ten bai qua dai (playlist/compile), chi lay phan dau truoc dau '-'
        # Vi du: 'Nhac Chill TikTok - Nhac Lofi Buon Hot Nhat...' -> 'Nhac Chill TikTok'
        if len(title) > 45:
            # Cat tai dau '-' dau tien (hoac '–') neu co
            short = re.split(r'\s[-–]\s', title)[0].strip()
            if len(short) >= 5:  # Dam bao con lai co nghia
                title = short
        # Buoc 6: Gioi han toi da 60 ky tu de TTS khong qua dai
        if len(title) > 60:
            title = title[:57].rsplit(' ', 1)[0] + '...'
        return title
    def listen_yesno(self, timeout_s: int = 6) -> bool | None:
        """
        Nghe câu trả lời có/không từ người dùng.
        Trả về: True = đồng ý, False = từ chối, None = không rõ / hết giờ
        """
        YES = {
            "có", "đúng", "phải", "ừ", "oke", "ok", "vâng", "uh", "yes", "yeah", "right",
            "bật", "bật đi", "bật luôn", "mở", "mở đi", "chạy đi", "chuẩn", "được",
            "được rồi", "có đi", "nghe đó", "nghe đi", "cứ bật",
            "bật lên", "thôi bật", "đúng rồi", "chính xác", "ừ đi", "bật thôi",
        }
        NO  = {"không", "sai", "khác", "no", "nope", "thôi", "đừng", "không đúng", "không phải"}
        try:
            raw = self.stt.listen()
            if not raw:
                return None
            words = set(raw.lower().split())
            if words & YES:
                return True
            if words & NO:
                return False
        except Exception:
            pass
        return None

    def detect_memory_command(self, text: str) -> dict | None:
        """
        Nhận diện và phân tích nhanh yêu cầu ghi nhớ hoặc quên từ câu nói của người dùng.
        """
        text_lo = text.lower().strip()
        # Xóa các cụm từ gọi đầu câu (wake words) nếu có
        wake_words = ["bông ơi", "bống ơi", "này bông", "bông đâu rồi", "ê bông", "bông"]
        for w in wake_words:
            if text_lo.startswith(w):
                text_lo = text_lo[len(w):].strip()
                break
                
        # Loại bỏ các từ đệm cảm thán cuối câu bằng regex lặp để tránh lỗi strip() ký tự tiếng Việt
        import re
        text_lo = text_lo.strip(" .,?!")
        while True:
            new_text = re.sub(r'\s+(nhé|nha|ạ|đi|nhé\s+ạ|nha\s+bông|ơi)$', '', text_lo, flags=re.I)
            if new_text == text_lo:
                break
            text_lo = new_text.strip(" .,?!")
        
        # 1. Phát hiện yêu cầu QUÊN sở thích / ghi nhớ
        forget_patterns = ["quên sở thích", "quên chuyện", "quên việc", "quên đi", "xóa nhớ", "quên giúp", "quên giùm"]
        for p in forget_patterns:
            if text_lo.startswith(p):
                fact = text_lo[len(p):].strip()
                if fact:
                    return {"action": "forget", "fact": fact}
            elif f" {p} " in f" {text_lo} ":
                parts = text_lo.split(p, 1)
                fact = parts[1].strip()
                if fact:
                    return {"action": "forget", "fact": fact}
                    
        # 2. Phát hiện yêu cầu NHỚ sở thích / thông tin
        remember_patterns = ["nhớ là", "ghi nhớ giúp", "ghi nhớ giùm", "nhớ giúp", "nhớ giùm", "ghi nhớ là", "ghi nhớ"]
        for p in remember_patterns:
            if text_lo.startswith(p):
                fact = text_lo[len(p):].strip()
                if fact:
                    return {"action": "remember", "fact": fact}
            elif f" {p} " in f" {text_lo} ":
                parts = text_lo.split(p, 1)
                fact = parts[1].strip()
                if fact:
                    return {"action": "remember", "fact": fact}
                    
        return None

    
    def initialize(self) -> bool:
        """Khởi tạo tất cả các thành phần."""
        print("\n" + "=" * 58)
        print("  🏠  KHỞI TẠO TRỢ LÝ NHÀ THÔNG MINH (BÁN LOCAL)")
        print("=" * 58)
        
        # Hiển thị trạng thái mạng
        has_net = check_internet()
        print(f"\n🌐 Trạng thái mạng: {'✅ Có mạng' if has_net else '📴 Không có mạng (chế độ offline)'}")
        
        errors = []
        
        # 1. Kiểm tra Ollama
        print("\n[1/4] 🤖 Kiểm tra Ollama...", end=" ")
        if test_ollama_connection():
            print("✓")
        else:
            print("✗")
            errors.append("Ollama không kết nối được. Chạy: ollama serve")
        
        # 2. Kết nối MQTT
        print("[2/4] 📡 Kết nối MQTT Broker...", end=" ")
        if self.mqtt.connect():
            print("✓")
        else:
            if self.mock_esp:
                print("⚠️ (Bỏ qua - do đang chạy chế độ Mock ESP)")
            else:
                print("✗")
                errors.append("MQTT Broker không kết nối được. Chạy Mosquitto trước. Hoặc thêm flag --mock-esp để test giả lập.")
        
        # 3. Khởi tạo STT
        print("[3/4] 🎤 Khởi tạo Microphone + STT...", end=" ")
        if self.stt.initialize():
            print("✓")
        else:
            print("✗")
            errors.append("Microphone không khả dụng.")
        
        # 4. Khởi tạo TTS
        print("[4/4] 🔊 Khởi tạo TTS...", end=" ")
        if self.tts.initialize():
            print("✓")
        else:
            print("✗ (sẽ dùng text fallback)")
        
        if errors:
            print("\n⚠️  CÁC LỖI CẦN KHẮC PHỤC:")
            for err in errors:
                print(f"  ❌ {err}")
            return False
        
        # Hiển thị tính năng web search
        if WEB_SEARCH_ENABLED:
            if has_net:
                print("\n🔍 Web Search: ✅ Sẵn sàng (có mạng)")
            else:
                print("\n🔍 Web Search: ⚠️ Tạm vô hiệu (mất mạng, sẽ tự bật lại khi có)")

        print("\n✅ Tất cả thành phần đã sẵn sàng!")
        return True
    
    # ── Cờ theo dõi câu hỏi follow-up đang chờ trả lời ──
    _pending_followup: str = ""  # Nội dung câu hỏi Bông đã hỏi (rỗng = không có)

    def _log_metrics(self, text: str, source: str = 'fast_path'):
        """Ghi metrics hiệu suất vào /tmp/bong_metrics.json (mọi loại lệnh)."""
        try:
            import json as _jm, os as _om, datetime as _dm
            _path = '/tmp/bong_metrics.json'
            _elapsed = round(time.time() - self._cmd_t0, 2)

            # RAM
            _ram_used, _ram_total, _ram_pct = 0, 0, 0
            try:
                with open('/proc/meminfo') as _f:
                    _ml = _f.readlines()
                _ram_total = int(_ml[0].split()[1]) // 1024
                _ram_avail = int(_ml[2].split()[1]) // 1024
                _ram_used  = _ram_total - _ram_avail
                _ram_pct   = round(_ram_used / _ram_total * 100, 1) if _ram_total else 0
            except Exception:
                pass

            # Swap
            _swap_used, _swap_total = 0, 0
            try:
                with open('/proc/meminfo') as _sf:
                    _sm = _sf.read()
                import re as _re
                _swap_total = int(_re.search(r'SwapTotal:\s+(\d+)', _sm).group(1)) // 1024
                _swap_free  = int(_re.search(r'SwapFree:\s+(\d+)', _sm).group(1)) // 1024
                _swap_used  = _swap_total - _swap_free
            except Exception:
                pass

            # Đọc file hiện tại để merge Ollama metrics
            existing = {}
            if _om.path.exists(_path):
                try:
                    with open(_path, encoding='utf-8') as _ef:
                        existing = _jm.load(_ef)
                except Exception:
                    pass

            # Lịch sử lệnh
            _hist = existing.get('history', [])
            _hist.append({
                'command': text[:50],
                'response_time_s': _elapsed,
                'g_tps': existing.get('g_tps', 0),
                'ollama_total_s': existing.get('ollama_total_s', 0),
                'source': source,
                'ram_used_mb': _ram_used,
                'time': _dm.datetime.now().strftime('%H:%M:%S'),
            })
            if len(_hist) > 10:
                _hist = _hist[-10:]

            existing.update({
                'last_command': text[:60],
                'response_time_s': _elapsed,
                'source': source,
                'timestamp': _dm.datetime.now().strftime('%H:%M:%S'),
                'ram_used_mb': _ram_used,
                'ram_total_mb': _ram_total,
                'ram_pct': _ram_pct,
                'swap_used_mb': _swap_used,
                'swap_total_mb': _swap_total,
                'history': _hist,
            })
            with open(_path, 'w', encoding='utf-8') as _wf:
                _jm.dump(existing, _wf, ensure_ascii=False)
            print(f"⏱️  [Monitor] {source} | Response: {_elapsed:.2f}s | RAM: {_ram_used}/{_ram_total} MB ({_ram_pct}%)")
        except Exception:
            pass

    def process_voice_command(self, text: str) -> bool:
        """
        Xử lý một câu lệnh giọng nói (Hỗ trợ nhồi nhiều lệnh cùng lúc).
        
        Luồng: text → [Normalizer] → Ollama → [MQTT/Search...] → TTS
        """
        _t0 = time.time()  # Bắt đầu đo thời gian phản hồi tổng
        self._cmd_t0 = _t0   # Accessible by _log_metrics() từ fast-paths
        print(f"\n{'─' * 50}")
        print(f"🗣️  Bạn nói: \"{text}\"")

        # ── Bước 0.3: Nếu có câu hỏi follow-up đang chờ → xử lý có/không ngay ──
        pending = get_pending_lottery()
        if pending:
            YES = {"có", "ừ", "ok", "oke", "được", "muốn", "nghe", "có đi", "vâng", "uh", "yes", "yeah"}
            NO  = {"không", "thôi", "đừng", "khỏi", "no", "nope"}
            words = set(text.lower().split())
            if words & YES:
                print(f"  ✅ [Follow-up] Xác nhận có → trả kết quả cũ")
                print(f"💬 Trả lời: {pending}")
                self.tts.speak(pending)
                self.chat_history.append({"role": "Người dùng", "content": text})
                self.chat_history.append({"role": "Trợ lý",    "content": pending})
                if len(self.chat_history) > 8:
                    self.chat_history = self.chat_history[-8:]
                return False
            elif words & NO:
                print(f"  ❌ [Follow-up] Xác nhận không → hủy")
                msg = "Dạ anh cứ gọi em khi cần nhé."
                self.tts.speak(msg)
                return False
            # Không rõ → cườ luồng bình thường (pending đã xóa bởi get_pending_lottery)

        text = normalize_text(text)

        # ── Bước 0.5: Kiểm tra phép toán → tính luôn, bỏ qua Ollama ──
        math_result = detect_math(text)
        if math_result:
            print(f"🔢 [Math] Tính toán cục bộ: {math_result}")
            print(f"💬 Trả lời: {math_result}")
            self.tts.speak(math_result)
            self.chat_history.append({"role": "Người dùng", "content": text})
            self.chat_history.append({"role": "Trợ lý",    "content": math_result})
            if len(self.chat_history) > 8:
                self.chat_history = self.chat_history[-8:]
            self._log_metrics(text, 'math')
            return False   # Không phải follow-up

        # ── Bước 0.51: Kiểm tra thông tin/chức năng trợ lý Bông → trả lời offline ──
        assistant_info = detect_assistant_info(text)
        if assistant_info:
            print(f"🤖 [Assistant Info] Trả lời offline: {assistant_info}")
            print(f"💬 Trả lời: {assistant_info}")
            self.tts.speak(assistant_info)
            self.chat_history.append({"role": "Người dùng", "content": text})
            self.chat_history.append({"role": "Trợ lý",    "content": assistant_info})
            if len(self.chat_history) > 8:
                self.chat_history = self.chat_history[-8:]
            self._log_metrics(text, 'assistant_info')
            return False


        # ── Bước 0.55: Tra cứu tỉnh thành (NQ 202/2025) → offline, không cần Ollama ──
        if is_province_query(text):
            prov_result = get_province_info(text)
            if prov_result:
                print(f"🗺️  [Province] Tra cứu offline: {prov_result}")
                print(f"💬 Trả lời: {prov_result}")
                self.tts.speak(prov_result)
                self.chat_history.append({"role": "Người dùng", "content": text})
                self.chat_history.append({"role": "Trợ lý",    "content": prov_result})
                if len(self.chat_history) > 8:
                    self.chat_history = self.chat_history[-8:]
                self._log_metrics(text, 'province')
                return False
            # Nếu không tìm thấy trong bảng cục bộ → để web search xử lý bình thường

        # ── Bước 0.6: Kiểm tra yêu cầu Ghi nhớ / Quên → xử lý luôn, bỏ qua Ollama ──
        memory_cmd = self.detect_memory_command(text)
        if memory_cmd:
            action = memory_cmd["action"]
            fact = memory_cmd["fact"]
            if action == "remember":
                reply = self.memory.remember_fact(fact)
            else:  # forget
                count, removed = self.memory.forget_fact(fact)
                if count > 0:
                    reply = f"Dạ, em đã xóa ghi nhớ về '{fact}' khỏi bộ nhớ rồi ạ."
                else:
                    reply = f"Dạ, em không tìm thấy thông tin nào liên quan đến '{fact}' trong bộ nhớ để xóa ạ."
            
            print(f"🧠 [Memory] Xử lý trực tiếp: {action} -> '{fact}'")
            print(f"💬 Trả lời: {reply}")
            self.tts.speak(reply)
            self.chat_history.append({"role": "Người dùng", "content": text})
            self.chat_history.append({"role": "Trợ lý",    "content": reply})
            if len(self.chat_history) > 8:
                self.chat_history = self.chat_history[-8:]
            self._log_metrics(text, 'memory')
            return False   # Không phải follow-up

        # ── Bước 0.7: Fast-path câu hỏi giờ/ngày/tháng/năm → trả lời ngay, không qua Ollama ──
        _text_lo = text.lower()
        _datetime_triggers = [
            ("mấy giờ", "giờ"),
            ("bây giờ", "giờ"),
            ("hôm nay thứ", "thu"),
            ("thứ mấy", "thu"),
            ("hôm nay ngày", "ngay"),
            ("ngày bao nhiêu", "ngay"),
            ("ngày mấy", "ngay"),
            ("tháng mấy", "thang"),
            ("tháng này", "thang"),
            ("tháng bao nhiêu", "thang"),
            ("năm nay", "nam"),
            ("năm bao nhiêu", "nam"),
        ]
        _matched_dt = next((cat for trigger, cat in _datetime_triggers if trigger in _text_lo), None)
        if _matched_dt:
            _now = datetime.now()
            _days_vi = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
            _dow = _days_vi[_now.weekday()]
            if _matched_dt == "giờ":
                _reply = f"Dạ, bây giờ là {_now.strftime('%H:%M')} anh nhé."
            elif _matched_dt == "thu":
                _reply = f"Dạ, hôm nay là {_dow}, ngày {_now.day}/{_now.month}/{_now.year} anh nhé."
            elif _matched_dt == "ngay":
                _reply = f"Dạ, hôm nay là ngày {_now.day} tháng {_now.month} năm {_now.year} ({_dow}) anh nhé."
            elif _matched_dt == "thang":
                _reply = f"Dạ, tháng này là tháng {_now.month} năm {_now.year} anh nhé."
            else:  # nam
                _reply = f"Dạ, năm nay là năm {_now.year} anh nhé."
            print(f"🕐 [DateTime] Fast-path: {_reply}")
            print(f"💬 Trả lời: {_reply}")
            self.tts.speak(_reply)
            self.chat_history.append({"role": "Người dùng", "content": text})
            self.chat_history.append({"role": "Trợ lý",    "content": _reply})
            if len(self.chat_history) > 8:
                self.chat_history = self.chat_history[-8:]
            self._log_metrics(text, 'datetime')
            return False

        # ── Bước 0.72: Fast-path từ chối dịch các ngôn ngữ khác ngoài tiếng Anh ──
        _translation_indicators = ["dịch", "dich", "tiếng", "tieng", "sang"]
        if any(w in _text_lo for w in _translation_indicators):
            _cjk_langs = ["trung", "nhật", "nhat", "hàn", "han", "pháp", "phap", "đức", "duc", "nga", "tây ban nha", "tay ban nha", "ý", "y"]
            has_other_lang = any(l in _text_lo for l in _cjk_langs)
            has_english = any(e in _text_lo for e in ["tiếng anh", "tieng anh", "english"])
            if has_other_lang and not has_english:
                _reply = "Dạ em chỉ dịch sang tiếng Anh thôi anh ạ."
                print(f"🌐 [Translation] Từ chối dịch sang ngôn ngữ khác: '{text}'")
                print(f"💬 Trả lời: {_reply}")
                self.tts.speak(_reply)
                self.chat_history.append({"role": "Người dùng", "content": text})
                self.chat_history.append({"role": "Trợ lý",    "content": _reply})
                if len(self.chat_history) > 8:
                    self.chat_history = self.chat_history[-8:]
                self._log_metrics(text, 'trans_reject')
                return False

        # ── Bước 0.73: Fast-path dịch tiếng Việt → tiếng Anh ──────────────
        # Phát hiện pattern: "X trong tiếng Anh là gì", "dịch X sang tiếng Anh",
        # "tôi muốn hỏi X trong tiếng Anh", "X tiếng Anh là gì"
        _vi_to_en_phrase = None
        _vi_en_patterns = [
            r'(?:tôi muốn hỏi\s+)?(.+?)\s+trong tiếng anh(?:\s+là gì|\s+đọc thế nào|\s+như thế nào)?',
            r'(?:tôi muốn hỏi\s+)?(.+?)\s+tiếng anh(?:\s+là gì|\s+đọc thế nào|\s+như thế nào)?$',
            r'dịch\s+(.+?)\s+sang tiếng anh',
            r'(.+?)\s+(?:có nghĩa|nghĩa)\s+(?:là gì\s+)?trong tiếng anh',
            r'(.+?)\s+nói tiếng anh(?:\s+là gì|\s+như thế nào)?',
        ]
        import re as _re_trans
        # Chỉ xử lý nếu câu hỏi thực sự liên quan đến dịch sang tiếng Anh
        _has_en_indicator = any(w in _text_lo for w in ["tiếng anh", "tieng anh", "english"])
        if _has_en_indicator:
            _t_clean = _text_lo
            # Loại bỏ wake words
            for _ww in ["bông ơi", "bống ơi", "này bông", "ê bông", "vậy ", "thì "]:
                _t_clean = _t_clean.replace(_ww, "").strip()
            for _pat in _vi_en_patterns:
                _m = _re_trans.match(_pat, _t_clean)
                if _m:
                    _vi_to_en_phrase = _m.group(1).strip().strip(".,?! ")
                    break

        if _vi_to_en_phrase and len(_vi_to_en_phrase) >= 2:
            print(f"🌐 [Translation VI→EN] Fast-path dịch: '{_vi_to_en_phrase}'")
            from config import OLLAMA_MODEL
            import ollama as _ollama_trans
            try:
                _trans_prompt = (
                    f'Dịch cụm từ tiếng Việt "{_vi_to_en_phrase}" sang tiếng Anh.\n'
                    f'Trả lời 1 câu ngắn bằng tiếng Việt theo mẫu:\n'
                    f'Dạ, "{_vi_to_en_phrase}" trong tiếng Anh là "[từ/cụm từ tiếng Anh]" anh nhé.'
                )
                _trans_resp = _ollama_trans.chat(
                    model=OLLAMA_MODEL,
                    messages=[{'role': 'user', 'content': _trans_prompt}],
                    options={'temperature': 0.1, 'num_predict': 80}
                )
                _reply = _trans_resp['message']['content'].strip()
                # Đảm bảo câu trả lời bằng tiếng Việt (không phải tiếng Anh)
                if _reply and not _reply.lower().startswith(('da,', 'dạ,')):
                    _reply = f"Dạ, \"{_vi_to_en_phrase}\" trong tiếng Anh là \"{_reply.strip('.')}\" anh nhé."
            except Exception as _te:
                # Fallback offline cho các từ thông dụng
                _common_vi_en = {
                    'xin chào': 'Hello', 'chào': 'Hello / Hi',
                    'cảm ơn': 'Thank you', 'cám ơn': 'Thank you',
                    'tạm biệt': 'Goodbye / Bye',
                    'xin lỗi': 'Sorry / Excuse me',
                    'bạn khỏe không': 'How are you?',
                    'tôi yêu bạn': 'I love you',
                    'tôi tên là': 'My name is',
                    'không có gì': "You're welcome / No problem",
                    'vâng': 'Yes', 'không': 'No',
                    'được rồi': 'Okay / Alright',
                    'giúp tôi': 'Help me',
                    'tôi không hiểu': "I don't understand",
                }
                _found = next((en for vi, en in _common_vi_en.items() if vi in _vi_to_en_phrase), None)
                if _found:
                    _reply = f"Dạ, \"{_vi_to_en_phrase}\" trong tiếng Anh là \"{_found}\" anh nhé."
                else:
                    _reply = f"Dạ, em đang gặp sự cố kết nối, anh thử lại nhé ạ."

            print(f"💬 Trả lời: {_reply}")
            self.tts.speak(_reply)
            self.chat_history.append({"role": "Người dùng", "content": text})
            self.chat_history.append({"role": "Trợ lý",    "content": _reply})
            if len(self.chat_history) > 8:
                self.chat_history = self.chat_history[-8:]
            self._log_metrics(text, 'translation')
            return False


        # ── Bước 0.75: Fast-path tắt nhạc / im lặng / dừng lại ──────────
        _stop_triggers = [
            "tắt nhạc", "dừng nhạc", "thôi đừng bật", "im lặng", 
            "im đi", "dừng lại", "kệ đi", "kệ nó đi", "thôi kệ"
        ]
        if any(w in _text_lo for w in _stop_triggers):
            print(f"🛑 [Stop] Fast-path tắt nhạc / dừng lại: '{text}'")
            self.music_player.stop()
            _reply = "Dạ em đã tắt nhạc rồi ạ."
            print(f"💬 Trả lời: {_reply}")
            self.tts.speak(_reply)
            self.chat_history.append({"role": "Người dùng", "content": text})
            self.chat_history.append({"role": "Trợ lý",    "content": _reply})
            if len(self.chat_history) > 8:
                self.chat_history = self.chat_history[-8:]
            self._log_metrics(text, 'stop_music')
            return False

        # ── Bước 0.78: Fast-path hỏi trạng thái thiết bị ───────────────────
        _status_query_triggers = ["đang bật không", "đang tắt không", "đang mở không", "đang đóng không", "trạng thái", "có đang mở", "có đang bật"]
        is_status_query = any(w in _text_lo for w in _status_query_triggers) or (
            any(d in _text_lo for d in ["đèn", "cửa", "tivi"]) and any(q in _text_lo for q in ["đang", "trạng thái"])
        )
        if is_status_query:
            current_states = self.mqtt.get_device_states()
            target_device = None
            device_name_map = {
                "light": ["đèn", "den", "bóng đèn", "điện"],
                "servo": ["cửa", "cua", "cánh cửa", "cửa ra vào"],
                "oled": ["tivi", "ti vi", "oled", "tv", "màn hình"]
            }
            for dev_id, names in device_name_map.items():
                if any(n in _text_lo for n in names):
                    target_device = dev_id
                    break
            
            if target_device:
                state = current_states.get(target_device, "off")
                dev_desc = "Đèn" if target_device == "light" else ("Cửa" if target_device == "servo" else "Tivi")
                
                if target_device == "servo":
                    state_desc = "đang mở" if state == "on" else "đang đóng"
                else:
                    state_desc = "đang bật" if state == "on" else "đang tắt"
                    
                _reply = f"Dạ, {dev_desc.lower()} {state_desc} anh nhé."
                print(f"🏠 [Status] Fast-path hỏi trạng thái thiết bị: '{text}' -> {target_device} ({state})")
                print(f"💬 Trả lời: {_reply}")
                self.tts.speak(_reply)
                self.chat_history.append({"role": "Người dùng", "content": text})
                self.chat_history.append({"role": "Trợ lý",    "content": _reply})
                if len(self.chat_history) > 8:
                    self.chat_history = self.chat_history[-8:]
                self._log_metrics(text, 'device_status')
                return False

        # ── Bước 0.8: Fast-path tự động kể chuyện ngắn ───────────────────
        has_story_request = ("kể" in _text_lo or "ke" in _text_lo) and any(x in _text_lo for x in ["chuyện", "chuyển", "truyện", "truyen"])
        if has_story_request:
            print(f"📖 [Story] Fast-path kể chuyện: '{text}'")
            from config import OLLAMA_MODEL
            import ollama
            try:
                story_resp = ollama.chat(
                    model=OLLAMA_MODEL,
                    messages=[
                        {'role': 'system', 'content': 'Bạn là Bông, trợ lý thông minh. Hãy kể một câu chuyện vui cực kỳ ngắn gọn, hài hước (dưới 60 từ) bằng tiếng Việt để người dùng nghe giải trí.'},
                        {'role': 'user', 'content': text}
                    ],
                    options={'temperature': 0.8, 'num_predict': 200}
                )
                _reply = story_resp['message']['content'].strip()
                from ollama_handler import clean_llm_output
                _reply = clean_llm_output(_reply)
            except Exception as e:
                print(f"Lỗi khi kể chuyện: {e}")
                _reply = "Dạ, có một con vịt đi kiếm ăn nhưng quên mang mỏ, thế là nó đành đi về. Câu chuyện hết rồi ạ!"
            
            print(f"💬 Trả lời: {_reply}")
            self.tts.speak(_reply)
            self.chat_history.append({"role": "Người dùng", "content": text})
            self.chat_history.append({"role": "Trợ lý",    "content": _reply})
            if len(self.chat_history) > 8:
                self.chat_history = self.chat_history[-8:]
            self._log_metrics(text, 'story')
            return False

        _junk_exact = [
            "tạch", "tạch hôm nay", "nghe không", "alo", "thử mic", 
            "có nghe không", "ờ", "à", "ừ", "test", "alo alo", "nghe chưa"
        ]
        _clean_for_junk = text.replace(".", "").replace("!", "").replace("?", "").strip().lower()
        if _clean_for_junk in _junk_exact:
            _reply = "Dạ anh nói lại được không ạ, em chưa nghe rõ."
            print(f"🗑️ [GarbageFilter] Bỏ qua câu vô nghĩa: '{text}'")
            print(f"💬 Trả lời: {_reply}")
            self.tts.speak(_reply)
            self._log_metrics(text, 'garbage')
            return False

        current_states = self.mqtt.get_device_states()
        response_json = generate_command(text, current_states, self.chat_history)
        print(f"📋 Lệnh tổng: {response_json}")
        
        # Lấy mảng lệnh
        commands = response_json.get("commands", [])
        if not commands: # Fallback nếu AI lú quên mất chuẩn array
            if "action" in response_json:
                commands = [response_json]
            else:
                commands = [{"action": "chat", "response": "Xin lỗi, câu lệnh phức tạp quá."}]

        # ── 🛡️ SAFETY NET 3: Tránh Ollama ảo tưởng lệnh thiết bị khi muốn chat/kể chuyện ────
        _device_actions = {"turn_on", "turn_off", "blink", "status", "change_channel"}
        _chat_intent_kws = ["kể", "chuyen", "chuyện", "tâm sự", "tam su", "nói chuyện", "noi chuyen", "thơ", "tho", "kể chuyện", "ke chuyen", "truyện", "truyen"]
        _device_control_kws = ["bật", "bat", "mở", "mo", "tắt", "tat", "đóng", "dong", "nhấp nháy", "nhap nhay", "nháy", "nhay", "trạng thái", "trang thai", "kiểm tra", "kiem tra", "kênh", "kenh", "chuyển", "chuyen", "on", "off"]

        has_device_action = any(c.get("action") in _device_actions for c in commands)
        if has_device_action:
            txt_lo = text.lower()
            from config import DEVICES
            device_mentioned = any(
                alias in txt_lo
                for dev_id, dev_info in DEVICES.items()
                for alias in dev_info.get("names", []) + [dev_id]
            )
            has_chat_kw = any(k in txt_lo for k in _chat_intent_kws)
            has_control_kw = any(k in txt_lo for k in _device_control_kws)
            
            if not device_mentioned and (has_chat_kw or not has_control_kw):
                print(f"  🛡️ [Safety 3] Ollama sinh lệnh thiết bị ảo tưởng cho câu chat/kể chuyện → override sang chat: '{text}'")
                from config import OLLAMA_MODEL
                import ollama
                try:
                    chat_resp = ollama.chat(
                        model=OLLAMA_MODEL,
                        messages=[
                            {'role': 'system', 'content': 'Bạn là Bông, trợ lý nhà thông minh. Xưng "em", gọi "anh". Hãy trò chuyện hoặc kể chuyện/tâm sự cực ngắn gọn, vui vẻ theo yêu cầu của người dùng.'},
                            {'role': 'user', 'content': text}
                        ],
                        options={'temperature': 0.7, 'num_predict': 150}
                    )
                    reply_text = chat_resp['message']['content'].strip()
                    from ollama_handler import clean_llm_output
                    reply_text = clean_llm_output(reply_text)
                except Exception as e:
                    print(f"Lỗi khi sinh câu trả lời chat fallback: {e}")
                    reply_text = "Dạ, em nghe đây ạ. Anh muốn em kể chuyện hay làm gì thế ạ?"
                
                commands = [{"action": "chat", "response": reply_text}]

        # ── 🛡️ SAFETY NET: Force web_search nếu Ollama bỏ qua quy tắc ──────────
        # Model nhỏ hay tự trả lời bằng `chat` cho câu hỏi thực tế → override
        _FORCE_NEWS = [
            "thủ tướng", "tổng bí thư", "chủ tịch nước", "bộ trưởng",
            "chủ tịch quốc hội", "lãnh đạo", "bí thư", "tổng thống",
            "thủ lĩnh", "lãnh tụ", "cầm quyền",
        ]
        _FORCE_GENERAL = [
            "giá xăng", "giá dầu", "giá vàng", "tỷ giá",
            "thời tiết", "nhiệt độ", "xổ số", "kết quả xổ",
            "tin tức", "tin nóng", "vé số", "kqxs",
            "giải đặc biệt", "giải nhất", "giải nhì", "giải ba",
            "giải tư", "giải năm", "giải sáu", "giải bảy", "giải tám", "giải đb",
            # Câu hỏi về mã tỉnh / biển số xe → Ollama hay trả lời sai từ bộ nhớ
            "tỉnh nào", "thành phố nào", "biển số", "mã tỉnh",
        ]
        _time_ctx = ["hiện tại", "hiện nay", "hôm nay", "bây giờ",
                     "là ai", "là anh", "là gì", "đang là", "mới nhất"]

        # Chỉ override khi Ollama chỉ trả về duy nhất 1 lệnh chat
        only_chat = (
            len(commands) == 1 and commands[0].get("action") == "chat"
        )
        if only_chat:
            txt_lo = text.lower()
            # Kiểm tra nhóm news (lãnh đạo, giá, tin tức)
            is_news_topic = any(k in txt_lo for k in _FORCE_NEWS)
            is_general_topic = any(k in txt_lo for k in _FORCE_GENERAL)
            has_time_ctx = any(k in txt_lo for k in _time_ctx)

            if is_news_topic and has_time_ctx:
                # Tạo query sạch từ text gốc (bỏ wake word)
                clean_q = txt_lo.replace("bông ơi", "").replace("bông đâu", "").strip()
                # Bỏ đuôi "là anh" / "là gì" → làm từ khóa tìm kiếm
                import re as _re
                clean_q = _re.sub(r'\b(là anh|là gì|là ai|là ông|đang là)\b.*$', '', clean_q).strip()
                print(f"  🛡️ [Safety] Ollama trả chat cho câu hỏi lãnh đạo → override web_search: '{clean_q}'")
                commands = [{"action": "web_search", "query": clean_q, "search_type": "news"}]
            elif is_general_topic:
                clean_q = txt_lo.replace("bông ơi", "").replace("bông đâu", "").strip()
                import re as _re
                clean_q = _re.sub(r'\b(là anh|là gì|là ai|đang là)\b.*$', '', clean_q).strip()
                
                # NẾU câu hỏi liên quan đến giải xổ số mà không ghi rõ tỉnh → ghép thêm lịch sử người dùng nói trước đó
                lottery_related = any(k in txt_lo for k in ["giải", "đặc biệt", "nhất", "nhì", "ba", "tư", "năm", "sáu", "bảy", "tám", "đb", "vé số", "kqxs"])
                if lottery_related and self.chat_history:
                    from lottery_handler import PROVINCE_ALIASES as _PROV_ALIASES
                    _lotto_kw = ["xổ số", "vé số", "kqxs", "kết quả"]
                    prev_user_msgs = [m['content'] for m in self.chat_history if m['role'] == 'Người dùng']
                    context_msg = None
                    for msg in reversed(prev_user_msgs):
                        if any(p in msg.lower() for p in _PROV_ALIASES) or any(k in msg.lower() for k in _lotto_kw):
                            context_msg = msg
                            break
                    if context_msg:
                        clean_q = f"{context_msg} {clean_q}"
                
                print(f"  🛡️ [Safety] Ollama trả chat cho câu hỏi thực tế → override web_search: '{clean_q}'")
                commands = [{"action": "web_search", "query": clean_q, "search_type": "news"} ]

        # ── 🛡️ SAFETY NET 2: Tránh Ollama nhận diện nhầm câu hỏi thực tế thành play_music ──
        has_music_cmd = any(c.get("action") == "play_music" for c in commands)
        if has_music_cmd:
            txt_lo = text.lower()
            non_music_indicators = [
                "xổ số", "xo so", "kqxs", "vé số", "giải đặc biệt", "giải nhất",
                "giải nhì", "giải ba", "giải tư", "giải năm", "giải sáu",
                "giải bảy", "giải tám", "giá xăng", "giá vàng", "tỷ giá",
                "thời tiết", "nhiệt độ", "thủ tướng", "tổng bí thư", "chủ tịch nước",
                "coi giải", "xem giải"
            ]
            if any(k in txt_lo for k in non_music_indicators):
                print(f"  🛡️ [Safety] Phát hiện play_music bị hallucinate trên từ khóa phi âm nhạc → chuyển thành web_search")
                combined_query = txt_lo
                # Ghép lịch sử nếu có để có đầy đủ tỉnh/thành (tìm câu có tỉnh, không lấy câu "có"/"không")
                if self.chat_history:
                    from lottery_handler import PROVINCE_ALIASES as _PROV_ALIASES2
                    _lotto_kw2 = ["xổ số", "vé số", "kqxs", "kết quả"]
                    prev_user_msgs = [m['content'] for m in self.chat_history if m['role'] == 'Người dùng']
                    ctx_msg = None
                    for msg in reversed(prev_user_msgs):
                        if any(p in msg.lower() for p in _PROV_ALIASES2) or any(k in msg.lower() for k in _lotto_kw2):
                            ctx_msg = msg
                            break
                    if ctx_msg:
                        combined_query = f"{ctx_msg} {txt_lo}"
                
                # Làm sạch query
                import re as _re
                combined_query = combined_query.replace("bông ơi", "").replace("cho anh coi", "").replace("cho anh xem", "").strip()
                combined_query = _re.sub(r'\b(là anh|là gì|là ai|đang là)\b.*$', '', combined_query).strip()
                
                search_type = "news"
                if any(k in txt_lo for k in ["thời tiết", "nhiệt độ"]):
                    search_type = "general"
                commands = [{"action": "web_search", "query": combined_query, "search_type": search_type}]
        # ─────────────────────────────────────────────────────────────────────────

        # ── 🛡️ SAFETY NET TV: Sửa lỗi Ollama nhầm "mở tivi/tắt tivi" thành play_music/stop_music/change_channel ──
        txt_lo_tv = text.lower()
        _turn_off_tv_kws = ["tắt tivi", "tắt ti vi", "tắt tv", "tắt oled", "tắt màn hình"]
        _turn_on_tv_kws  = ["mở tivi", "bật tivi", "mở ti vi", "bật ti vi", "mở tv", "bật tv", "mở oled", "bật oled"]
        _channel_kws     = ["chuyển kênh", "đổi kênh", "kênh khác"]
        user_wants_tv_off     = any(kw in txt_lo_tv for kw in _turn_off_tv_kws)
        user_wants_tv_on      = any(kw in txt_lo_tv for kw in _turn_on_tv_kws)
        user_wants_tv_channel = any(kw in txt_lo_tv for kw in _channel_kws)

        for cmd in commands:
            action = cmd.get("action")
            device = cmd.get("device", "")

            # Trường hợp 1: play_music / stop_music liên quan đến tivi
            if action in ("play_music", "stop_music"):
                song_name = cmd.get("song", "").lower()
                if any(kw in song_name or kw in txt_lo_tv for kw in ["tivi", "ti vi", "tv", "oled", "màn hình"]):
                    if user_wants_tv_off or action == "stop_music":
                        cmd["action"] = "turn_off"; cmd["device"] = "oled"; cmd.pop("song", None)
                        print(f"  🔧 [TV Fix] play_music/stop_music → turn_off oled (user nói tắt tivi)")
                    elif user_wants_tv_channel:
                        cmd["action"] = "change_channel"; cmd["device"] = "oled"; cmd.pop("song", None)
                        print(f"  🔧 [TV Fix] play_music → change_channel oled")
                    else:
                        cmd["action"] = "turn_on"; cmd["device"] = "oled"; cmd.pop("song", None)
                        print(f"  🔧 [TV Fix] play_music → turn_on oled")

            # Trường hợp 2: change_channel oled nhưng user thực ra nói "tắt tivi"
            elif action == "change_channel" and device == "oled" and user_wants_tv_off:
                cmd["action"] = "turn_off"
                print(f"  🔧 [TV Fix] change_channel oled → turn_off oled (user nói tắt tivi)")

            # Trường hợp 3: turn_on oled nhưng user thực ra nói "tắt tivi"
            elif action == "turn_on" and device == "oled" and user_wants_tv_off:
                cmd["action"] = "turn_off"
                print(f"  🔧 [TV Fix] turn_on oled → turn_off oled (user nói tắt tivi)")

        # ── 🛡️ SAFETY NET GHOST: Xóa lệnh thiết bị bịa đặt (user không đề cập) ──
        # Ollama hay thêm turn_off light / turn_off oled khi user không nói đến thiết bị đó
        from config import DEVICES as _DEVICES_CFG
        _txt_lo_ghost = text.lower()
        # Tạo map: device_id → danh sách alias tên
        _dev_aliases = {
            dev_id: dev_info.get("names", []) + [dev_id]
            for dev_id, dev_info in _DEVICES_CFG.items()
        }
        # Đếm số lệnh thiết bị thực sự (turn_on/turn_off/blink/toggle/change_channel/status)
        _hw_actions = {"turn_on", "turn_off", "blink", "toggle", "status", "change_channel"}
        _filtered_cmds = []
        for cmd in commands:
            action = cmd.get("action", "")
            device = cmd.get("device", "")
            if action in _hw_actions:
                # Kiểm tra user có đề cập device này trong câu nói không
                aliases = _dev_aliases.get(device, [device])
                user_mentioned = any(alias in _txt_lo_ghost for alias in aliases)
                if not user_mentioned:
                    print(f"  👻 [Ghost Filter] Xóa lệnh bịa: {action} → {device} (user không đề cập)")
                    continue  # Bỏ lệnh ghost này
            _filtered_cmds.append(cmd)
        commands = _filtered_cmds

        
        # ── 🛡️ SAFETY NET ACTION: Chuẩn hóa action sai từ Ollama thành action hợp lệ ──
        # Ollama hay bịa ra: open_door, close_door, open_window, lock, unlock, etc.
        _VALID_ACTIONS = {"turn_on", "turn_off", "toggle", "blink", "status", "change_channel",
                          "chat", "web_search", "play_music", "stop_music", "remember", "forget"}
        _ACTION_REMAP = {
            # Cửa / Servo
            "open_door":   ("turn_on",  "servo"),
            "close_door":  ("turn_off", "servo"),
            "open":        ("turn_on",  None),    # Giữ device gốc
            "close":       ("turn_off", None),
            # Cửa sổ
            "open_window": ("turn_on",  "servo"),
            "close_window":("turn_off", "servo"),
            # Khóa
            "lock":        ("turn_off", "servo"),
            "unlock":      ("turn_on",  "servo"),
            # Đèn
            "light_on":    ("turn_on",  "light"),
            "light_off":   ("turn_off", "light"),
            "switch_on":   ("turn_on",  None),
            "switch_off":  ("turn_off", None),
            # Nhấp nháy
            "flash":       ("blink",    None),
            "flicker":     ("blink",    None),
        }
        for cmd in commands:
            raw_action = cmd.get("action", "")
            if raw_action not in _VALID_ACTIONS and raw_action in _ACTION_REMAP:
                new_action, new_device = _ACTION_REMAP[raw_action]
                old_device = cmd.get("device", "unknown")
                cmd["action"] = new_action
                if new_device:
                    cmd["device"] = new_device
                print(f"  🔧 [Action Normalize] '{raw_action}' → '{new_action}' (device: {cmd.get('device', old_device)})")

        # Consolidate multiple fuel-related web_search commands
        fuel_indices = []
        for i, cmd in enumerate(commands):
            if cmd.get("action") == "web_search":
                q = cmd.get("query", "").lower()
                if any(k in q for k in ["giá xăng", "giá dầu", "xăng dầu", "ron 95", "ron 92", "e5 ron", "dầu diesel", "e10"]):
                    fuel_indices.append(i)
        
        if len(fuel_indices) > 1:
            # Chỉ consolidate bằng 'text' nếu 'text' thực sự chứa từ khóa liên quan đến xăng dầu
            fuel_keywords = ["giá xăng", "giá dầu", "xăng dầu", "ron 95", "ron 92", "e5 ron", "dầu diesel", "e10", "xăng", "dầu"]
            if any(k in text.lower() for k in fuel_keywords):
                first_idx = fuel_indices[0]
                commands[first_idx]["query"] = text
                for idx in sorted(fuel_indices[1:], reverse=True):
                    commands.pop(idx)


        feedbacks = []
        chat_responses = []
        
        # ── Bước 2 & 3 & 4: Duyệt xử lý từng lệnh con ──
        already_clarified = False  # Cờ: đã hỏi lại thiết bị mơ hồ → bỏ chat thừa
        has_music_command = any(c.get("action") in ("play_music", "stop_music") for c in commands)
        has_web_search = any(c.get("action") == "web_search" for c in commands)
        for idx, cmd in enumerate(commands):
            action = cmd.get("action", "chat")
            
            if action == "chat":
                resp = cmd.get("response", "")
                # Bỏ qua nếu có tìm kiếm web (vì tìm kiếm web sẽ tự sinh câu trả lời thực tế từ nguồn tin cậy)
                if has_web_search:
                    continue
                # Bỏ qua nếu play_music đã thêm response rồi (tránh đọc 2 lần)
                already_music = any(
                    "bật bài" in r or "đang phát" in r or "tìm thấy bài" in r
                    for r in chat_responses
                )
                # Bỏ qua nếu đã hỏi lại thiết bị mơ hồ hoặc có lệnh âm nhạc chuyên biệt (tránh nối câu thừa/mâu thuẫn)
                if resp and not already_music and not already_clarified and not has_music_command:
                    chat_responses.append(resp)
                continue
            
            if action == "remember":
                fact = cmd.get("fact", "")
                if fact:
                    print(f"🧠 [Memory] Ghi nhớ từ Ollama: '{fact}'")
                    reply = self.memory.remember_fact(fact)
                    chat_responses.append(reply)
                else:
                    chat_responses.append("Dạ em chưa nghe rõ thông tin anh cần em ghi nhớ ạ.")
                continue

            if action == "forget":
                fact = cmd.get("fact", "")
                if fact:
                    print(f"🧠 [Memory] Xóa ghi nhớ từ Ollama: '{fact}'")
                    count, removed = self.memory.forget_fact(fact)
                    if count > 0:
                        chat_responses.append(f"Dạ em đã xóa thông tin liên quan đến '{fact}' rồi ạ.")
                    else:
                        chat_responses.append(f"Dạ em không tìm thấy thông tin nào liên quan đến '{fact}' để xóa ạ.")
                else:
                    chat_responses.append("Dạ anh muốn em xóa ghi nhớ về điều gì ạ?")
                continue
            
            # ── 🆕 Web Search ──
            if action == "web_search":
                query = cmd.get("query", "")
                if not query:
                    chat_responses.append("Dạ anh muốn em tìm gì ạ?")
                    continue
                
                print(f"🔍 Lệnh con [{idx+1}]: web_search → \"{query}\"")
                
                # ─ Tự động thêm "mới nhất" cho câu hỏi hành chính (lên thành phố, sáp nhập) ─
                _admin_keywords = ["thành phố", "tỉnh", "sáp nhập", "lên quận", "huyện", "đổi tên"]
                if any(k in text.lower() for k in _admin_keywords):
                    if "mới nhất" not in query.lower():
                        query = f"{query} mới nhất"
                        cmd["query"] = query
                    print(f"  📝 [Auto-Enhance] Cập nhật query hành chính: '{query}'")
                
                # ─ Phát hiện câu hỏi Thời Tiết → dùng Open-Meteo API (chính xác 100%) ─
                weather_keywords = [
                    "nhiệt độ", "thời tiết", "mưa không", "mấy độ",
                    "bao nhiêu độ", "dự báo thời tiết", "nóng không", "lạnh không"
                ]
                # Kiểm tra cả query Ollama LẪN câu nói gốc (phòng Ollama bóp méo từ khóa)
                weather_hit = (
                    any(k in query.lower() for k in weather_keywords)
                    or any(k in text.lower() for k in weather_keywords)
                )
                if weather_hit:
                    print(f"  ☁️ Phát hiện câu hỏi thời tiết → Open-Meteo API")
                    # Dùng câu gốc nếu query Ollama bị lỗi từ khóa
                    weather_q = query if any(k in query.lower() for k in ["độ", "tiết", "mưa"]) else text
                    weather_result = get_weather(weather_q)
                    chat_responses.append(weather_result)
                    continue

                # ─ Giá vàng: cào thẳng từ BTMC API (không bị JS render) ─
                if is_gold_query(query):
                    print(f"  🪩 Phát hiện câu hỏi giá vàng → BTMC API")
                    gold_result = get_gold_price(query)
                    if gold_result:
                        chat_responses.append(gold_result)
                        continue
                    # Fallback về web search nếu BTMC lỗi
                    print(f"  ⚠️ BTMC API lỗi, fallback về Google News RSS")
                    web_result = self._handle_web_search(text, query + " SJC", is_hot_news=True)
                    chat_responses.append(web_result)
                    continue
                
                # ─ Xổ số: 3 bước: tỉnh → giải → fetch ─
                lottery_keywords = [
                    "xổ số", "xo so", "kqxs", "số đặc biệt", "kết quả xổ", "vé số",
                    "giải đặc biệt", "giải nhất", "giải nhì", "giải ba", "giải tư",
                    "giải năm", "giải sáu", "giải bảy", "giải tám", "giải đb", "giải ĐB"
                ]
                if any(k in query.lower() for k in lottery_keywords):
                    from lottery_handler import PROVINCE_ALIASES as LOTTERY_PROVINCES
                    q_lower = query.lower()
                    t_lower = text.lower()

                    # Bước 1: Kiểm tra tỉnh trong query Ollama + câu gốc
                    has_province = any(k in q_lower or k in t_lower for k in LOTTERY_PROVINCES)
                    has_region   = any(k in q_lower or k in t_lower
                                       for k in ["miền nam", "miền bắc", "miền trung"])

                    if not has_province and not has_region:
                        print(f"  🎰 Xổ số chưa rõ tỉnh → hỏi tỉnh")
                        chat_responses.append(
                            "Dạ anh muốn xem xổ số tỉnh nào ạ? "
                            "Ví dụ: TP.HCM, Hà Nội, Đà Nẵng, Tiền Giang..."
                        )
                        continue

                    # Bước 2: Có tỉnh, kiểm tra giải
                    prize_keywords = ["đặc biệt", "nhất", "nhì", "ba", "tư", "năm",
                                      "sáu", "bảy", "tám", "tất cả", "hết", "toàn bộ",
                                      "giải 1", "giải 2"]
                    has_prize = any(p in q_lower or p in t_lower for p in prize_keywords)

                    if not has_prize:
                        print(f"  🎰 Xổ số có tỉnh, chưa rõ giải → hỏi giải")
                        chat_responses.append(
                            "Dạ anh muốn xem giải nào ạ? "
                            "Giải đặc biệt, giải nhất, hay tất cả các giải?"
                        )
                        continue

                    # Bước 3: Có đủ tỉnh + giải → fetch thẳng
                    print(f"  🎰 Xổ số đủ thông tin → minhngoc.net.vn")
                    lottery_result = get_lottery(query)
                    chat_responses.append(lottery_result)
                    continue


                # ─ Giá xăng / dầu: cào thẳng từ giaxanghomnay.com ─
                fuel_keywords = ["giá xăng", "giá dầu", "xăng dầu", "ron 95", "ron 92", "e5 ron", "dầu diesel", "e10"]
                if any(k in query.lower() for k in fuel_keywords) or any(k in text.lower() for k in fuel_keywords):
                    print(f"  ⛽ Phát hiện câu hỏi giá xăng → giaxanghomnay.com")
                    
                    def _has_specific_fuel(q_str: str) -> bool:
                        q_lo = q_str.lower()
                        keywords = ["ron 95", "xăng 95", "e5", "ron 92", "xăng 92", "e10", "diesel", "dầu diesel", "dầu hỏa", "dầu"]
                        for kw in keywords:
                            if kw in q_lo:
                                if kw == "dầu" and any(x in q_lo for x in ["xăng dầu", "dầu hỏa"]):
                                    continue
                                return True
                        return False

                    # Ưu tiên query của Ollama nếu query đã có sẵn từ khóa xăng dầu cụ thể.
                    # Chỉ dùng text gốc làm fallback nếu query chung chung mà text gốc có từ khóa cụ thể.
                    if _has_specific_fuel(query):
                        use_q = query
                    elif _has_specific_fuel(text):
                        use_q = text
                    else:
                        use_q = query
                        
                    fuel_result = get_fuel_price(use_q)
                    chat_responses.append(fuel_result)
                    continue

                # ─ Tỷ giá ngoại tệ: cào thẳng từ Vietcombank XML API ─
                if is_exchange_query(query):
                    print(f"  💱 Phát hiện câu hỏi tỷ giá → Vietcombank API")
                    ex_result = get_exchange_rate(query)
                    if ex_result:
                        chat_responses.append(ex_result)
                        continue
                    # Fallback về web search nếu VCB lỗi
                    print(f"  ⚠️ VCB API lỗi, fallback về Google News RSS")
                    web_result = self._handle_web_search(text, query, is_hot_news=True)
                    chat_responses.append(web_result)
                    continue

                # ─ Lãnh đạo chính trị: dùng Google News RSS để có thông tin mới nhất ─
                leader_keywords = ["chủ tịch nước", "thủ tướng", "tổng bí thư", "bộ trưởng", "lãnh đạo",
                                    "quốc hội", "chính phủ", "người đứng đầu", "president", "prime minister",
                                    "bí thư", "chủ tịch quốc hội", "giám đốc", "sự kiện chính trị"]

                # Kiểm tra cả query và text gốc để tránh Ollama nhận diện sai loại lãnh đạo
                is_leader_query = any(k in query.lower() for k in leader_keywords) or any(k in text.lower() for k in leader_keywords)
                
                if is_leader_query:
                    year = datetime.now().year
                    txt_lo = text.lower()
                    q_lo = query.lower()
                    
                    # Ưu tiên từ khóa cụ thể trong câu phát thoại gốc (ground truth)
                    if "chủ tịch quốc hội" in txt_lo or "chủ tịch quốc hội" in q_lo:
                        fetch_q = "chủ tịch quốc hội"
                    elif "thủ tướng" in txt_lo or "thủ tướng" in q_lo:
                        if any(c in txt_lo or c in q_lo for c in ["anh", "pháp", "đức", "nhật", "hàn", "mỹ", "singapore", "thái lan", "anh quốc"]):
                            fetch_q = query
                        else:
                            fetch_q = "thủ tướng chính phủ"
                    elif "chủ tịch nước" in txt_lo or "chủ tịch nước" in q_lo:
                        fetch_q = "chủ tịch nước"
                    elif "tổng bí thư" in txt_lo or "tổng bí thư" in q_lo:
                        fetch_q = "tổng bí thư"
                    else:
                        fetch_q = query
                        
                    print(f"  🏦 Phát hiện câu hỏi lãnh đạo → Tìm kiếm tổng hợp (DDG/Bing): '{fetch_q}'")
                    web_result = self._handle_web_search(text, fetch_q, is_hot_news=False)
                    chat_responses.append(web_result)
                    continue


                search_type = cmd.get("search_type", "general")
                is_hot_news = (search_type == "news")

                if is_hot_news:
                    print(f"  📌 Phân loại AI: [Breaking News]")
                else:
                    print(f"  📌 Phân loại AI: [Thông tin chung]")

                web_result = self._handle_web_search(text, query, is_hot_news)
                chat_responses.append(web_result)
                continue

            if action == "play_music":
                song = cmd.get("song", "")
                if not song:
                    chat_responses.append("Dạ anh muốn nghe bài gì ạ?")
                    continue

                print(f"🎵 Lệnh con [{idx+1}]: play_music → \"{song}\"")

                # Guard: Từ chối play_music khi câu nói gốc quá ngắn / không rõ ý định nhạc
                # Tránh Ollama tự tiện bật nhạc từ câu như "mệt quá", "chán", "buồn"...
                _music_intent_kw = [
                    "bài", "nhạc", "hát", "bật", "mở", "play", "song", "muốn nghe",
                    "cho nghe", "lo fi", "lofi", "chụp", "phát",
                ]
                original_words = text.lower().split()
                has_music_intent = (
                    len(original_words) >= 3
                    or any(k in text.lower() for k in _music_intent_kw)
                )
                if not has_music_intent:
                    msg = (
                        f"Dạ, anh muốn em bật bài '{song}' ạ? "
                        "Anh nói rõ hơn chút được không, ví dụ: 'bật bài {song}' nhé ạ."
                    )
                    print(f"  ⚠️ [Music Guard] Câu quá ngắn/mơ hồ \'{text}\' → hỏi xác nhận")
                    chat_responses.append(msg)
                    continue

                # Bước A: Search preview (không download)
                print(f"  🔍 [Music] Đang xác minh bài '{song}' trên YouTube...")
                preview = self.music_player.search_preview(song)

                if preview is None:
                    msg = f"Dạ em tìm không thấy bài '{song}' trên YouTube. Anh thử nói lại tên bài nhé ạ."
                    chat_responses.append(msg)
                    continue

                found_title, found_url = preview
                clean_title = self._clean_title(found_title)  # Title sạch cho TTS
                sim = self._song_similarity(song, found_title)
                print(f"  📊 Tương đồng: '{song}' ↔ '{clean_title}' = {sim:.0%}")

                # Bước B: Quyết định có cần xác nhận không
                CONFIRM_THRESHOLD = 0.40  # Dưới 40% -> hỏi lại
                music_handled = True  # Cờ báo đã xử lý - ngăn 'chat' action chạy không cần

                if sim >= CONFIRM_THRESHOLD:
                    print(f"  ✅ [Music] Khớp tốt, phát ngay: '{clean_title}'")
                    self.music_player.play(song)
                    chat_responses.append(f"Dạ em đang bật bài '{clean_title}' cho anh nghe ạ.")
                else:
                    confirm_q = f"Em tìm thấy bài '{clean_title}', đây có phải bài anh muốn nghe không ạ?"
                    print(f"  ❓ [Music] Xác nhận: {confirm_q}")
                    self.tts.speak(confirm_q)

                    answer = self.listen_yesno()

                    if answer is True:
                        self.music_player.play(found_url or song)
                        reply = f"Dạ, đang bật bài '{clean_title}' cho anh ạ."
                    elif answer is False:
                        reply = "Dạ, anh nói lại tên bài muốn nghe nhé, em chưa tìm đúng ạ."
                        music_handled = False
                    else:
                        reply = "Dạ em chưa nghe rõ, anh thử nói lại tên bài nhé ạ."
                        music_handled = False

                    chat_responses.append(reply)
                continue

                
            # ── 🆕 Stop Music ──
            if action == "stop_music":
                print(f"🛑 Lệnh con [{idx+1}]: stop_music")
                self.music_player.stop()
                chat_responses.append("Dạ em đã tắt nhạc rồi ạ.")
                continue
                
            if action in ("turn_on", "turn_off", "status", "blink", "change_channel"):
                device = cmd.get("device", "unknown")

                # ── Kiểm tra mơ hồ: câu nói có nhắc tên thiết bị nào không? ──
                from config import DEVICES
                text_lo = text.lower()
                device_mentioned = any(
                    alias in text_lo
                    for dev_id, dev_info in DEVICES.items()
                    for alias in dev_info.get("names", []) + [dev_id]
                )
                if not device_mentioned:
                    # Không rõ thiết bị → hỏi lại thay vì đoán bừa
                    descriptions = [info['description'] for info in DEVICES.values()]
                    if len(descriptions) > 1:
                        device_list_str = ", ".join(descriptions[:-1]) + f", hoặc {descriptions[-1]}"
                    else:
                        device_list_str = descriptions[0]
                    clarify_msg = f"Dạ anh muốn {action.replace('turn_on','bật/mở').replace('turn_off','tắt/đóng').replace('blink','cho nháy').replace('status','kiểm tra').replace('change_channel','chuyển kênh')} thiết bị nào ạ? Em có {device_list_str}."
                    chat_responses.append(clarify_msg)
                    already_clarified = True  # Ngăn chat thừa của Ollama nối vào sau
                    print(f"  ❓ [Mơ hồ thiết bị] Hỏi lại: {clarify_msg}")
                    continue

                # Tránh gửi lệnh MQTT thừa nếu thiết bị đã ở trạng thái yêu cầu rồi
                if action in ("turn_on", "turn_off"):
                    current_state = self.mqtt.get_device_states().get(device)
                    if action == "turn_on" and current_state == "on":
                        print(f"   [Skip] Thiết bị {device} đã BẬT từ trước, bỏ qua gửi MQTT.")
                        feedbacks.append({"status": "OK", "device": device, "state": "on"})
                        continue
                    if action == "turn_off" and current_state == "off":
                        print(f"   [Skip] Thiết bị {device} đã TẮT từ trước, bỏ qua gửi MQTT.")
                        feedbacks.append({"status": "OK", "device": device, "state": "off"})
                        continue

                print(f"🚀 Lệnh con [{idx+1}]: {action} → {device}")
                if self.mock_esp:
                    print(f"   [Giả lập] Đã gửi lệnh, chờ xíu...")
                    time.sleep(0.3) # Giả lập độ trễ ngắn cho mượt
                    sent = True
                else:
                    sent = self.mqtt.send_command(cmd)
                
                if not sent:
                    feedbacks.append({"status": "ERROR", "device": device, "error": "Gửi MQTT thất bại"})
                    continue
                
                if self.mock_esp:
                    if action == "change_channel":
                        fb = {"status": "OK", "device": device, "state": "on", "channel": "Messi"}
                    else:
                        fb = {"status": "OK", "device": device, "state": "on" if action in ("turn_on", "blink") else "off"}
                    print(f"   [Giả lập] Nhận phản hồi OK từ {device}")
                else:
                    fb = self.mqtt.wait_for_feedback(timeout=FEEDBACK_TIMEOUT)
                
                if fb:
                    feedbacks.append(fb)
                else:
                    feedbacks.append({"status": "TIMEOUT", "device": device})
        
        # ── Bước 5: Sinh câu thông báo duyên dáng ──
        if feedbacks:
            # Ưu tiên sinh câu trả lời offline nhanh (0.0s) cho lệnh thiết bị thành công
            offline_resp = generate_offline_response(text, feedbacks)
            if offline_resp:
                final_tts = offline_resp
                print(f"⚡ [Fast-Path] Sinh phản hồi phần cứng offline: '{final_tts}'")
            else:
                print("💅 Đang nhờ Bông chải chuốt câu trả lời cuối cùng dựa trên phản hồi thực tế...")
                final_tts = generate_response(text, feedbacks)
        else:
            final_tts = " ".join(chat_responses)
        
        final_tts = final_tts.strip()
        if not final_tts:
            final_tts = "Dạ, hệ thống không nhận dạng được thao tác nào ạ."

        print(f"💬 Trả lời: {final_tts}")

        # Xác định có phải câu hỏi follow-up không (kết thúc bằng dấu ?)
        is_followup = final_tts.strip().endswith('?')
        if is_followup:
            self._pending_followup = final_tts
        else:
            self._pending_followup = ""

        # ── Ghi metrics tổng thể vào file cho monitor.py ──────────────────
        try:
            import json as _json_m, os as _os_m, datetime as _dt_m
            _metrics_path = '/tmp/bong_metrics.json'
            _resp_time = round(time.time() - _t0, 2)
            
            # Đọc RAM từ /proc/meminfo
            _ram_used_mb, _ram_total_mb = 0, 0
            try:
                with open('/proc/meminfo') as _mf:
                    _ml = _mf.readlines()
                _ram_total_mb = int(_ml[0].split()[1]) // 1024
                _ram_avail_mb = int(_ml[2].split()[1]) // 1024
                _ram_used_mb = _ram_total_mb - _ram_avail_mb
            except Exception:
                pass
            
            # Đọc metrics Ollama hiện tại (đã ghi bởi log_ollama_performance)
            existing = {}
            if _os_m.path.exists(_metrics_path):
                try:
                    with open(_metrics_path, encoding='utf-8') as _mf2:
                        existing = _json_m.load(_mf2)
                except Exception:
                    pass
            
            # Cập nhật history (giữ 10 lệnh gần nhất)
            _history = existing.get('history', [])
            _history.append({
                'command': text[:50],
                'response_time_s': _resp_time,
                'g_tps': existing.get('g_tps', 0),
                'ollama_total_s': existing.get('ollama_total_s', 0),
                'ram_used_mb': _ram_used_mb,
                'time': _dt_m.datetime.now().strftime('%H:%M:%S'),
            })
            if len(_history) > 10:
                _history = _history[-10:]
            
            existing.update({
                'last_command': text[:60],
                'response_time_s': _resp_time,
                'timestamp': _dt_m.datetime.now().strftime('%H:%M:%S'),
                'ram_used_mb': _ram_used_mb,
                'ram_total_mb': _ram_total_mb,
                'ram_pct': round(_ram_used_mb / _ram_total_mb * 100, 1) if _ram_total_mb else 0,
                'history': _history,
            })
            
            print(f"⏱️  [Monitor] Thời gian phản hồi: {_resp_time:.2f}s | RAM: {_ram_used_mb}/{_ram_total_mb} MB")
            
            with open(_metrics_path, 'w', encoding='utf-8') as _mf3:
                _json_m.dump(existing, _mf3, ensure_ascii=False)
        except Exception:
            pass

        # ── Bước 6: TTS phát loa ──
        self.tts.speak(final_tts)

        # ── Bước 7: Cập nhật bộ nhớ (Giới hạn 8 câu = 4 lượt) ──
        self.chat_history.append({"role": "Người dùng", "content": text})
        self.chat_history.append({"role": "Trợ lý", "content": final_tts})
        if len(self.chat_history) > 8:
            self.chat_history = self.chat_history[-8:]

        return is_followup
    
    def _handle_web_search(self, original_text: str, query: str, is_hot_news: bool = False) -> str:
        """
        Xử lý action web_search: tìm kiếm web → Ollama tóm tắt.
        
        Args:
            original_text: Câu nói gốc của người dùng
            query: Câu truy vấn tìm kiếm
            is_hot_news: Cờ ưu tiên tin tức mới nhất
        
        Returns:
            str: Câu trả lời tóm tắt từ kết quả web
        """
        results = search_web(query, is_hot_news=is_hot_news)
        
        if results is None:
            # Mất mạng
            return "Dạ hiện tại em không có kết nối mạng nên không tra cứu được, anh thông cảm nhé."
        
        if not results:
            # Không tìm thấy kết quả
            return "Dạ em tìm mãi mà không ra kết quả nào liên quan, anh thử hỏi lại cách khác nhé."
        
        # Format kết quả và nhờ Ollama tóm tắt
        results_text = format_results_for_llm(results)
        print(f"  📄 Đang nhờ Bông tóm tắt {len(results)} kết quả web...")
        
        answer = generate_web_answer(original_text, results_text)
        return answer
    
    def run(self):
        """Vòng lặp chính - nghe liên tục kèm hệ thống đánh thức."""
        self.running = True
        
        print("\n" + "=" * 58)
        print("  🏠  TRỢ LÝ ĐANG HOẠT ĐỘNG (CHẾ ĐỘ NGỦ)")
        print("  💡 Hãy gọi: 'Bông ơi', 'Này Bông' để đánh thức")
        print("  🛑 Đọc 'Tắt hệ thống' hoặc 'Bông ngủ đi' để dừng")
        print("=" * 58)
        
        # Từ khóa gọi và từ khóa tắt
        wake_words = ["bông ơi", "bống ơi", "này bông", "bông đâu rồi", "ê bông", "bông khởi động", "bông", "bống", "dậy đi", "dạy đi", "đâu rồi" ,"bồng ơi"]
        sleep_words = ["tắt hệ thống", "bông ngủ đi", "bông tắt đi", "tắt trợ lý"]
        
        is_awake = False
        
        # Lời chào ban đầu
        self.tts.speak("Bông đã sẵn sàng phục vụ. Bạn gọi tôi nhé!")
        
        while self.running:
            try:
                if not is_awake:
                    print("\n💤 (Đang ngủ ngoan) Đợi bạn gọi 'Bông'...")
                else:
                    print("\n👀 (Đang vểnh tai) Bạn nói lệnh đi...")
                    
                # Nghe giọng nói
                text = self.stt.listen()
                
                if not text:
                    continue
                    
                text_lower = text.lower()
                
                # Phá vòng lặp, tắt hoàn toàn phần mềm nếu nghe lệnh Tắt Hệ Thống
                if any(w in text_lower for w in sleep_words):
                    self.tts.speak("Bông đi ngủ đây. Tạm biệt bạn.")
                    self.running = False
                    break

                if not is_awake:
                    # ĐANG NGỦ: Lọc cẩn thận xem có tên mình (Wake Word) trong câu nói nhảm không
                    found_w = next((w for w in wake_words if w in text_lower), None)
                    if found_w:
                        print(f"✨ [WAKE WORD] Đã nhận diện tên gọi: '{found_w}'")
                        
                        # --- Tính năng Vượt Rào (One-Shot Command) ---
                        # Nếu bạn nói nhanh "Bông ơi bật đèn", tách chữ bật đèn ra làm luôn
                        command_part = text_lower.split(found_w, 1)[-1].strip()
                        clean_cmd = command_part.strip(" .,?!")
                        is_junk_filler = clean_cmd in ("à", "ừ", "ơ", "ơi", "nhé", "nha", "ạ", "hả", "đấy", "thế", "này", "với", "hử")
                        if len(clean_cmd) >= 2 and not is_junk_filler:
                            print(f"⏩ [ONE-SHOT] Lệnh dính liền: {command_part}")
                            is_followup = self.process_voice_command(command_part)
                            if is_followup:
                                # Bông hỏi lại → giữ tai nghe, không cần wake word
                                print("\n⏳ (Chế độ follow-up) Đang chờ câu trả lời...")
                                is_awake = True
                            # else: is_awake = False → ngủ bình thường
                        else:
                            # Chỉ gọi tên → bật dậy dạ 1 tiếng
                            is_awake = True
                            self.tts.speak("Dạ, Bông nghe đây")
                    else:
                        logger.debug(f"Trạng thái ngủ, bỏ qua câu: {text}")
                else:
                    # ĐANG THỨC: Người dùng ra lệnh
                    is_followup = self.process_voice_command(text)

                    if is_followup:
                        # Bông vừa hỏi lại → giữ active, không cần wake word
                        print("\n⏳ (Chế độ follow-up) Đang chờ câu trả lời...")
                        is_awake = True   # Tiếp tục lắng nghe
                    else:
                        # Hoàn thành xong lệnh thì gục xuống ngủ chờ lần gọi tiếp theo
                        is_awake = False
                    
            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"Lỗi trong vòng lặp chính: {e}")
                time.sleep(1)
        
        self.shutdown()
    
    def run_text_mode(self):
        """Chế độ text - nhập lệnh bằng bàn phím (để test)."""
        self.running = True
        
        print("\n" + "=" * 58)
        print("  🏠  CHẾ ĐỘ TEXT (để test)")
        print("  💡 Nhập lệnh (vd: 'bật đèn', 'tắt quạt')")
        if WEB_SEARCH_ENABLED:
            print("  🔍 Thử: 'thời tiết hôm nay', 'giá vàng'")
        print("  🛑 Nhập 'quit' để dừng")
        print("=" * 58)
        
        while self.running:
            try:
                text = input("\n🗣️  Nhập lệnh: ").strip()
                
                if not text:
                    continue
                if text.lower() in ('quit', 'exit', 'q'):
                    break
                
                self.process_voice_command(text)
                
            except (KeyboardInterrupt, EOFError):
                break
            except Exception as e:
                logger.error(f"Lỗi: {e}")
        
        self.shutdown()
    
    def shutdown(self):
        """Tắt hệ thống."""
        self.running = False
        print("\n\n👋 Đang tắt trợ lý...")
        self.music_player.stop()
        self.mqtt.disconnect()
        print("✅ Đã tắt. Tạm biệt!")


def main():
    """Entry point."""
    mock_esp = "--mock-esp" in sys.argv
    assistant = SmartHomeAssistant(mock_esp=mock_esp)
    
    if not assistant.initialize():
        print("\n❌ Không thể khởi động. Hãy khắc phục các lỗi trên.")
        sys.exit(1)
    
    # Chọn chế độ
    if "--text" in sys.argv:
        assistant.run_text_mode()
    else:
        assistant.run()


if __name__ == "__main__":
    main()
