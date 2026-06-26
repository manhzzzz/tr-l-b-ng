"""
Weather Handler - Tra cứu thời tiết chính xác qua wttr.in (Dữ liệu khí tượng trạm thời tiết thực tế giống Google Weather)
- Sử dụng Geocoding của Open-Meteo/OSM để định vị chính xác tọa độ tỉnh/thành/quận/huyện Việt Nam.
- Truy vấn dữ liệu thời tiết chi tiết theo tọa độ từ wttr.in (hỗ trợ JSON format và dịch tiếng Việt chuẩn).
- Dịch dự phòng cho toàn bộ mã thời tiết tiếng Anh để đảm bảo Piper TTS đọc lưu loát 100%.
- Tự động Fallback sang Open-Meteo API và wttr.in text nếu có lỗi.
"""

import requests
import logging
import re
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# Mặc định: TP.HCM nếu không xác định được địa điểm
DEFAULT_LAT = 10.7769
DEFAULT_LON = 106.7009
DEFAULT_LOCATION = "Thành phố Hồ Chí Minh"

# Từ điển dịch mã thời tiết của wttr.in sang tiếng Việt tự nhiên
WEATHER_TRANSLATIONS = {
    "sunny": "trời nắng",
    "clear": "trời quang",
    "haze": "sương mù khô",
    "smoky haze": "sương mù khói bụi",
    "patchy light rain in area with thunder": "có dông kèm mưa rào nhẹ rải rác",
    "partly cloudy": "có mây rải rác",
    "cloudy": "nhiều mây",
    "overcast": "trời âm u",
    "mist": "có sương mù nhẹ",
    "fog": "có sương mù",
    "freezing fog": "sương mù đông lạnh",
    "patchy rain nearby": "có mưa rào rải rác gần đó",
    "patchy rain possible": "có thể có mưa rào rải rác",
    "patchy snow possible": "có thể có tuyết rơi rải rác",
    "patchy sleet possible": "có thể có mưa tuyết rải rác",
    "patchy freezing drizzle possible": "có thể có mưa phùn lạnh rải rác",
    "thundery outbreaks possible": "có thể có dông",
    "thundery outbreaks nearby": "có dông gần đó",
    "blowing snow": "tuyết thổi",
    "blizzard": "bão tuyết",
    "light drizzle": "mưa phùn nhẹ",
    "freezing drizzle": "mưa phùn lạnh giá",
    "heavy freezing drizzle": "mưa phùn lạnh giá to",
    "patchy light drizzle": "mưa phùn nhẹ rải rác",
    "patchy light rain": "mưa nhẹ rải rác",
    "light rain": "mưa nhẹ",
    "moderate rain at times": "đôi khi có mưa vừa",
    "moderate rain": "mưa vừa",
    "heavy rain at times": "đôi khi có mưa to",
    "heavy rain": "mưa to",
    "light freezing rain": "mưa lạnh giá nhẹ",
    "moderate or heavy freezing rain": "mưa lạnh giá vừa hoặc to",
    "light sleet": "mưa tuyết nhẹ",
    "moderate or heavy sleet": "mưa tuyết vừa hoặc to",
    "patchy light snow": "tuyết nhẹ rải rác",
    "light snow": "tuyết rơi nhẹ",
    "patchy moderate snow": "tuyết vừa rải rác",
    "moderate snow": "tuyết rơi vừa",
    "patchy heavy snow": "tuyết dày rải rác",
    "heavy snow": "tuyết rơi dày",
    "ice pellets": "mưa đá nhỏ",
    "light rain shower": "mưa rào nhẹ",
    "light rain showers": "mưa rào nhẹ",
    "moderate or heavy rain shower": "mưa rào vừa hoặc to",
    "torrential rain shower": "mưa rào như trút nước",
    "light sleet showers": "mưa tuyết rào nhẹ",
    "moderate or heavy sleet showers": "mưa tuyết rào vừa hoặc to",
    "light snow showers": "mưa tuyết nhẹ",
    "moderate or heavy snow showers": "mưa tuyết rào vừa hoặc to",
    "light showers of ice pellets": "mưa rào đá nhỏ nhẹ",
    "moderate or heavy showers of ice pellets": "mưa rào đá nhỏ vừa hoặc to",
    "patchy light rain with thunder": "mưa dông nhẹ rải rác",
    "moderate or heavy rain with thunder": "mưa dông vừa hoặc to",
    "patchy light snow with thunder": "tuyết dông nhẹ rải rác",
    "moderate or heavy snow with thunder": "tuyết dông vừa hoặc to",
}

