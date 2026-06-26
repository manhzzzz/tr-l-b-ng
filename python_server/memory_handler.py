"""
Bộ quản lý bộ nhớ dài hạn của trợ lý Bông (Persistent Long-Term Memory)
Lưu trữ sở thích, thói quen và thông tin cá nhân của người dùng vào file JSON.
"""

import os
import json
import logging

logger = logging.getLogger(__name__)

class UserMemoryManager:
    def __init__(self, filename="user_memory.json"):
        # Định vị file nằm cùng thư mục với file code này
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.filepath = os.path.join(base_dir, filename)
        self.memories = []
        self.load_memories()

    def load_memories(self):
        """Đọc danh sách ghi nhớ từ file JSON."""
        try:
            if os.path.exists(self.filepath):
                with open(self.filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        self.memories = data
                    else:
                        self.memories = []
            else:
                self.memories = []
        except Exception as e:
            logger.error(f"[Memory] Lỗi khi đọc file bộ nhớ: {e}")
            self.memories = []

    def save_memories(self):
        """Lưu danh sách ghi nhớ xuống file JSON."""
        try:
            with open(self.filepath, 'w', encoding='utf-8') as f:
                json.dump(self.memories, f, ensure_ascii=False, indent=4)
        except Exception as e:
            logger.error(f"[Memory] Lỗi khi lưu file bộ nhớ: {e}")

    def remember_fact(self, fact: str) -> str:
        """
        Ghi nhớ thêm một thông tin/sở thích mới.
        Loại bỏ khoảng trắng thừa, loại bỏ dấu câu thừa ở cuối để so sánh.
        """
        if not fact or not isinstance(fact, str):
            return "Dạ thông tin không hợp lệ."
        
        fact = fact.strip()
        # Loại bỏ các cụm từ đệm thông thường do LLM hoặc người dùng nói như "Nhớ là ", "Ghi nhớ "
        import re
        while True:
            new_fact = re.sub(r'^(nhớ là|ghi nhớ|nhớ giúp em|nhớ giúp anh|nhớ giùm em|nhớ giùm anh|anh thích|em thích|tôi thích|em muốn|anh muốn)\s+', '', fact, flags=re.I)
            if new_fact == fact:
                break
            fact = new_fact
            
        # Viết hoa chữ cái đầu
        if fact:
            fact = fact[0].upper() + fact[1:]
        
        # Kiểm tra xem thông tin đã tồn tại chưa (so sánh không phân biệt hoa thường)
        fact_lower = fact.lower()
        for existing in self.memories:
            if existing.lower() == fact_lower:
                return f"Dạ, thông tin '{fact}' đã có sẵn trong bộ nhớ của em rồi ạ."
            
        self.memories.append(fact)
        self.save_memories()
        logger.info(f"[Memory] Đã ghi nhớ: {fact}")
        return f"Dạ, em đã ghi nhớ điều này rồi ạ: '{fact}'."

    def forget_fact(self, query: str) -> tuple[int, list]:
        """
        Xóa các dòng ghi nhớ chứa từ khóa query (không phân biệt hoa thường).
        Trả về số lượng dòng đã xóa và danh sách dòng đã xóa.
        """
        if not query or not isinstance(query, str):
            return 0, []
        
        import re
        query_lower = query.lower().strip(" .,?!")
        
        # 1. Loại bỏ các từ đệm cảm thán cuối câu (suffix particles)
        while True:
            new_query = re.sub(r'\s+(nhé|nha|ạ|đi|nhé\s+ạ|nha\s+bông|ơi)$', '', query_lower, flags=re.I)
            if new_query == query_lower:
                break
            query_lower = new_query.strip(" .,?!")
            
        # 2. Loại bỏ các tiền tố thông thường ở đầu query
        while True:
            new_query = re.sub(r'^(sở thích|thông tin|ghi nhớ|việc|chuyện|phần|mục)\s+', '', query_lower, flags=re.I)
            if new_query == query_lower:
                break
            query_lower = new_query.strip()
            
        new_memories = []
        removed = []

        # Tách từ khóa để so sánh mờ (fuzzy word-overlap)
        query_words = set(query_lower.split())

        for item in self.memories:
            item_lower = item.lower()
            # Khớp trực tiếp (substring)
            if query_lower in item_lower:
                removed.append(item)
                continue
            # Khớp mờ: nếu >50% từ của query xuất hiện trong item → coi như trùng
            item_words = set(item_lower.split())
            if query_words and len(query_words) >= 2:
                overlap = query_words & item_words
                ratio = len(overlap) / len(query_words)
                if ratio >= 0.5:
                    removed.append(item)
                    continue
            new_memories.append(item)

        self.memories = new_memories
        self.save_memories()

        if removed:
            logger.info(f"[Memory] Đã xóa {len(removed)} ghi nhớ chứa: '{query}'")
        return len(removed), removed

    def get_memories_prompt(self) -> str:
        """
        Tạo chuỗi mô tả các thông tin đã ghi nhớ để nhúng vào system prompt của Ollama.
        """
        if not self.memories:
            return ""
            
        prompt = "\nTHÔNG TIN ĐÃ NHỚ VỀ ANH (SỞ THÍCH & CÁ NHÂN - BẮT BUỘC lưu ý khi phản hồi):\n"
        for item in self.memories:
            prompt += f"- {item}\n"
        return prompt
