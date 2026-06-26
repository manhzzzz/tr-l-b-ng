"""
Web Search Module (Semi-Local)
- Ưu tiên tìm kiếm web qua Bing/Google (kết quả chất lượng cao)
- Cào sâu: Featured Snippet + Snippet thường
- Chống ngẽn bằng BeautifulSoup & User-Agent
"""

import logging
import socket
import urllib.parse
import requests
from bs4 import BeautifulSoup
from config import WEB_SEARCH_MAX_RESULTS

logger = logging.getLogger(__name__)

HEADERS_BING = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36 Edg/119.0.0.0",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.5"
}
HEADERS_GOOGLE = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.5"
}


def check_internet(timeout=2.0) -> bool:
    """Kiểm tra nhanh kết nối internet."""
    try:
        socket.create_connection(("8.8.8.8", 53), timeout=timeout)
        return True
    except OSError:
        return False


def _fetch_page_content(url: str, max_chars: int = 1500) -> str:
    """Cào nội dung chi tiết từ URL trang web để lấy số liệu cụ thể (giá, thời tiết...)."""
    try:
        # Tăng timeout để kịp nhảy qua các lớp redirect của Google News RSS
        resp = requests.get(url, headers=HEADERS_BING, timeout=10, allow_redirects=True)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.content, 'html.parser')  # Dùng content thay vì text để tránh lỗi Unicode
        
        # Xoá rác
        for tag in soup.find_all(['script', 'style', 'nav', 'header', 'footer', 'aside', 'form', 'iframe', 'noscript']):
            tag.decompose()
            
        # Thêm khoảng trắng vào giữa các thẻ td, th để bảng giá không gộp dính số
        for cell in soup.find_all(['td', 'th', 'div', 'p']):
            cell.append(" ")
            
        # Ưu tiên thẻ article/main
        main = soup.find('article') or soup.find('main')
        if not main:
            main = soup.find('div', class_=lambda c: c and any(k in str(c).lower() for k in ['content', 'article', 'post', 'detail']))
        target = main if main else soup.body
        
        if not target:
            return ""
        
        text = target.get_text(separator=' ', strip=True)
        text = ' '.join(text.split())
        return text[:max_chars]
    except Exception as e:
        logger.debug(f"[WebSearch] Lỗi cào trang (có thể do timeout): {e}")
        return ""


def _search_google_news_rss(query: str, max_results: int = 5) -> list[dict]:
    """Tìm kiếm TIN TỨC qua Google News RSS — không bị chặn JS/Captcha."""
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=vi&gl=VN&ceid=VN:vi"
    resp = requests.get(url, headers=HEADERS_GOOGLE, timeout=10)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "xml")
    items = soup.find_all("item")
    
    results = []
    first_url = None
    
    for item in items[:max_results]:
        title = item.find("title")
        link_tag = item.find("link")
        link_url = link_tag.get_text(strip=True) if link_tag else ""
        
        desc = item.find("description")
        snippet = ""
        if desc and desc.string:
            desc_soup = BeautifulSoup(desc.string, "html.parser")
            snippet = desc_soup.get_text(separator=" ", strip=True)
        
        title_text = title.get_text(strip=True) if title else ""
        if not title_text:
            continue
            
        if not first_url and link_url.startswith("http"):
            first_url = link_url
            
        results.append({
            "title": title_text,
            "snippet": snippet[:600] if snippet else title_text
        })
    
    # Cào sâu bài báo đầu tiên để lấy chi tiết
    if first_url:
        print(f"  🔎 Đang cào chi tiết: {first_url[:60]}...")
        deep = _fetch_page_content(first_url)
        if deep and len(deep) > 50:
            results.append({
                "title": "[Nội dung chi tiết bài báo 1]",
                "snippet": deep
            })
    
    return results