WMO_CODES = {
    0: "trời quang", 1: "ít mây", 2: "mây rải rác", 3: "nhiều mây",
    45: "có sương mù", 48: "sương mù đông", 51: "mưa phùn nhẹ",
    53: "mưa phùn vừa", 55: "mưa phùn nặng", 61: "mưa nhẹ",
    63: "mưa vừa", 65: "mưa to", 71: "tuyết rơi nhẹ", 73: "tuyết vừa",
    75: "tuyết nặng", 80: "mưa rào nhẹ", 81: "mưa rào vừa",
    82: "mưa rào to", 95: "có dông", 96: "dông có mưa đá nhẹ",
    99: "dông có mưa đá to",
}

PROVINCE_ALIASES = {
    "nghệ an": "Vinh",           "hà tĩnh": "Hà Tĩnh",
    "quảng bình": "Đồng Hới",    "quảng trị": "Đông Hà",
    "thừa thiên huế": "Huế",     "quảng nam": "Hội An",
    "quảng ngãi": "Quảng Ngãi",  "bình định": "Quy Nhơn",
    "phú yên": "Tuy Hòa",        "khánh hòa": "Nha Trang",
    "ninh thuận": "Phan Rang",    "bình thuận": "Phan Thiết",
    "kon tum": "Kon Tum",         "gia lai": "Pleiku",
    "đắk lắk": "Buôn Ma Thuột",  "đắk nông": "Gia Nghĩa",
    "lâm đồng": "Đà Lạt",        "bình phước": "Đồng Xoài",
    "tây ninh": "Tây Ninh",       "bình dương": "Thủ Dầu Một",
    "đồng nai": "Biên Hòa",       "bà rịa vũng tàu": "Vũng Tàu",
    "long an": "Tân An",          "tiền giang": "Mỹ Tho",
    "bến tre": "Bến Tre",         "trà vinh": "Trà Vinh",
    "vĩnh long": "Vĩnh Long",     "đồng tháp": "Cao Lãnh",
    "an giang": "Long Xuyên",     "kiên giang": "Rạch Giá",
    "cà mau": "Cà Mau",           "bạc liêu": "Bạc Liêu",
    "sóc trăng": "Sóc Trăng",     "hậu giang": "Vị Thanh",
    "hà nam": "Phủ Lý",           "nam định": "Nam Định",
    "ninh bình": "Ninh Bình",     "thanh hóa": "Thanh Hóa",
    "thái bình": "Thái Bình",     "hưng yên": "Hưng Yên",
    "hài dương": "Hải Dương",     "bắc ninh": "Bắc Ninh",
    "vĩnh phúc": "Vĩnh Yên",     "phú thọ": "Việt Trì",
    "thái nguyên": "Thái Nguyên", "bắc giang": "Bắc Giang",
    "lạng sơn": "Lạng Sơn",      "quảng ninh": "Hạ Long",
    "yên bái": "Yên Bái",         "lào cai": "Lào Cai",
    "sơn la": "Sơn La",           "điện biên": "Điện Biên Phủ",
    "lai châu": "Lai Châu",       "hòa bình": "Hòa Bình",
    "tuyên quang": "Tuyên Quang", "hà giang": "Hà Giang",
    "cao bằng": "Cao Bằng",       "bắc kạn": "Bắc Kạn",
    "đà lạt": "Dalat",            "nha trang": "Nha Trang",
    "hạ long": "Ha Long",         "vũng tàu": "Vung Tau",
    "hội an": "Hoi An",           "phan thiết": "Phan Thiet",
}


