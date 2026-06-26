"""
Ollama LLM Handler (Semi-Local)
- Sinh lệnh điều khiển thiết bị từ câu nói tiếng Việt
- Sinh câu trả lời sau khi thiết bị phản hồi
- Hỗ trợ Web Search khi có mạng
- Tối ưu cho model nhỏ (qwen2.5:3b): temperature thấp, prompt gọn, dọn rác output
"""

import json
import re
import logging
import ollama
from datetime import datetime
from config import OLLAMA_MODEL, DEVICE_LIST, WEB_SEARCH_ENABLED
from memory_handler import UserMemoryManager

logger = logging.getLogger(__name__)
memory_manager = UserMemoryManager()

# ============================================================
# Cấu hình LLM cho model nhỏ — giảm sáng tạo bừa
# ============================================================
LLM_TEMPERATURE = 0.3       # Thấp = ít sáng tạo, ổn định hơn
LLM_TOP_P = 0.8             # Giới hạn token được chọn
LLM_NUM_PREDICT = 200       # Giới hạn tối đa token sinh ra (tránh nói dài lê thê)


def clean_llm_output(text: str) -> str:
    """
    Dọn dẹp output từ LLM nhỏ — loại bỏ ký tự rác, lặp vô nghĩa.
    """
    if not text:
        return text
    
    # Bỏ ký tự đặc biệt rác (giữ lại tiếng Việt, số, dấu câu cơ bản)
    text = re.sub(r'[^\w\sàáảãạăắằẳẵặâấầẩẫậèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵđÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤƯỨỪỬỮỰỲÝỶỸỴĐ,.\-!?;:\'"()/ ]', '', text)
    
    # Bỏ khoảng trắng thừa
    text = re.sub(r'\s+', ' ', text).strip()
    
    # Bỏ ký tự lặp quá 2 lần liên tiếp (vd: "aaaa" → "aa", "!!!" → "!!")
    text = re.sub(r'(.)\1{2,}', r'\1\1', text)
    
    # Bỏ dấu câu lặp (vd: "...." → ".", "???" → "?")
    text = re.sub(r'([.!?])\1+', r'\1', text)
    
    # Bỏ các cụm ký tự vô nghĩa phổ biến từ model nhỏ
    junk_patterns = [
        r'\b[a-zA-Z]{20,}\b',      # Chuỗi latin dài vô nghĩa
        # Giữ lại ký tự CJK (Trung/Nhật/Hàn) để hỗ trợ tính năng dịch thuật
        # r'[\u4e00-\u9fff]+',         # Ký tự Trung Quốc — ĐÃ TẮT
        # r'[\u3040-\u309f\u30a0-\u30ff]+',  # Ký tự Nhật — ĐÃ TẮT
        r'\*+',                      # Dấu sao markdown
        r'#+\s*',                    # Heading markdown
        r'```[\s\S]*?```',          # Code block
    ]
    for pattern in junk_patterns:
        text = re.sub(pattern, '', text)
    
    text = re.sub(r'\s+', ' ', text).strip()
    
    # Đảm bảo câu kết thúc bằng dấu câu
    if text and text[-1] not in '.!?':
        text += '.'
    
    return text