def _search_bing(query: str, max_results: int, is_hot_news: bool = False) -> list[dict]:
    """Tìm kiếm bằng Bing — cào cả Featured Snippet lẫn kết quả thường."""
    # Bọc ngoặc kép nếu query có nhiều từ tiếng Việt, tránh Bing tách token sai
    encoded_query = urllib.parse.quote(query)
    url = f"https://www.bing.com/search?q={encoded_query}&setlang=vi"
    if is_hot_news:
        url += "&filters=ex1%3a%22ez1%22"  # Ép Bing chỉ lấy 24h qua
    
    resp = requests.get(url, headers=HEADERS_BING, timeout=10)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, 'html.parser')
    
    results = []
    first_url = None
    
    # === TẦNG 1: Cào Featured Snippet / Answer Box (chứa dữ liệu giá, thời tiết...) ===
    for ans_class in ['b_ans', 'b_top', 'b_topb']:
        for ans_box in soup.find_all('div', class_=ans_class):
            ans_text = ans_box.get_text(separator=' ', strip=True)
            if len(ans_text) > 30:
                results.append({
                    "title": "[Kết quả nổi bật]",
                    "snippet": ans_text[:1000]
                })
    
    # === TẦNG 2: Cào kết quả tìm kiếm thường ===
    for li in soup.find_all('li', class_='b_algo'):
        title_elem = li.find('h2')
        if not title_elem:
            continue
        
        # Lấy URL thật của kết quả đầu tiên (Bing dùng redirect, phải lấy từ cite hoặc decode)
        if first_url is None:
            # Cách 1: Lấy từ thẻ cite (URL gốc hiện giao diện)
            cite = li.find('cite')
            if cite:
                raw_url = cite.get_text(strip=True).split(' ')[0]
                if not raw_url.startswith('http'):
                    raw_url = 'https://' + raw_url
                first_url = raw_url
            else:
                # Cách 2: Lấy href (có thể là redirect)
                link = title_elem.find('a')
                if link and link.get('href', '').startswith('http'):
                    first_url = link['href']
            
        # Lấy toàn bộ text trong kết quả (bao gồm cả bảng, list nếu có)
        snippet = li.get_text(separator=' ', strip=True)
        
        if len(snippet) < 20:
            continue
            
        results.append({
            "title": title_elem.get_text(strip=True),
            "snippet": snippet[:600]
        })
        if len(results) >= max_results + 2:  # +2 cho featured
            break
    
    # === TẦNG 3: Cào sâu trang đầu tiên để lấy số liệu chi tiết ===
    if first_url:
        print(f"  🔎 Đang cào chi tiết: {first_url[:60]}...")
        deep = _fetch_page_content(first_url)
        if deep and len(deep) > 50:
            results.append({
                "title": "[Nội dung chi tiết trang 1]",
                "snippet": deep
            })
            
    return results


def _has_vietnamese(text: str) -> bool:
    """Kiểm tra xem text có chứa chữ tiếng Việt không (có dấu)."""
    vi_chars = set("àáâãèéêìíòóôõùúýăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ"
                   "ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝĂĐƠƯẠẢẤẦẨẪẬẮẰẲẴẶẸẺẼẾỀỂỄỆỈỊỌỎỐỒỔỖỘỚỜỞỠỢỤỦỨỪỬỮỰỲỴỶỸ")
    return any(c in vi_chars for c in text)


def _search_duckduckgo(query: str, max_results: int) -> list[dict]:
    """Tìm kiếm bằng DuckDuckGo Lite với bộ lọc tiếng Việt."""
    url = "https://lite.duckduckgo.com/lite/"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    # kl=vn-vi: filter theo Vietnam, tiếng Việt
    data = {"q": query, "kl": "vn-vi"}
    
    resp = requests.post(url, headers=headers, data=data, timeout=10)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, 'html.parser')
    
    results = []
    first_url = None
    
    trs = soup.find_all('tr')
    for i in range(len(trs) - 1):
        tr = trs[i]
        title_a = tr.find('a', class_='result-link')
        if title_a:
            title = title_a.get_text(strip=True)
            href = title_a.get('href', '')
            
            next_tr = trs[i+1]
            snippet_td = next_tr.find('td', class_='result-snippet')
            snippet = snippet_td.get_text(separator=' ', strip=True) if snippet_td else ""
            
            if len(snippet) < 20:
                continue
            
            # ── Lọc kết quả không phải tiếng Việt ──
            if not _has_vietnamese(title) and not _has_vietnamese(snippet):
                continue
            
            if not first_url and href.startswith('http'):
                first_url = href
                
            results.append({
                "title": title,
                "snippet": snippet[:600]
            })
            if len(results) >= max_results:
                break
                
    # Phần Cào Sâu Trang Web
    if first_url:
        print(f"  🔎 Đang cào chi tiết: {first_url[:60]}...")
        deep = _fetch_page_content(first_url)
        if deep and len(deep) > 50 and _has_vietnamese(deep):
            results.append({
                "title": "[Nội dung chi tiết trang 1]",
                "snippet": deep
            })
            
    return results