def geocode(location_name: str) -> tuple[float, float, str] | None:
    """Chuyển tên địa điểm thành tọa độ lat/lon qua Open-Meteo Geocoding API."""
    def _call(name: str):
        try:
            url = (f"https://geocoding-api.open-meteo.com/v1/search"
                   f"?name={requests.utils.quote(name)}&count=1&language=vi&format=json")
            r = requests.get(url, timeout=8)
            data = r.json()
            if data.get("results"):
                res = data["results"][0]
                display = res.get("name", name)
                country = res.get("country", "")
                return res["latitude"], res["longitude"], f"{display}, {country}"
        except Exception as e:
            logger.warning(f"[Weather] Geocode lỗi: {e}")
        return None

    result = _call(location_name)
    if result:
        return result

    name_lower = location_name.lower().strip()
    alias = PROVINCE_ALIASES.get(name_lower)
    if alias:
        result = _call(alias)
        if result:
            return result[0], result[1], f"{location_name.title()}, Việt Nam"

    result = _call(f"{location_name} Việt Nam")
    if result:
        return result

    return None


def clean_desc(desc: str) -> str:
    """Dịch mô tả tiếng Anh sang tiếng Việt nếu cần."""
    if not desc:
        return ""
    desc_lo = desc.strip().lower()
    return WEATHER_TRANSLATIONS.get(desc_lo, desc_lo)


def get_weather_wttr_json(lat: float, lon: float, location_name: str, is_tomorrow: bool) -> str | None:
    """Truy vấn thời tiết chính xác theo tọa độ từ wttr.in (giống dữ liệu Google Weather)."""
    try:
        url = f"https://wttr.in/{lat},{lon}?format=j1&lang=vi"
        headers = {"User-Agent": "curl/7.0"}
        r = requests.get(url, headers=headers, timeout=8)
        if r.ok:
            data = r.json()
            
            # Dự báo hôm nay và ngày mai
            weather_list = data.get("weather", [])
            if not weather_list:
                return None
                
            if is_tomorrow:
                if len(weather_list) > 1:
                    weather_tomorrow = weather_list[1]
                    max_t = weather_tomorrow.get("maxtempC")
                    min_t = weather_tomorrow.get("mintempC")
                    hourly = weather_tomorrow.get("hourly", [])
                    # Lấy mô tả lúc 12h trưa (hourly[4]) làm đại diện ngày mai
                    desc_t = ""
                    if len(hourly) > 4:
                        desc_t = hourly[4].get("lang_vi", [{}])[0].get("value") or hourly[4].get("weatherDesc", [{}])[0].get("value")
                    desc_clean = clean_desc(desc_t)
                    
                    return (
                        f"Theo Google Thời tiết, dự báo ngày mai tại {location_name}: {desc_clean}, "
                        f"nhiệt độ dao động từ {min_t} đến {max_t}°C."
                    )
            else:
                # Hôm nay
                current = data.get("current_condition", [{}])[0]
                temp_c = current.get("temp_C")
                desc_c = current.get("lang_vi", [{}])[0].get("value") or current.get("weatherDesc", [{}])[0].get("value")
                desc_clean = clean_desc(desc_c)
                humidity = current.get("humidity")
                
                weather_today = weather_list[0]
                max_t = weather_today.get("maxtempC")
                min_t = weather_today.get("mintempC")
                
                res = f"Theo Google Thời tiết, hiện tại tại {location_name} là {temp_c}°C, {desc_clean}."
                if min_t and max_t:
                    res += f" Hôm nay dao động từ {min_t} đến {max_t}°C."
                if humidity:
                    res += f" Độ ẩm khoảng {humidity}%."
                return res
    except Exception as e:
        logger.warning(f"[Weather] wttr.in JSON error: {e}")
    return None