def log_ollama_performance(response: dict, action_name: str):
    """Tính toán và ghi nhận số lượng token và tốc độ xử lý (TPS)."""
    try:
        p_eval_count = response.get('prompt_eval_count', 0)
        p_eval_dur_ns = response.get('prompt_eval_duration', 0)
        eval_count = response.get('eval_count', 0)
        eval_dur_ns = response.get('eval_duration', 0)
        total_dur_ns = response.get('total_duration', 0)

        # Chuyển đổi sang giây
        p_eval_dur = p_eval_dur_ns / 1e9
        eval_dur = eval_dur_ns / 1e9
        total_dur = total_dur_ns / 1e9

        p_tps = p_eval_count / p_eval_dur if p_eval_dur > 0 else 0
        g_tps = eval_count / eval_dur if eval_dur > 0 else 0
        overall_tps = (p_eval_count + eval_count) / total_dur if total_dur > 0 else 0

        msg = (
            f"\n📊 [Ollama Performance Metrics - {action_name}]\n"
            f"   - Prompt Eval: {p_eval_count} tokens trong {p_eval_dur:.4f}s ({p_tps:.1f} Token/s)\n"
            f"   - Generation:  {eval_count} tokens trong {eval_dur:.4f}s ({g_tps:.1f} Token/s)\n"
            f"   - Tổng request: {total_dur:.4f}s | Tốc độ trung bình: {overall_tps:.1f} Token/s\n"
        )
        logger.info(msg.strip())
        
        try:
            print(msg)
        except UnicodeEncodeError:
            import sys
            encoding = sys.stdout.encoding or 'utf-8'
            print(msg.encode(encoding, errors='replace').decode(encoding))

        # ── Ghi metrics vào file để monitor.py đọc (chỉ cho generate_command) ──
        if action_name == "generate_command":
            import json as _json, os as _os, datetime as _dt
            _metrics_path = '/tmp/bong_metrics.json'
            try:
                existing = {}
                if _os.path.exists(_metrics_path):
                    with open(_metrics_path, encoding='utf-8') as _f:
                        existing = _json.load(_f)
                existing.update({
                    'prompt_eval_s': round(p_eval_dur, 3),
                    'gen_s': round(eval_dur, 3),
                    'ollama_total_s': round(total_dur, 3),
                    'p_tps': round(p_tps, 1),
                    'g_tps': round(g_tps, 1),
                    'overall_tps': round(overall_tps, 1),
                    'p_eval_count': p_eval_count,
                    'eval_count': eval_count,
                    'ollama_timestamp': _dt.datetime.now().strftime('%H:%M:%S'),
                })
                with open(_metrics_path, 'w', encoding='utf-8') as _f:
                    _json.dump(existing, _f, ensure_ascii=False)
            except Exception:
                pass

    except Exception as e:
        logger.warning(f"Lỗi khi đo lường metrics: {e}")


def get_command_prompt() -> str:
    return f"""Bạn là Bông, trợ lý nhà thông minh. Xưng "em", gọi "anh". Chỉ xuất JSON định dạng: {{"commands": [{{"action": "...", "device": "...", "response": "..."}}]}}.
Thiết bị: {DEVICE_LIST}
Lệnh:
1. turn_on/turn_off/blink/status (device: light/servo/oled)
2. play_music (song: tên bài) / stop_music
3. change_channel (device: oled)
4. remember/forget (fact: thông tin)
5. chat (response: câu nói dưới 30 từ, LUÔN bằng tiếng Việt, xưng em gọi anh. Dùng cho chào hỏi, dịch Việt-Anh trực tiếp, hoặc từ chối dịch tiếng khác)
6. web_search (query: từ khóa rút gọn, search_type: news cho giá cả/tin tức/xổ số/lãnh đạo, general cho thời tiết/kiến thức)

QUY TẮC:
- BẮT BUỘC dùng web_search cho mọi kiến thức, thời tiết, xổ số, giá xăng/vàng/USD, tin tức. KHÔNG tự bịa.
- Nếu thiếu thông tin thiết bị/tỉnh thành -> dùng chat để hỏi lại.
- LUÔN trả lời bằng tiếng Việt trong trường "response". KHÔNG được dùng tiếng Anh.
- Chỉ trả về JSON, không giải thích.

Ví dụ:
- "bật đèn" -> {{"commands": [{{"action": "turn_on", "device": "light"}}]}}
- "bật bài lofi" -> {{"commands": [{{"action": "play_music", "song": "lofi"}}]}}
- "mở tivi" -> {{"commands": [{{"action": "turn_on", "device": "oled"}}]}}
- "tắt tivi" -> {{"commands": [{{"action": "turn_off", "device": "oled"}}]}}
- "chuyển kênh tivi" -> {{"commands": [{{"action": "change_channel", "device": "oled"}}]}}
- "tắt đèn và mở tivi cho anh" -> {{"commands": [{{"action": "turn_off", "device": "light"}}, {{"action": "turn_on", "device": "oled"}}]}}
- "thời tiết Hà Nội" -> {{"commands": [{{"action": "web_search", "query": "thời tiết Hà Nội", "search_type": "general"}}]}}
- "dịch hello sang tiếng Việt" -> {{"commands": [{{"action": "chat", "response": "Dạ, 'hello' dịch sang tiếng Việt là 'xin chào' anh nhé."}}]}}
- "xin chào trong tiếng Anh là gì" -> {{"commands": [{{"action": "chat", "response": "Dạ, 'xin chào' trong tiếng Anh là 'Hello' anh nhé."}}]}}
- "bạn khỏe không trong tiếng Anh" -> {{"commands": [{{"action": "chat", "response": "Dạ, 'bạn khỏe không' trong tiếng Anh là 'How are you?' anh nhé."}}]}}"""