def search_web(query: str, max_results: int = None, is_hot_news: bool = False) -> list[dict] | None:
    """Tự động cào data mạng với ưu tiên chất lượng."""
    if max_results is None:
        max_results = WEB_SEARCH_MAX_RESULTS
    
    if not check_internet():
        logger.warning("[WebSearch] Không có kết nối mạng!")
        return None
    
    logger.info(f"[WebSearch] Đang tìm: '{query}'")
    print(f"  🔍 Đang tìm kiếm web: \"{query}\"")
    
    results = []
    
    if is_hot_news:
        # ═══ Tin tức nóng: Ưu tiên Google News RSS ═══
        try:
            print(f"  📰 Dùng Google News RSS (tin tức mới nhất)...")
            results = _search_google_news_rss(query, max_results)
        except Exception as e:
            logger.error(f"[WebSearch] Lỗi Google News RSS: {e}")
        
        # Fallback: Bing nếu RSS trả rỗng
        if not results:
            try:
                results = _search_bing(query, max_results, is_hot_news)
            except Exception as e2:
                logger.error(f"[WebSearch] Lỗi Bing fallback: {e2}")
    else:
        # ═══ Truy vấn thường: DDG (tốt hơn cho tiếng Việt) → Bing fallback ═══
        try:
            results = _search_duckduckgo(query, max_results)
        except Exception as e:
            logger.error(f"[WebSearch] Lỗi DDG: {e}")

        # Fallback Bing nếu DDG không ra kết quả
        if not results:
            try:
                results = _search_bing(query, max_results, is_hot_news)
            except Exception as e2:
                logger.error(f"[WebSearch] Lỗi Bing fallback: {e2}")
            
    # ── Heuristic: Bing trả về toàn từ điển/Wikipedia → không có giá trị → fallback Google News RSS ──
    _JUNK_DOMAINS = ["wiktionary", "từ điển", "tu-dien", "tudien", "hanzii", "hannom", "dict"]
    
    def _looks_like_junk(results_list: list[dict]) -> bool:
        """True nếu kết quả có vẻ là từ điển hoặc không chứa từ khóa chính."""
        if not results_list:
            return True
            
        # 1. Kiểm tra tỉ lệ trang từ điển rác
        junk_count = sum(
            1 for r in results_list
            if any(d in r.get("title", "").lower() for d in _JUNK_DOMAINS)
        )
        if junk_count / len(results_list) > 0.3:
            return True
            
        # 2. Kiểm tra tính liên quan (relevance) của các từ khóa cốt lõi
        specific_subjects = ["thủ tướng", "bí thư", "quốc hội", "xăng", "dầu", "vàng", "tỷ giá", "xổ số", "đặc biệt"]
        query_lo = query.lower()
        matched_subjects = [s for s in specific_subjects if s in query_lo]
        
        if matched_subjects:
            has_relevance = False
            for r in results_list[:3]:
                text_to_check = (r.get("title", "") + " " + r.get("snippet", "")).lower()
                if any(s in text_to_check for s in matched_subjects):
                    has_relevance = True
                    break
            if not has_relevance:
                logger.warning(f"[WebSearch] Kết quả không chứa từ khóa cốt lõi {matched_subjects}, đánh dấu là junk.")
                return True
                
        return False

    if results:
        if _looks_like_junk(results):
            print(f"  ⚠️ Kết quả Bing có vẻ là từ điển, thử lại với Google News RSS...")
            try:
                news_results = _search_google_news_rss(query, max_results)
                if news_results:
                    results = news_results
            except Exception as e_rss:
                logger.warning(f"[WebSearch] Lỗi fallback Google News RSS: {e_rss}")
        print(f"  ✅ Tìm được {len(results)} kết quả (Bing/Google)")
        for i, r in enumerate(results):
            logger.info(f"[WebSearch] [{i+1}] {r['title']}")
        return results
    else:
        print("  ⚠️ Không tìm thấy kết quả nào rõ ràng hoặc bị chặn")
        return None


def format_results_for_llm(results: list[dict]) -> str:
    """Format kết quả cho Ollama tóm tắt."""
    if not results:
        return "Không có thông tin web nào."
    
    formatted = []
    for i, r in enumerate(results, 1):
        formatted.append(f"Kết quả {i}:\nTiêu đề: {r['title']}\nNội dung: {r['snippet']}")
    
    return "\n\n".join(formatted)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("Test Web Search:")
    r = search_web("giá xăng hôm nay")
    if r:
        print(format_results_for_llm(r))
    else:
        print("Lỗi web search!")