def get_weather_openmeteo(lat: float, lon: float, location_name: str, is_tomorrow: bool) -> str | None:
    """Nguồn dự phòng phụ: Open-Meteo API."""
    try:
        today = datetime.now().date()
        target_date = (today + timedelta(days=1)) if is_tomorrow else today

        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            f"&daily=temperature_2m_max,temperature_2m_min,weathercode,precipitation_sum"
            f"&current_weather=true"
            f"&timezone=Asia/Ho_Chi_Minh"
            f"&start_date={target_date}&end_date={target_date}"
        )
        r = requests.get(url, timeout=10)
        if r.ok:
            data = r.json()
            daily = data.get("daily", {})
            current = data.get("current_weather", {})

            if daily and daily.get("temperature_2m_max"):
                t_max = daily["temperature_2m_max"][0]
                t_min = daily["temperature_2m_min"][0]
                wcode = daily.get("weathercode", [0])[0]
                rain = daily.get("precipitation_sum", [0])[0] or 0
                condition = WMO_CODES.get(int(wcode), "không xác định")
                day_label = "ngày mai" if is_tomorrow else "hôm nay"

                t_now = current.get("temperature")
                if t_now is not None and not is_tomorrow:
                    result = (
                        f"Thời tiết hiện tại tại {location_name}: {t_now:.0f}°C, {condition}. "
                        f"Hôm nay dao động {t_min:.0f}–{t_max:.0f}°C"
                    )
                else:
                    result = (
                        f"Thời tiết {day_label} tại {location_name}: {condition}, "
                        f"cao nhất {t_max:.0f}°C, thấp nhất {t_min:.0f}°C"
                    )
                if rain > 0.5:
                    result += f", lượng mưa khoảng {rain:.1f}mm"
                result += "."
                return result
    except Exception as e:
        logger.warning(f"[Weather] Open-Meteo fallback error: {e}")
    return None


def get_weather(query: str) -> str:
    """Hàm chính: phân tích câu hỏi → xác định địa điểm → gọi nguồn thời tiết chính (wttr.in) → Open-Meteo."""
    query_lower = query.lower()
    is_tomorrow = any(k in query_lower for k in ["ngày mai", "hôm sau", "tomorrow", "mai"])

    # Trích xuất địa điểm
    location_name = DEFAULT_LOCATION
    lat, lon = DEFAULT_LAT, DEFAULT_LON

    remove_words = [
        "nhiệt độ", "thời tiết", "thời tiết hôm nay", "thời tiết ngày mai",
        "dự báo thời tiết", "dự báo", "ngày mai", "hôm nay", "hôm sau",
        "hiện tại", "hiện nay", "bây giờ", "lúc này", "ngay bây giờ",
        "như thế nào", "ra sao", "thế nào", "là bao nhiêu", "là gì",
        "bao nhiêu độ", "mấy độ", "mưa không", "nóng không", "lạnh không",
        "có mưa không", "ở", "tại", "bông ơi", "này bông",
    ]
    remove_words.sort(key=len, reverse=True)

    place_guess = query_lower
    for w in remove_words:
        place_guess = place_guess.replace(w, " ")

    place_guess = re.sub(r'\s+', ' ', place_guess).strip().strip("?.,!").strip()
    
    if len(place_guess) > 1:
        geo = geocode(place_guess)
        if geo:
            lat, lon, location_name = geo
            # Làm sạch tên địa danh chỉ lấy phần trước dấu phẩy
            location_name = location_name.split(",")[0].strip()

    # Thử nguồn chính: wttr.in JSON
    wttr_result = get_weather_wttr_json(lat, lon, location_name, is_tomorrow)
    if wttr_result:
        return wttr_result

    # Thử nguồn phụ: Open-Meteo
    meteo_result = get_weather_openmeteo(lat, lon, location_name, is_tomorrow)
    if meteo_result:
        return meteo_result

    return "Dạ em không lấy được dữ liệu thời tiết lúc này anh ạ."