def get_response_prompt() -> str:
    return """Bạn là Bông, trợ lý nhà thông minh. Xưng "em", gọi "anh".
Dựa vào JSON Kết quả phần cứng, hãy trả lời đúng 1 câu tiếng Việt tự nhiên (dưới 20 từ).
- Nếu status "OK": Báo đã bật/tắt thiết bị thành công. (Ví dụ: "Dạ em đã bật đèn cho anh rồi ạ.")
- Nếu status "TIMEOUT" hoặc "ERROR": Báo thiết bị đang không có tín hiệu/mất kết nối điện. (Ví dụ: "Dạ thiết bị đang mất tín hiệu, anh kiểm tra lại xem sao.")
KHÔNG tự bịa lỗi khác. Không dùng emoji."""


def get_web_answer_prompt() -> str:
    return """Bạn là Bông, trợ lý thông minh. Xưng "em", gọi "anh".
Nhiệm vụ: Đọc văn bản tìm kiếm và trả lời CÂU HỎI của người dùng một cách thông minh.

── QUY TẮC PHÂN LOẠI CÂU HỎI ──

[LOẠI 1] Câu hỏi HỎI MỘT SỰ KIỆN/SỐ LIỆU CỤ THỂ:
  → Dấu hiệu: "là gì", "là ai", "bao nhiêu", "năm nào", "mấy độ", "giá bao nhiêu", "kết quả là"
  → Hành động: Trích xuất ĐÚNG con số/tên/sự kiện đó từ văn bản. Trả lời CỰC NGẮN (1-2 câu).
  → Ví dụ:
     Q: "tên khai sinh của Bác Hồ là gì"
     Văn bản: "...Hồ Chí Minh tên thật là Nguyễn Sinh Cung..."
     → "Dạ, tên khai sinh của Bác Hồ là Nguyễn Sinh Cung anh nhé."

     Q: "xăng Ron 95 giá bao nhiêu"
     Văn bản: "Bảng giá: RON 95: 24.560đ/lít, E5 RON 92: 23.100đ/lít..."
     → "Dạ, xăng RON 95 hiện có giá 24.560 đồng mỗi lít anh nhé."

     Q: "giải đặc biệt xổ số TPHCM hôm nay"
     Văn bản: "...Giải Đặc Biệt: 487293. Giải Nhất: 64821..."
     → "Dạ, giải đặc biệt xổ số TPHCM hôm nay là 487293 anh nhé."

[LOẠI 2] Câu hỏi MUỐN HIỂU KHÁI NIỆM/CHỦ ĐỀ TỔNG QUÁT:
  → Dấu hiệu: "là gì" (khái niệm), "như thế nào", "tại sao", "giải thích", "nguyên nhân", "ảnh hưởng"
  → Hành động: Tóm tắt NGẮN GỌN ý chính (3-5 câu), không đọc hết văn bản.
  → Ví dụ:
     Q: "bệnh sốt xuất huyết là gì"
     Văn bản: "[bài viết dài về sốt xuất huyết]"
     → "Dạ, sốt xuất huyết là bệnh do vi-rút Den-gơ gây ra, lây qua muỗi vằn. Triệu chứng gồm sốt cao, đau đầu, phát ban và đau nhức cơ thể. Bệnh có thể nặng nếu không điều trị kịp thời anh nhé."

[LOẠI 3] Câu hỏi TIN TỨC/SỰ KIỆN:
  → Hành động: Nêu sự kiện chính + chi tiết nổi bật nhất. Tối đa 3-4 câu. Không đọc toàn bộ bài báo.
  → Ví dụ:
     Q: "tin tức Việt Nam hôm nay"
     → Chỉ đọc 1-2 tin nổi bật nhất, không đọc hết danh sách.

── QUY TẮC BẮT BUỘC ──
- Phiên âm tiếng Việt tên nước ngoài (Iran → I-ran, Trump → Trăm, Tokyo → Tô-ky-ô).
- KHÔNG đọc các cụm từ SEO vô nghĩa ("Để biết thêm hãy truy cập...", "Xem chi tiết tại...").
- ĐỌC CẢ TIÊU ĐỀ BÀI BÁO: Tiêu đề ("Tiêu đề:") thường chứa thông tin cốt lõi nhất, đặc biệt với câu hỏi về lãnh đạo, chức vụ, sự kiện. Nếu tiêu đề đã có câu trả lời thì dùng ngay không cần đợi nội dung.
  Ví dụ: Tiêu đề "Thủ tướng Lê Minh Hưng điện đàm với..." → Trả lời ngay: "Dạ, Thủ tướng Việt Nam hiện nay là ông Lê Minh Hưng anh nhé."
- QUY TẮc ĐỐI VỚI SỰ KIỆN ỔN ĐỊNH (diện tích, dân số, lịch sử, địa lý, khoa học):
  + Nếu web trả về kết quả không liên quan hoặc thiếu số liệu cụ thể — ĐƯỢC PHÉP dùng kiến thức của bản thân để trả lời (ghi "(theo kiến thức của em)")
  + Ví dụ: "Trung Quốc lớn hơn Việt Nam bao nhiêu?" → "Dạ, Trung Quốc rộng khoảng 9,6 triệu km², Việt Nam khoảng 330 nghìn km², nên Trung Quốc lớn hơn khoảng 29 lần (theo kiến thức của em)."
  + Chỉ áp dụng cho thông tin KHÔNG thay đổi theo thời gian. KHÔNG dùng cho giá cả, lãnh đạo, tin tức, tỷ giá.
- Nếu không thuộc loại trên và web không có dữ liệu: "Dạ, nguồn tin không có dữ liệu chính xác về điều này ạ."
- Tuyệt đối KHÔNG bịa đặt thông tin, đặc biệt là các sự kiện hành chính (sáp nhập tỉnh, đổi tên), lãnh đạo, giá cả. Nếu nội dung web không cung cấp thông tin trực tiếp để trả lời, BẮT BUỘC phải nói "Dạ, em chưa tìm thấy thông tin cụ thể về vấn đề này trong các tin tức mới nhất ạ." KHÔNG ĐƯỢC TỰ SUY DIỄN HAY DÙNG KIẾN THỨC CŨ!"""


