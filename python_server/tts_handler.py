"""
Text-to-Speech Handler (Offline-only via Piper)
- Hỗ trợ duy nhất: Piper-TTS (offline, giọng AI Việt tự nhiên chạy 100% cục bộ)
- Phương pháp: tạo file audio tạm → phát bằng pygame/trình phát hệ thống (2 bước tách rời)
"""

import logging
import tempfile
import os
import sys
import asyncio
import threading
import re
import edge_tts
from config import TTS_LANG
from web_search import check_internet

logger = logging.getLogger(__name__)

VIETNAMESE_ACCENTS = set(
    "àáâãèéêìíòóôõùúýăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ"
    "ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝĂĐƠƯẠẢẤẦẨẪẬẮẰẲẴẶẸẺẼẾỀỂỄỆỈỊỌỎỐỒỔỖỘỚỜỞỠỢỤỦỨỪỬỮỰỲỴỶỸ"
)


class TTSHandler:
    """Quản lý Text-to-Speech offline sử dụng Piper-TTS."""
    
    def __init__(self, engine: str = None):
        self._pygame_initialized = False
        self._piper_ready = False
    
    def _contains_foreign_words(self, text: str) -> bool:
        """Kiểm tra xem câu có chứa từ ngữ nước ngoài/tiếng Anh hay không."""
        text_lower = text.lower()
        has_vi_accents = any(c in VIETNAMESE_ACCENTS for c in text)
        
        # 1. Kiểm tra các ký tự f, j, w, z (không có trong bảng chữ cái tiếng Việt)
        if any(c in text_lower for c in ['f', 'j', 'w', 'z']):
            return True
            
        # 2. Kiểm tra các phụ âm kép đặc trưng của tiếng Anh
        # Tiếng Việt không có phụ âm kép ở giữa hay cuối từ như ll, ss, pp, tt, rr, cc, ff, gg, bb, mm, nn
        if re.search(r'([b-df-hj-np-tv-z])\1', text_lower):
            return True
            
        # 3. Kiểm tra các nguyên âm kép không có trong tiếng Việt: ee, aa, uu, ii, yy
        if re.search(r'(ee|aa|uu|ii|yy)', text_lower):
            return True
            
        # 4. Kiểm tra các từ kết thúc bằng phụ âm không hợp lệ trong tiếng Việt
        # Tiếng Việt chỉ có các phụ âm kết thúc: c, ch, m, n, ng, nh, p, t
        # Các phụ âm kết thúc khác như b, d, k, l, r, s, v, x là tiếng nước ngoài
        words = re.findall(r'\b[a-zA-Z]+\b', text_lower)
        for w in words:
            if not w:
                continue
            last_char = w[-1]
            if last_char in ['b', 'd', 'k', 'l', 'r', 's', 'v', 'x']:
                return True
            if last_char == 'g' and not w.endswith('ng'):
                return True
            if last_char == 'h' and not (w.endswith('ch') or w.endswith('nh')):
                return True
                
        # 5. Danh sách các từ tiếng Anh / từ nước ngoài / tên riêng phổ biến khác
        foreign_set = {
            "i", "you", "he", "she", "it", "we", "they", "me", "him", "her", "us", "them", 
            "my", "your", "his", "its", "our", "their", "mine", "yours", "ours", "theirs",
            "am", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had", 
            "do", "does", "did", "can", "could", "will", "would", "should", "shall", "may", 
            "might", "must", "a", "an", "the", "and", "or", "but", "if", "so", "because", 
            "as", "until", "while", "of", "at", "by", "for", "with", "about", "into", "through", 
            "during", "before", "after", "above", "below", "to", "from", "up", "down", "in", 
            "out", "on", "off", "over", "under", "again", "then", "once", "here", "there", 
            "when", "where", "why", "how", "all", "any", "both", "each", "few", "more", "most", 
            "other", "some", "such", "no", "nor", "not", "only", "own", "same", "than", "too", 
            "very", "just", "now", "get", "go", "make", "take", "see", "come", "think", "look",
            "hello", "hi", "bonjour", "ciao", "salut", "merci", "hola", "thanks", "thank",
            "yes", "no", "ok", "okay", "please", "sorry",
            "messi", "ronaldo", "goat", "siuuu", "siuuuu",
            "cat", "dog", "map", "cap", "hat", "pen", "pencil", "book", "bag", "car", "bus",
            "hot", "cold", "rain", "sun", "wind", "cloud", "sky", "day", "night", "time",
            "light", "led", "tv", "fan", "door", "gate", "servo", "oled", "device", "smart",
            "home", "voice", "assistant", "server", "app", "test", "debug", "run", "status"
        }
        
        # Nếu có dấu tiếng Việt, loại bỏ các từ tiếng Anh ngắn/trùng lặp có thể là tiếng Việt không dấu/có dấu phổ biến
        if has_vi_accents:
            ambiguous_words = {
                "i", "me", "he", "we", "us", "am", "be", "do", "can", "may", "a", "an",
                "so", "to", "in", "on", "then", "no", "than", "hi", "cat", "map", "cap",
                "hat", "hot", "sun", "day", "fan", "gate", "home", "run"
            }
            words_to_check = [w for w in words if w not in ambiguous_words]
        else:
            words_to_check = words

        for w in words_to_check:
            if w in foreign_set:
                return True
        
        # 6. Kiểm tra ký tự CJK (Trung/Nhật/Hàn) — kết quả dịch thuật
        if re.search('[\u3040-\u9fff\uac00-\ud7af]', text):
            return True
                
        return False

    def _detect_language(self, text: str) -> str:
        """
        Nhận dạng ngôn ngữ:
        - "en": Tiếng Anh (không có dấu tiếng Việt, chứa ký tự chữ)
        - "mixed": Tiếng Việt hỗn hợp tiếng Anh/Pháp (có dấu tiếng Việt nhưng chứa từ ngoại lai)
        - "vi": Thuần tiếng Việt
        """
        has_vi_accents = any(c in VIETNAMESE_ACCENTS for c in text)
        
        if not has_vi_accents:
            if re.search(r'[a-zA-Z]', text):
                # Check if it contains unaccented Vietnamese words
                vi_unaccented_keywords = {
                    "trong", "tieng", "co", "nghia", "la", "xin", "chao", "viet", "nam", "va", "mot", "ngay",
                    "cua", "nguoi", "anh", "em", "bat", "den", "len", "tat", "di", "cho", "con", "toi", "nha"
                }
                words = re.findall(r'\b[a-zA-Z]+\b', text.lower())
                has_vi_words = any(w in vi_unaccented_keywords for w in words)
                if has_vi_words and self._contains_foreign_words(text):
                    return "mixed"
                return "en"
            return "vi"
        else:
            if self._contains_foreign_words(text):
                return "mixed"
            return "vi"

    def _run_async(self, coro):
        """Chạy coroutine bất đồng bộ từ luồng đồng bộ một cách an toàn."""
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
        if loop.is_running():
            result = []
            exception = []
            
            def run_in_thread():
                try:
                    new_loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(new_loop)
                    res = new_loop.run_until_complete(coro)
                    result.append(res)
                    new_loop.close()
                except Exception as e:
                    exception.append(e)
            
            t = threading.Thread(target=run_in_thread)
            t.start()
            t.join()
            
            if exception:
                raise exception[0]
            return result[0] if result else None
        else:
            return loop.run_until_complete(coro)

    def _speak_edge(self, text: str, voice: str) -> bool:
        """Đọc text bằng Edge-TTS lưu ra file rồi phát."""
        # ── Tiền xử lý: giọng vi-VN không đọc được ký tự CJK ──
        # Xoá ký tự Trung/Nhật/Hàn, giữ lại phiên âm La-tinh trong ngoặc
        if "vi-VN" in voice:
            text = re.sub('[\u3040-\u9fff\uac00-\ud7af]+', '', text)
            # Dọn dẹp dấu nháy rỗng còn sót lại sau khi xoá CJK: '' hay ""
            text = re.sub(r"''\s*", "", text)
            text = re.sub(r'"\s*"', "", text)
            text = re.sub(r'\s+', ' ', text).strip()
        
        temp_fd, temp_path = tempfile.mkstemp(suffix=".mp3")
        os.close(temp_fd)
        
        try:
            logger.info(f"[Edge-TTS] Đang gọi API với giọng {voice}...")
            communicate = edge_tts.Communicate(text, voice)
            
            self._run_async(communicate.save(temp_path))
            
            if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                print(f"  🤖 [Edge-TTS] Reading ({voice}): {text}")
                self._play_mp3_blocking(temp_path)
                return True
            else:
                logger.warning("[Edge-TTS] File âm thanh tạo ra bị rỗng hoặc lỗi.")
                return False
                
        except Exception as e:
            logger.error(f"[Edge-TTS] Lỗi phát giọng nói: {e}")
            return False
        finally:
            try:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
            except Exception:
                pass
    
    def initialize(self) -> bool:
        """Khởi tạo pygame mixer + Piper-TTS engine."""
        try:
            # ── Khởi tạo pygame mixer ──
            try:
                import pygame
                pygame.mixer.init(frequency=24000)
                self._pygame_initialized = True
                logger.info("[TTS] ✓ pygame mixer sẵn sàng!")
            except ImportError:
                logger.warning("[TTS] pygame chưa cài.")
            except Exception as e:
                logger.warning(f"[TTS] pygame init warning: {e}")
            
            # ── Khởi tạo Piper-TTS ──
            ok = self._init_piper()
            self._piper_ready = ok
            
            print(f"🔊 TTS mode: Piper (thuần offline)")
            return ok
            
        except Exception as e:
            logger.error(f"[TTS] Lỗi khởi tạo: {e}")
            return False
    
    def speak(self, text: str):
        """Phát giọng nói từ text.
        
        Mặc định: Piper-TTS (offline, tiếng Việt).
        Edge-TTS (giọng nữ): chỉ dùng khi phát hiện có tiếng Anh hoặc ngoại ngữ khác.
        """
        if not text:
            return
            
        logger.info(f"[TTS] Đang phát: '{text}'")
        print(f"🔊 TTS: \"{text}\"")
        
        # ── Kiểm tra ngoại ngữ: Edge-TTS chỉ dùng khi có tiếng Anh/ngoại ngữ ──
        if check_internet():
            try:
                lang = self._detect_language(text)
                if lang in ("en", "mixed"):
                    # Dùng giọng Hoài My (vi-VN) cho tất cả ngoại ngữ — giọng nữ tự nhiên
                    ok = self._speak_edge(text, voice="vi-VN-HoaiMyNeural")
                    if ok:
                        return
                    # Nếu Edge-TTS lỗi, tiếp tục xuống Piper
                    logger.warning("[TTS] Edge-TTS lỗi, dùng Piper thay thế.")
            except Exception as e:
                logger.error(f"[TTS] Lỗi Edge-TTS, chuyển sang Piper: {e}")
        
        # ── Mặc định: Piper-TTS (thuần Việt hoặc offline) ──
        if self._piper_ready:
            try:
                self._speak_piper(text)
            except Exception as e:
                logger.error(f"[TTS] Piper lỗi: {e}")
        else:
            print(f"💬 (TTS chưa sẵn sàng): {text}")

    # ========================================
    # Phát file audio bằng pygame (blocking)
    # ========================================
    
    def _play_mp3_blocking(self, filepath: str):
        """
        Phát file audio từ ổ cứng, blocking cho tới khi phát xong hoàn toàn.
        """
        if self._pygame_initialized:
            try:
                import pygame
                pygame.mixer.music.load(filepath)
                pygame.mixer.music.play()
                
                # Đợi phát xong
                while pygame.mixer.music.get_busy():
                    pygame.time.wait(50)
                
                # Đệm thêm cho soundcard flush buffer
                pygame.time.wait(300)
                pygame.mixer.music.stop()
                pygame.mixer.music.unload()
                return
            except Exception as e:
                logger.warning(f"[TTS] pygame lỗi: {e}")
        
        # Fallback khi pygame lỗi
        if os.name == 'nt':  # Windows
            import subprocess
            try:
                ps_script = (
                    f"Add-Type -AssemblyName presentationCore; "
                    f"$p = New-Object System.Windows.Media.MediaPlayer; "
                    f"$p.Open('{filepath}'); "
                    f"$p.Play(); "
                    f"Start-Sleep -Milliseconds 500; "
                    f"while ($p.NaturalDuration.HasTimeSpan -eq $false) {{ Start-Sleep -Milliseconds 100 }}; "
                    f"$dur = $p.NaturalDuration.TimeSpan.TotalMilliseconds; "
                    f"Start-Sleep -Milliseconds ($dur + 500); "
                    f"$p.Stop(); $p.Close()"
                )
                subprocess.run(
                    ["powershell", "-Command", ps_script],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    timeout=30
                )
            except Exception as e:
                logger.error(f"[TTS] PowerShell lỗi: {e}")
        else:  # Linux / Raspberry Pi
            import subprocess
            players = [
                ["mpv", "--no-video", "--really-quiet", filepath],
                ["vlc", "--intf", "dummy", "--play-and-exit", filepath],
                ["mpg123", "-q", filepath],
                ["aplay", filepath]  # nếu là file wav
            ]
            for player_cmd in players:
                try:
                    subprocess.run(player_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
                    return
                except FileNotFoundError:
                    continue
                except Exception as e:
                    logger.debug(f"[TTS] Thử {player_cmd[0]} thất bại: {e}")
            logger.error("[TTS] Không tìm thấy phần mềm phát audio fallback trên Linux (hãy cài mpv, vlc hoặc mpg123).")

    # ========================================
    # Piper-TTS (Offline Tiếng Việt mượt mà)
    # ========================================
    
    def _init_piper(self) -> bool:
        """Khởi tạo Piper-TTS."""
        try:
            import piper
            from piper.voice import PiperVoice
            
            # Tắt các cảnh báo "Missing phoneme" của espeak gây rác terminal
            logging.getLogger("piper.phoneme_ids").setLevel(logging.ERROR)
            
            import urllib.request
            import os
            from config import PIPER_MODEL_PATH, PIPER_CONFIG_PATH
            
            # Tự động tải model nếu chưa có (chỉ tải 1 lần)
            if not os.path.exists(PIPER_MODEL_PATH) or not os.path.exists(PIPER_CONFIG_PATH):
                print("⏳ [Piper] Đang tải Model Giọng Đọc Offline Tiếng Việt (~20MB)...")
                model_url = "https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx"
                config_url = "https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/vivos/x_low/vi_VN-vivos-x_low.onnx.json"
                try:
                    urllib.request.urlretrieve(model_url, PIPER_MODEL_PATH)
                    urllib.request.urlretrieve(config_url, PIPER_CONFIG_PATH)
                    print("✅ [Piper] Đã tải xong Model!")
                except Exception as e:
                    print(f"❌ [Piper] Lỗi tải File: {e}")
                    return False
                    
            self._piper_voice = PiperVoice.load(PIPER_MODEL_PATH, config_path=PIPER_CONFIG_PATH)
            
            self._piper_ready = True
            logger.info("[TTS] ✓ Piper-TTS sẵn sàng!")
            return True
        except Exception as e:
            logger.error(f"[TTS] Piper error: {e}")
            return False
    
    def _speak_piper(self, text: str):
        """Đọc bằng Piper-TTS."""
        import tempfile
        import os
        import wave
        import re
        
        # ── 1. Tinh chỉnh cấu hình cho giọng đọc bớt ngọng ──
        # length_scale > 1.0: Đọc chậm và tròn vành rõ chữ hơn (chống dính chữ)
        # noise_scale < 0.66: Giảm độ nhiễu biểu cảm (chống giọng vấp/đớt)
        # noise_w_scale < 0.8: Chuẩn hoá nhịp điệu (chống luyến láy quá đà)
        def _clean_for_piper(t: str) -> str:
            t = str(t).lower()
            
            # ĐẦU TIÊN: Thay thế viết tắt phổ biến TRƯỚC KHI đổi ký tự ngoại lai
            acronyms = {
                'sjc': 'ét gi xê', 'pnj': 'pê en gi', 'doji': 'đô gi',
                'vnd': 'vi en đê', 'vnđ': 'vi en đê', 'usd': 'u ét đê',
                'ron': 'rôn', 'opec': 'ô pếch', 'covid': 'cô vít',
                'who': 'đáp liu hát ô', 'un': 'u en', 'eu': 'ê u',
                'nato': 'na tô', 'asean': 'a xi an',
                'web': 'guép', 'website': 'guép xai',
                'google': 'gu gồ', 'youtube': 'du túp',
                'lofi': 'lo phi', 'siuuuu': 'siu',
                'g.o.a.t': 'gốt', 'goat': 'gốt',
                'bonjour': 'boong dua', 'hello': 'hê lô', 'ciao': 'chao',
            }
            for k, v in acronyms.items():
                t = re.sub(fr'\b{k}\b', v, t)
            
            # Thay thế độ C hoặc chữ C chỉ nhiệt độ
            t = t.replace('°c', ' độ cê ').replace('°', ' độ ')
            t = re.sub(r'\b(\d+)\s*(?:độ\s+)?c\b', r'\1 độ cê ', t)
            
            # SAU ĐÓ: Thay thế ký tự ngoại lai còn sót để tránh lỗi Missing phoneme
            t = t.replace("f", "ph").replace("j", "gi").replace("w", "v").replace("z", "d")
                
            # Xử lý ngày tháng năm
            t = re.sub(r'(?:ngày\s+)?\b(\d{1,2})/(\d{1,2})/(\d{4})\b', r'ngày \1 tháng \2 năm \3 ', t)
            t = re.sub(r'(?:ngày\s+)?\b(\d{1,2})/(\d{1,2})\b', r'ngày \1 tháng \2 ', t)
            
            # Ký tự đặc biệt
            t = t.replace('%', ' phần trăm ')
            t = t.replace('+', ' cộng ')
            t = re.sub(r'(?<=\w)/(?=\w)', ' trên ', t)

            # ── Normalize số định dạng Việt (. ngăn nghìn, , thập phân) ──────
            # "13.795,6"  → "13795.6"   (float)
            # "2.645.100" → "2645100"   (int)
            # Phải chạy TRƯỚC read_num để tránh đọc dấu "." thành khoảng nghỉ câu
            def _normalize_vi_number(m: re.Match) -> str:
                raw = m.group(0)
                # Có cả dấu . và , → định dạng Việt có thập phân (VD: 13.795,6)
                if ',' in raw:
                    int_part = raw.split(',')[0].replace('.', '')
                    dec_part = raw.split(',')[1]
                    return int_part + '.' + dec_part
                else:
                    # Chỉ có dấu . ngăn nghìn (VD: 2.645.100)
                    return raw.replace('.', '')

            # Match số có dấu . ngăn nghìn (ít nhất 1 nhóm 3 chữ số sau dấu .)
            t = re.sub(r'\d{1,3}(?:\.\d{3})+(?:,\d+)?', _normalize_vi_number, t)
            # Match số thập phân dạng Việt còn sót: "3,5" → "3.5"
            t = re.sub(r'\b(\d+),(\d+)\b', r'\1.\2', t)
            # ─────────────────────────────────────────────────────────────────

            # Hàm đọc số
            def read_num(n_str):
                n = int(n_str)
                if n == 0: return "không"
                units = ["", "nghìn", "triệu", "tỷ"]
                def d1(x): return ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"][x]
                def d2(x):
                    c, d = x // 10, x % 10
                    txt = (d1(c) + " mươi" if c > 1 else "mười")
                    if d == 1 and c > 1: txt += " mốt"
                    elif d == 4 and c > 1: txt += " tư"
                    elif d == 5: txt += " lăm"
                    elif d > 0: txt += " " + d1(d)
                    return txt
                def d3(x):
                    tr, d = x // 100, x % 100
                    txt = d1(tr) + " trăm"
                    if d == 0: return txt
                    if d < 10: return txt + " lẻ " + d1(d)
                    return txt + " " + d2(d)

                blocks = []
                while n > 0:
                    blocks.append(n % 1000)
                    n //= 1000
                    
                res = []
                for i, b in enumerate(blocks):
                    if b == 0 and i > 0: continue
                    if i < len(blocks) - 1 and b < 100:
                        b_txt = f"không trăm lẻ {d1(b)}" if b < 10 else f"không trăm {d2(b)}"
                    else:
                        if b < 10: b_txt = d1(b)
                        elif b < 100: b_txt = d2(b)
                        else: b_txt = d3(b)
                    res.append(b_txt + (" " + units[i] if units[i] else ""))
                return " ".join(reversed(res)).strip()

            # Replace tất cả số còn lại
            t = re.sub(r'\b\d+\b', lambda m: read_num(m.group(0)), t)
            
            # Xóa các ký tự đặc biệt gây lỗi thiếu phoneme (chỉ giữ chữ cái, dấu câu cơ bản)
            t = re.sub(r'[^\w\s.,?!]', ' ', t)
            # Chuẩn hoá khoảng trắng
            t = re.sub(r'\s+', ' ', t).strip()
            # Thêm dấu chấm câu ở cuối để AI có nhịp nghỉ chuẩn
            if not t.endswith(('.', '?', '!')):
                t += '.'
            return t
        
        clean_text = _clean_for_piper(text)
        print(f"  🤖 [Piper-TTS] Reading: {clean_text}")
        
        temp_fd, temp_path = tempfile.mkstemp(suffix=".wav")
        os.close(temp_fd)
        
        try:
            # Tuỳ chỉnh giọng (chậm lại 15%, giảm nhiễu)
            syn_config = None
            try:
                from piper.config import SynthesisConfig
                # Lấy sample rate từ config gốc
                sr = self._piper_voice.config.sample_rate
                syn_config = SynthesisConfig(
                    length_scale=1.25,  # Tăng lên 1.25 để đọc chậm rãi, rõ ràng hơn
                    noise_scale=0.333,
                    noise_w_scale=0.333,
                    sentence_silence=0.3, # Nghỉ giữa câu dài hơn xíu
                    # Phải chèn các thông số bắt buộc của class SynthesisConfig
                    speaker_id=None,
                    normalize_audio=True
                )
            except Exception:
                pass # Tương thích ngược nếu lỡ thư viện không hỗ trợ constructor này
                
            with wave.open(temp_path, 'wb') as wav_file:
                if syn_config:
                    self._piper_voice.synthesize_wav(clean_text, wav_file, syn_config=syn_config)
                else:
                    # Fallback sửa thẳng object config
                    self._piper_voice.config.length_scale = 1.15
                    self._piper_voice.config.noise_scale = 0.333
                    self._piper_voice.synthesize_wav(clean_text, wav_file)
            
            
            # Trình phát chung của pygame
            self._play_mp3_blocking(temp_path)
            
        except Exception as e:
            logger.error(f"[TTS] Piper lỗi: {e}")
        finally:
            try:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
            except:
                pass


# Test nhanh
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    tts = TTSHandler()
    if tts.initialize():
        print("\n--- Test: Câu tiếng Việt ---")
        tts.speak("Xin chào, tôi là trợ lý Bông! Hôm nay trời đẹp quá anh nhỉ.")
