"""
Speech-to-Text Handler (Semi-Local)
- Chế độ "auto": Ưu tiên Google STT (nhanh) → Fallback Faster-Whisper (offline)
- Ring Buffer VAD chống hụt chữ đầu/đuôi
- Hỗ trợ: Google Speech API (online) | Faster Whisper (local)
"""

import io
import re
import wave
import logging
import time
import socket
import collections
import numpy as np
import sounddevice as sd
import speech_recognition as sr

from config import (
    STT_ENGINE, STT_LANG, STT_TIMEOUT, STT_PHRASE_LIMIT,
    STT_WHISPER_MODEL, STT_WHISPER_DEVICE, STT_WHISPER_COMPUTE
)

# Thử import webrtcvad (webrtcvad-wheels cài xong sẽ có tên module là 'webrtcvad')
try:
    import webrtcvad
    HAS_WEBRTCVAD = True
except ImportError:
    HAS_WEBRTCVAD = False

# Thử import faster_whisper (Nếu có cài thì chạy local cực ngon)
try:
    from faster_whisper import WhisperModel
    HAS_FASTER_WHISPER = True
except ImportError:
    HAS_FASTER_WHISPER = False

logger = logging.getLogger(__name__)

# Cấu hình âm thanh chuẩn cho STT và VAD
SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "int16"

# Cấu hình VAD Ring Buffer
FRAME_DURATION_MS = 30  # Chuẩn VAD: 10, 20 hoặc 30ms
CHUNK_SAMPLES = int(SAMPLE_RATE * (FRAME_DURATION_MS / 1000.0))

# Pre-buffer: Giữ lại 600ms (khoảng 20 frames) trước khi VAD phát hiện tiếng nói
PRE_VOICE_FRAMES = 20

# Silence: Ngắt câu sau 1.5 giây im lặng (khoảng 50 frames)
SILENCE_FRAMES = 50

# Ngưỡng VAD thuần túy (dùng khi webrtcvad không hoạt động)
# Đo thực tế: nền = 2.1 RMS, giọng = 403 RMS → đặt 250 là đủ bắt giọng, không bị nhiễu
RMS_THRESHOLD = 250

def check_internet(timeout=1.5) -> bool:
    """Kiểm tra nhanh kết nối internet (ping Google DNS)."""
    try:
        socket.create_connection(("8.8.8.8", 53), timeout=timeout)
        return True
    except OSError:
        return False