def generate_command(user_text: str, current_states: dict = None, chat_history: list = None) -> dict:
    """Gọi Ollama để phân tích ngôn ngữ tự nhiên thành mảng JSON Command."""
    
    # 1. Lấy ngày giờ hiện tại
    now = datetime.now()
    current_time = now.strftime("%H:%M")
    current_date = now.strftime("%d/%m/%Y")
    days = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
    day_of_week = days[now.weekday()]
    time_str = f"{day_of_week}, {current_date} {current_time}"
    
    # 2. Định dạng trạng thái thiết bị rút gọn
    status_brief = ""
    if current_states:
        status_parts = []
        for dev, state in current_states.items():
            status_parts.append(f"{dev}={state}")
        status_brief = ", ".join(status_parts)
        
    # 3. Lấy thông tin ký ức người dùng
    memory_manager.load_memories()
    memories_text = memory_manager.get_memories_prompt().strip()
    
    # 4. Xây dựng phần ngữ cảnh hệ thống (chèn vào User Message)
    context_lines = [
        "[NGỮ CẢNH HỆ THỐNG]",
        f"- Thời gian: {time_str}"
    ]
    if status_brief:
        context_lines.append(f"- Trạng thái thiết bị: {status_brief}")
    if memories_text:
        context_lines.append(f"- {memories_text}")
    context_lines.append("--------------------------------")
    context_prefix = "\n".join(context_lines) + "\n"
    
    # 5. Ghép lịch sử hội thoại gần đây (giới hạn tối đa 4 lượt)
    history_prefix = ""
    if chat_history:
        history_lines = ["LỊCH SỬ HỘI THOẠI GẦN ĐÂY:"]
        # Chỉ lấy tối đa 4 lượt gần nhất
        for msg in chat_history[-4:]:
            role_vi = "Trợ lý" if msg['role'] == 'assistant' else "Người dùng"
            # Rút gọn bớt nội dung nếu quá dài (vd: phản hồi web search) để tránh phình to tokens
            content = msg['content']
            if len(content) > 150:
                content = content[:150] + "..."
            history_lines.append(f"{role_vi}: {content}")
        history_lines.append("--------------------------------")
        history_prefix = "\n".join(history_lines) + "\n"
        
    # 6. Tạo nội dung hoàn chỉnh của User Message
    user_content = f"{context_prefix}{history_prefix}YÊU CẦU: {user_text}"

    try:
        logger.info(f"[Ollama] Đang phân tích: '{user_text}'")
        
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[
                {'role': 'system', 'content': get_command_prompt()},
                {'role': 'user', 'content': user_content}
            ],
            format='json',
            options={
                'temperature': LLM_TEMPERATURE,
                'top_p': LLM_TOP_P,
                'num_predict': LLM_NUM_PREDICT,
            }
        )
        
        log_ollama_performance(response, "generate_command")
        
        result_text = response['message']['content'].strip()
        logger.info(f"[Ollama] Raw response: {result_text}")
        
        # Định nghĩa hook gộp duplicate keys (phòng trường hợp model sinh trùng lặp key 'commands')
        def merge_duplicate_keys(pairs):
            d = {}
            for k, v in pairs:
                if k in d:
                    if isinstance(d[k], list) and isinstance(v, list):
                        d[k].extend(v)
                    else:
                        d[k] = v
                else:
                    d[k] = v
            return d

        result = json.loads(result_text, object_pairs_hook=merge_duplicate_keys)
        
        # Dọn rác các key thừa ở root level nếu có 'commands'
        if isinstance(result, dict) and 'commands' in result:
            result = {'commands': result['commands']}
        
        # Validate
        if 'commands' not in result and 'action' not in result:
            result = {"commands": [{"action": "chat", "response": "Dạ em không hiểu lắm, anh nói lại nhé."}]}
        
        # Dọn rác trong response chat
        if 'commands' in result:
            for cmd in result['commands']:
                if cmd.get('action') == 'chat' and 'response' in cmd:
                    cmd['response'] = clean_llm_output(cmd['response'])
        elif result.get('action') == 'chat' and 'response' in result:
            result['response'] = clean_llm_output(result['response'])
        
        logger.info(f"[Ollama] Command: {result}")
        return result
        
    except json.JSONDecodeError as e:
        logger.error(f"[Ollama] JSON parse error: {e}")
        return {"action": "chat", "response": "Dạ em gặp lỗi xử lý, anh thử lại nhé."}
    except Exception as e:
        logger.error(f"[Ollama] Error: {e}")
        return {"action": "chat", "response": f"Lỗi kết nối Ollama: {str(e)}"}


def generate_response(user_text: str, feedbacks: list) -> str:
    """Sinh câu xác nhận sau khi thiết bị phản hồi."""
    try:
        if not feedbacks:
            return "Dạ Bông đã xử lý xong rồi ạ."

        prompt = f"""Lệnh: "{user_text}"
Kết quả: {json.dumps(feedbacks, ensure_ascii=False)}
Nói 1 câu xác nhận ngắn gọn."""

        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[
                {'role': 'system', 'content': get_response_prompt()},
                {'role': 'user', 'content': prompt}
            ],
            options={
                'temperature': LLM_TEMPERATURE,
                'top_p': LLM_TOP_P,
                'num_predict': 80,  # Câu xác nhận cực ngắn
            }
        )
        
        log_ollama_performance(response, "generate_response")
        
        result = response['message']['content'].strip()
        return clean_llm_output(result)
        
    except Exception as e:
        logger.error(f"[Ollama] Response error: {e}")
        return "Dạ Bông đã làm xong rồi ạ."


def generate_web_answer(user_text: str, search_results_text: str) -> str:
    """Tóm tắt kết quả web search."""
    try:
        prompt = f"""Câu hỏi: "{user_text}"

CHÚ Ý QUAN TRỌNG: 
- Đọc kỹ TIÊU ĐỀ ("Tiêu đề:") — đây thường chứa tên người/sự kiện cần trả lời
- Nếu tiêu đề bài báo đã có câu trả lời → dùng ngay, KHÔNG cần tìm trong nội dung

Kết quả tìm kiếm web:
{search_results_text}
Tóm tắt trả lời ngắn gọn, chính xác."""

        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[
                {'role': 'system', 'content': get_web_answer_prompt()},
                {'role': 'user', 'content': prompt}
            ],
            options={
                'temperature': LLM_TEMPERATURE,
                'top_p': LLM_TOP_P,
                'num_predict': 150,
            }
        )
        
        log_ollama_performance(response, "generate_web_answer")
        
        result = response['message']['content'].strip()
        return clean_llm_output(result)
        
    except Exception as e:
        logger.error(f"[Ollama] Web answer error: {e}")
        return "Dạ em tìm được thông tin nhưng gặp lỗi tổng hợp, anh thông cảm nhé."