class STTHandler:
    """Quản lý Speech-to-Text với Ring Buffer VAD + Auto Fallback."""
    
    def __init__(self):
        self.recognizer = sr.Recognizer()
        self.sample_rate = SAMPLE_RATE
        self.ready = False
        self.vad = None
        
        if HAS_WEBRTCVAD:
            self.vad = webrtcvad.Vad()
            self.vad.set_mode(3)  # Mức 3 = khắt khe nhất, loại bỏ nhiều tiếng ồn nền nhất
            
        self.fw_model = None
        self.record_rate = SAMPLE_RATE
        self._has_internet = None  # Cache trạng thái mạng
        self._last_net_check = 0   # Timestamp lần check cuối
        
    def initialize(self) -> bool:
        """Kiểm tra mic và load mô hình."""
        try:
            default_input = sd.query_devices(kind='input')
            logger.info(f"[STT] Microphone mặc định: {default_input['name']}")
            print(f"🎙️ Phát hiện Microphone: {default_input['name']}")
            
            # Khởi tạo thuật toán phát hiện giọng nói
            if HAS_WEBRTCVAD:
                print("🧠 Áp dụng bộ lọc âm WebRTC VAD (Chuyên nghiệp).")
            else:
                print("⚠️ Không có webrtcvad, dùng Fallback Energy VAD.")
                
            # Kiểm tra xem mẫu 16000 Hz có được hỗ trợ trực tiếp hay không
            try:
                sd.check_input_settings(device=default_input['index'], samplerate=16000, channels=CHANNELS, dtype=DTYPE)
                self.record_rate = 16000
                logger.info("[STT] 16000 Hz được hỗ trợ trực tiếp từ thiết bị.")
            except Exception:
                # Thử với 48000 Hz (hầu hết thiết bị USB hỗ trợ 48k)
                try:
                    sd.check_input_settings(device=default_input['index'], samplerate=48000, channels=CHANNELS, dtype=DTYPE)
                    self.record_rate = 48000
                    logger.info("[STT] 16000 Hz không được hỗ trợ. Sử dụng 48000 Hz và sẽ downsampling.")
                except Exception:
                    # Thử với 44100 Hz
                    sd.check_input_settings(device=default_input['index'], samplerate=44100, channels=CHANNELS, dtype=DTYPE)
                    self.record_rate = 44100
                    logger.info("[STT] Sử dụng 44100 Hz và downsampling.")
            
            # ── Load Faster-Whisper model (luôn load sẵn để fallback) ──
            if HAS_FASTER_WHISPER:
                if STT_ENGINE in ("auto", "faster-whisper"):
                    print(f"⏳ Đang tải Faster-Whisper model '{STT_WHISPER_MODEL}' (Lần đầu sẽ download ~150MB)...")
                    self.fw_model = WhisperModel(
                        STT_WHISPER_MODEL, 
                        device=STT_WHISPER_DEVICE, 
                        compute_type=STT_WHISPER_COMPUTE
                    )
                    print("✅ Tải model Faster-Whisper xong! (Sẵn sàng chạy offline)")
            else:
                if STT_ENGINE in ("auto", "faster-whisper"):
                    print("⚠️ faster-whisper chưa cài! Chạy: pip install faster-whisper")
                    if STT_ENGINE == "faster-whisper":
                        print("❌ Không thể khởi tạo STT offline. Cần faster-whisper.")
                        return False
            
            # Hiển thị chế độ STT
            if STT_ENGINE == "auto":
                print("🔄 STT mode: AUTO (Google khi có mạng → Whisper khi mất mạng)")
            elif STT_ENGINE == "faster-whisper":
                print("🏠 STT mode: OFFLINE (Faster-Whisper)")
            else:
                print("🌐 STT mode: ONLINE (Google Speech API)")
            
            # Ghi nháp 0.1s để khởi động mic
            sd.rec(int(0.1 * self.record_rate), samplerate=self.record_rate, channels=CHANNELS, dtype=DTYPE)
            sd.wait()
            
            self.ready = True
            return True
            
        except Exception as e:
            logger.error(f"[STT] Lỗi microphone: {e}")
            print(f"❌ Lỗi thiết bị thu âm: {e}")
            return False

    def _is_online(self) -> bool:
        """Kiểm tra mạng với cache 30 giây (tránh spam check mỗi frame)."""
        now = time.time()
        if now - self._last_net_check > 30:
            self._has_internet = check_internet()
            self._last_net_check = now
            status = "🌐 Online" if self._has_internet else "📴 Offline"
            logger.debug(f"[STT] Network check: {status}")
        return self._has_internet

    def _is_speech(self, frame_bytes: bytes, frame_np: np.ndarray) -> bool:
        """Xác định xem khung âm thanh 30ms này có tiếng hay không."""
        if HAS_WEBRTCVAD and len(frame_bytes) == (CHUNK_SAMPLES * 2):
            # webrtcvad cần đúng chiều dài byte
            try:
                return self.vad.is_speech(frame_bytes, self.sample_rate)
            except Exception:
                pass
        
        # Fallback tính theo âm lượng (RMS)
        rms = np.sqrt(np.mean(frame_np.astype(np.float32) ** 2))
        return rms > RMS_THRESHOLD

    def _record_with_buffer(self) -> np.ndarray | None:
        """
        Thu âm liên tục, rà soát từng cục 30ms.
        - Giữ lại tiếng đệm (Pre-buffer) để không cắt cụt chữ đầu đoạn.
        - Chờ đến khi đủ độ dài im lặng (Silence buffer) mới ngắt câu.
        """
        import queue
        print("\n🎤 Đang nghe... (Nói thử đi bạn)")
        
        ring_buffer = collections.deque(maxlen=PRE_VOICE_FRAMES)
        audio_stream = []
        
        triggered = False
        silence_count = 0
        total_frames = 0
        max_total_frames = int(STT_PHRASE_LIMIT * 1000 / FRAME_DURATION_MS)
        timeout_frames = int(STT_TIMEOUT * 1000 / FRAME_DURATION_MS)
        
        # Tính blocksize tương ứng với record_rate (ở 30ms)
        chunk_samples = int(self.record_rate * (FRAME_DURATION_MS / 1000.0))
        
        # Queue để nhận dữ liệu ghi âm từ luồng callback của sounddevice
        q = queue.Queue()
        
        def callback(indata, frames, time_info, status):
            q.put(indata.copy())
            
        try:
            # Không ép blocksize ở InputStream để sounddevice/PortAudio tự thương lượng tối ưu nhất cho ALSA,
            # tránh việc ALSA bị treo do buffer size không tương thích phần cứng.
            stream = sd.InputStream(
                samplerate=self.record_rate,
                channels=CHANNELS,
                dtype=DTYPE,
                callback=callback
            )
            
            accumulated_samples = []
            
            with stream:
                while True:
                    # Đọc từ queue với timeout ngắn để có thể nhận bắt Ctrl+C (KeyboardInterrupt) ngay lập tức
                    try:
                        data_chunk = q.get(timeout=0.05)
                        accumulated_samples.append(data_chunk)
                    except queue.Empty:
                        if not triggered:
                            # Nếu chưa bắt đầu nói mà đã quá timeout nói
                            pass
                        continue
                    
                    # Nối dữ liệu tích lũy thành mảng phẳng
                    flat_buffer = np.concatenate(accumulated_samples, axis=0) if accumulated_samples else np.array([], dtype=DTYPE)
                    
                    # Xử lý các khung 30ms (chunk_samples) từ flat_buffer
                    while len(flat_buffer) >= chunk_samples:
                        frame_np = flat_buffer[:chunk_samples]
                        flat_buffer = flat_buffer[chunk_samples:]
                        accumulated_samples = [flat_buffer] if len(flat_buffer) > 0 else []
                        
                        # 1. Thực hiện downsampling về 16000 Hz cho frame_16k để phân tích và lưu trữ
                        if self.record_rate == 48000:
                            frame_16k = frame_np[::3]
                        elif self.record_rate == 44100:
                            # Nội suy tuyến tính nhanh sang 16000 Hz
                            num_samples_16k = int(len(frame_np) * 16000 / 44100)
                            xp = np.linspace(0, len(frame_np) - 1, len(frame_np))
                            x = np.linspace(0, len(frame_np) - 1, num_samples_16k)
                            frame_16k = np.interp(x, xp, frame_np.flatten()).astype(np.int16).reshape(-1, 1)
                        else:
                            frame_16k = frame_np
                        
                        # 2. VAD: WebRTC VAD hỗ trợ 16000 hoặc 48000 Hz trực tiếp.
                        # Nếu record_rate là 44100, ta bắt buộc phải dùng frame_16k đã resample về 16000 Hz.
                        frame_bytes = frame_np.tobytes()
                        if HAS_WEBRTCVAD:
                            if self.record_rate in (16000, 48000):
                                is_voice = self.vad.is_speech(frame_bytes, self.record_rate)
                            else:
                                is_voice = self.vad.is_speech(frame_16k.tobytes(), 16000)
                        else:
                            # Fallback RMS (Đã loại bỏ hoàn toàn DC Offset bằng cách trừ trung bình trước khi đo!)
                            frame_clean = frame_np.astype(np.float32) - np.mean(frame_np)
                            rms = np.sqrt(np.mean(frame_clean ** 2))
                            is_voice = rms > RMS_THRESHOLD
                        
                        if not triggered:
                            # Đang chờ giọng nói đầu tiên
                            ring_buffer.append(frame_16k)
                            if is_voice:
                                triggered = True
                                audio_stream.extend(list(ring_buffer))
                                ring_buffer.clear()
                                print("  🔊 (Bắt đầu thu)")
                            else:
                                total_frames += 1
                                if total_frames > timeout_frames:
                                    return None # Hết thời gian chờ bắt đầu nói
                        else:
                            # Đang thu âm câu nói
                            audio_stream.append(frame_16k)
                            total_frames += 1
                            
                            if is_voice:
                                silence_count = 0
                            else:
                                silence_count += 1
                                
                            # Nếu im lặng quá số khung quy định -> ngắt và trả dữ liệu
                            if silence_count > SILENCE_FRAMES:
                                print("  ✅ (Kết thúc do im lặng)")
                                return np.concatenate(audio_stream, axis=0)
                                
                            # Cắt ngang nếu lố giới hạn thời gian (STT_PHRASE_LIMIT)
                            if total_frames > max_total_frames:
                                print(f"  ✅ (Kết thúc do vượt quá {STT_PHRASE_LIMIT} giây)")
                                return np.concatenate(audio_stream, axis=0)
                                
        except Exception as e:
            logger.error(f"[STT_REC] Lỗi InputStream: {e}")
            return None
            
        if len(audio_stream) == 0:
            return None
        return np.concatenate(audio_stream, axis=0)

    def _audio_to_wav_bytes(self, audio: np.ndarray) -> bytes:
        """Gói raw array vào định dạng WAV chuẩn để API dễ nhai."""
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio.tobytes())
        buffer.seek(0)
        return buffer.read()

    def listen(self) -> str | None:
        if not self.ready:
            logger.error("[STT] Cần gọi initialize() trước!")
            return None
            
        audio_data = self._record_with_buffer()
        if audio_data is None:
            return None
            
        wav_bytes = self._audio_to_wav_bytes(audio_data)
        
        # Lưu file debug nội bộ xem thử máy có ghi lộn gì không
        with open("debug_last_record.wav", "wb") as f:
            f.write(wav_bytes)
            
        print("⏳ Đang xử lý giọng nói...")
        
        try:
            if STT_ENGINE == "auto":
                # ── Chế độ AUTO: Google trước → Whisper fallback ──
                text = self._recognize_auto(audio_data, wav_bytes)
            elif STT_ENGINE == "faster-whisper":
                text = self._recognize_faster_whisper(audio_data)
            else:
                # Google Speech API
                wav_buffer = io.BytesIO(wav_bytes)
                with sr.AudioFile(wav_buffer) as source:
                    audio_sr = self.recognizer.record(source)
                text = self._recognize_google(audio_sr)

            if text:
                print(f"📝 Kết quả nhận dạng: \"{text}\"")
                return text
                
        except Exception as e:
            logger.error(f"[STT_LISTEN] Lỗi văng: {e}")
            
        return None

    def _recognize_auto(self, audio_np: np.ndarray, wav_bytes: bytes) -> str | None:
        """
        Chế độ AUTO thông minh:
        1. Kiểm tra mạng
        2. Có mạng → thử Google (nhanh hơn, chính xác hơn cho tiếng Việt)
        3. Mất mạng hoặc Google lỗi → fallback Faster-Whisper local
        """
        if self._is_online():
            # ── Thử Google trước ──
            print("  🌐 [AUTO] Có mạng → Dùng Google STT")
            wav_buffer = io.BytesIO(wav_bytes)
            with sr.AudioFile(wav_buffer) as source:
                audio_sr = self.recognizer.record(source)
            try:
                result = self.recognizer.recognize_google(audio_sr, language=STT_LANG)
                return result
            except sr.UnknownValueError:
                # Nghe nhưng không hiểu => Vẫn phân tích xong, không lỗi mạng => Trả về luôn
                print("❌ Không nghe trọn vẹn được câu, bạn nói lại nhé.")
                return None
            except sr.RequestError as e:
                logger.warning(f"[STT] Lỗi API Google Request: {e}")
                print("  ⚠️ Lỗi kết nối Google STT, chuyển sang Whisper offline...")
        # Đi tiếp xuống phần Fallback
            except Exception as e:
                logger.warning(f"[STT] Lỗi Google STT: {e}")
                print("  ⚠️ Trục trặc kết nối Google STT, chuyển sang Whisper offline...")
        
        # Fallback xuống Whisper
        return self._recognize_faster_whisper(audio_np)
    

    def _recognize_faster_whisper(self, audio_np):
        """Dung mo hinh faster-whisper cuc bo khong can mang."""
        try:
            duration_s = len(audio_np) / self.sample_rate
            if duration_s < 0.8:
                logger.debug(f"[STT] Clip qua ngan ({duration_s:.2f}s), bo qua")
                return None

            print("  \U0001f3e0 [Whisper] Dang nhan dang offline...")
            audio_float = audio_np.astype(np.float32).flatten() / 32768.0

            common_kwargs = dict(
                beam_size=7,
                temperature=0.0,
                no_speech_threshold=0.6,
                condition_on_previous_text=False,
                vad_filter=True,
                vad_parameters=dict(threshold=0.5, min_speech_duration_ms=500, speech_pad_ms=300),
                initial_prompt=(
                    "Bông ơi, bật đèn, tắt quạt, máy lạnh, nhiệt độ, "
                    "thời tiết hôm nay, xổ số, giá vàng."
                )
            )

            # Voi ban "small" da ngu, chi can 1 lan chay kem language="vi"
            # Model se tu dong nhan ra cac tu tieng Anh nam giua cau tieng Viet
            segments, info = self.fw_model.transcribe(audio_float, language="vi", **common_kwargs)
            text_result = " ".join(s.text for s in segments).strip()
            
            logger.info(f"[STT] Offline Whisper -> '{text_result}'")

            if text_result:
                print("  \u2705 [Whisper] Hoan tat nhan dang offline")
            return text_result if text_result else None
        except Exception as e:
            logger.error(f"[STT] Loi FW: {e}")
            return None

def list_microphones():
    print("\n🎙️ Danh sách thiết bị audio:")
    devices = sd.query_devices()
    for i, dev in enumerate(devices):
        if dev['max_input_channels'] > 0:
            marker = " ← MẬC ĐỊNH" if i == sd.default.device[0] else ""
            print(f"  [{i}] {dev['name']} (inputs: {dev['max_input_channels']}){marker}")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    list_microphones()
    
    # Test network detection
    print(f"\n🌐 Internet: {'Có mạng' if check_internet() else 'Mất mạng'}")
    print(f"🔧 STT Engine: {STT_ENGINE}")
    
    stt = STTHandler()
    if stt.initialize():
        print("\n--- TEST MICRO BẬT MỞ LIÊN TỤC (Ctrl+C để dừng) ---\n")
        try:
            while True:
                txt = stt.listen()
                if txt:
                    print(f"✅ Ghi nhận thành công: {txt}")
                print("-" * 30)
        except KeyboardInterrupt:
            print("\n👋 Đã thoát test.")