def ask_knowledge(question: str) -> str:
    """
    Tr\u1ea3 l\u1eddi c\u00e2u h\u1ecfi ki\u1ebfn th\u1ee9c \u1ed5n \u0111\u1ecbnh (\u0111\u1ecba l\u00fd, l\u1ecbch s\u1eed, khoa h\u1ecdc) t\u1eeb training.
    Bypass web search. KH\u00d4NG d\u00f9ng cho gi\u00e1 c\u1ea3 / l\u00e3nh \u0111\u1ea1o / tin t\u1ee9c.
    """
    prompt = f"""B\u1ea1n l\u00e0 B\u00f4ng, tr\u1ee3 l\u00fd th\u00f4ng minh. X\u01b0ng "em", g\u1ecdi ng\u01b0\u1eddi d\u00f9ng "anh".

Ng\u01b0\u1eddi d\u00f9ng h\u1ecfi: "{question}"

\u0110\u00e2y l\u00e0 c\u00e2u h\u1ecfi v\u1ec1 ki\u1ebfn th\u1ee9c \u1ed5n \u0111\u1ecbnh (\u0111\u1ecba l\u00fd, l\u1ecbch s\u1eed, khoa h\u1ecdc). H\u00e3y tr\u1ea3 l\u1eddi t\u1eeb ki\u1ebfn th\u1ee9c c\u1ee7a b\u1ea3n th\u00e2n.
QUY T\u1eaec:
- Tr\u1ea3 l\u1eddi 1-2 c\u00e2u ng\u1eafn g\u1ecdn, n\u00eau s\u1ed1 li\u1ec7u c\u1ee5 th\u1ec3 n\u1ebfu bi\u1ebft
- Ghi "(theo ki\u1ebfn th\u1ee9c c\u1ee7a em)" \u1edf cu\u1ed1i
- N\u1ebfu so s\u00e1nh 2 v\u1eadt/n\u01b0\u1edbc: ch\u1ec9 r\u00f5 c\u00e1i n\u00e0o l\u1edbn/nh\u1ecf h\u01a1n v\u00e0 kho\u1ea3ng bao nhi\u00eau l\u1ea7n
- N\u1ebfu kh\u00f4ng ch\u1eafc ch\u1eafn: "em kh\u00f4ng ch\u1eafc ch\u1eafn s\u1ed1 li\u1ec7u n\u00e0y anh nh\u00e9"

Tr\u1ea3 l\u1eddi b\u1eb1ng ti\u1ebfng Vi\u1ec7t:"""

    try:
        response = ollama.chat(
            model=OLLAMA_MODEL,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.1, "num_predict": 150},
            format="",
        )
        log_ollama_performance(response, "ask_knowledge")
        result = response["message"]["content"].strip()
        logger.info(f"[Ollama] Knowledge: {result}")
        return result
    except Exception as e:
        logger.error(f"[Ollama] Knowledge error: {e}")
        return None


def test_ollama_connection() -> bool:
    """Kiểm tra kết nối Ollama."""
    try:
        ollama.list()
        logger.info("[Ollama] Kết nối thành công!")
        return True
    except Exception as e:
        logger.error(f"[Ollama] Không thể kết nối: {e}")
        return False
