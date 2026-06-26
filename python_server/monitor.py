#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📊 monitor.py — Bảng hiệu suất thời gian thực của Bông Smart Home
Chạy trong terminal thứ 2 trên Raspberry Pi song song với app.py

    python monitor.py

Cập nhật mỗi 2 giây. Ctrl+C để thoát.
"""
import json
import os
import time
import datetime

METRICS_FILE = '/tmp/bong_metrics.json'
REFRESH_RATE  = 2   # giây

# ── ANSI Colors ─────────────────────────────────────────────────────────────
R  = '\033[0m'      # Reset
B  = '\033[1m'      # Bold
DIM= '\033[2m'      # Dim
CY = '\033[36m'     # Cyan
GR = '\033[32m'     # Green
YL = '\033[33m'     # Yellow
RD = '\033[31m'     # Red
BL = '\033[34m'     # Blue
MG = '\033[35m'     # Magenta
WH = '\033[97m'     # White
BG_HEADER = '\033[44m'   # Blue background


def read_ram_realtime():
    """Đọc RAM và Swap thực tế từ /proc/meminfo (luôn cập nhật)."""
    try:
        with open('/proc/meminfo') as f:
            content = f.read()
        import re
        def gi(pat): return int(re.search(pat, content).group(1)) // 1024
        total = gi(r'MemTotal:\s+(\d+)')
        avail = gi(r'MemAvailable:\s+(\d+)')
        free  = gi(r'MemFree:\s+(\d+)')
        used  = total - avail
        pct   = used / total * 100 if total else 0
        swap_total = gi(r'SwapTotal:\s+(\d+)')
        swap_free  = gi(r'SwapFree:\s+(\d+)')
        swap_used  = swap_total - swap_free
        swap_pct   = swap_used / swap_total * 100 if swap_total else 0
        return total, used, avail, free, round(pct, 1), swap_total, swap_used, round(swap_pct, 1)
    except Exception:
        return 0, 0, 0, 0, 0, 0, 0, 0


def read_cpu_temp():
    """Đọc nhiệt độ CPU Pi."""
    try:
        with open('/sys/class/thermal/thermal_zone0/temp') as f:
            return round(int(f.read()) / 1000, 1)
    except Exception:
        return None


def read_metrics():
    """Đọc file metrics JSON từ app.py."""
    try:
        if os.path.exists(METRICS_FILE):
            mtime = os.path.getmtime(METRICS_FILE)
            with open(METRICS_FILE, encoding='utf-8') as f:
                data = json.load(f)
            data['_mtime'] = mtime
            return data
    except Exception:
        pass
    return {}


def bar(percent, width=24):
    """Vẽ thanh tiến trình có màu theo ngưỡng."""
    filled = int(width * percent / 100)
    filled = min(filled, width)
    empty  = width - filled
    if percent < 60:
        color = GR
    elif percent < 80:
        color = YL
    else:
        color = RD
    return f"{color}{'█' * filled}{DIM}{'░' * empty}{R}"


def format_time_ago(mtime):
    """Tính thời gian từ lần cập nhật cuối."""
    if not mtime:
        return "N/A"
    ago = time.time() - mtime
    if ago < 5:
        return f"{GR}vừa xong{R}"
    elif ago < 60:
        return f"{YL}{ago:.0f}s trước{R}"
    else:
        return f"{RD}{ago/60:.0f}m trước{R}"


def tps_color(tps):
    """Màu cho token/s."""
    if tps >= 10:
        return f"{GR}{tps:.1f}{R}"
    elif tps >= 5:
        return f"{YL}{tps:.1f}{R}"
    elif tps > 0:
        return f"{RD}{tps:.1f}{R}"
    return f"{DIM}—{R}"


def resp_color(t):
    """Màu cho thời gian phản hồi."""
    if t < 5:
        return f"{GR}{t:.2f}s{R}"
    elif t < 10:
        return f"{YL}{t:.2f}s{R}"
    elif t > 0:
        return f"{RD}{t:.2f}s{R}"
    return f"{DIM}—{R}"


W = 55  # chiều rộng bảng


def line(content='', width=W):
    """Dòng có khung."""
    pad = width - 2 - len_visible(content)
    return f"│ {content}{' ' * max(0, pad)} │"


def len_visible(s):
    """Độ dài chuỗi không tính mã ANSI."""
    import re
    return len(re.sub(r'\033\[[0-9;]*m', '', s))


def header(text, width=W):
    inner = width - 2
    pad_l = (inner - len(text)) // 2
    pad_r = inner - len(text) - pad_l
    return f"│{BG_HEADER}{B}{' ' * pad_l}{text}{' ' * pad_r}{R}│"


def separator(width=W):
    return f"├{'─' * (width - 2)}┤"


def top_border(width=W):
    return f"┌{'─' * (width - 2)}┐"


def bot_border(width=W):
    return f"└{'─' * (width - 2)}┘"


def main():
    os.system('clear')
    print('\033[?25l', end='', flush=True)  # Ẩn con trỏ

    try:
        while True:
            metrics = read_metrics()
            ram_total, ram_used, ram_avail, ram_free, ram_pct, swap_total, swap_used, swap_pct = read_ram_realtime()
            cpu_temp = read_cpu_temp()
            now_str  = datetime.datetime.now().strftime('%H:%M:%S')
            mtime    = metrics.get('_mtime')

            lines = []
            lines.append(top_border())
            lines.append(header(f"📊  BÔNG SMART HOME - PERFORMANCE MONITOR"))
            lines.append(line(f"{DIM}Cập nhật: {now_str}  |  Dữ liệu: {format_time_ago(mtime)}{R}"))
            lines.append(separator())

            # ── RAM ──────────────────────────────────────────────────────
            lines.append(line(f"{B}{CY}🔧 BỘ NHỚ RAM{R}"))
            ram_bar = bar(ram_pct)
            lines.append(line(f"  {ram_bar} {YL}{ram_pct:.0f}%{R}"))
            lines.append(line(f"  Đang dùng : {B}{WH}{ram_used} MB{R} / {ram_total} MB"))
            lines.append(line(f"  Khả dụng  : {GR}{ram_avail} MB{R}  |  Free: {ram_free} MB"))
            # Swap
            if swap_total > 0:
                swap_bar = bar(swap_pct, width=14)
                swap_color = GR if swap_pct < 30 else (YL if swap_pct < 70 else RD)
                lines.append(line(f"  Swap      : {swap_bar} {swap_color}{swap_used}/{swap_total} MB ({swap_pct:.0f}%){R}"))
            if cpu_temp is not None:
                temp_color = GR if cpu_temp < 60 else (YL if cpu_temp < 75 else RD)
                lines.append(line(f"  Nhiệt độ  : {temp_color}{cpu_temp}°C{R}"))
            lines.append(separator())

            # ── Last Command ────────────────────────────────────────────
            lines.append(line(f"{B}{CY}⚡ LỆNH VỪA RỒI{R}"))
            if metrics and metrics.get('last_command'):
                cmd = metrics.get('last_command', '')
                if len(cmd) > 42: cmd = cmd[:39] + '...'
                src = metrics.get('source', '')
                # Source badge
                _src_labels = {'datetime': f'{GR}[Giờ/ngày]{R}', 'math': f'{GR}[Toán]{R}',
                               'memory': f'{GR}[Nhớ]{R}', 'translation': f'{CY}[Dịch]{R}',
                               'assistant_info': f'{GR}[Thông tin]{R}', 'province': f'{GR}[Tỉnh]{R}',
                               'device_status': f'{GR}[Thiết bị]{R}', 'story': f'{GR}[Chuyện]{R}',
                               'stop_music': f'{GR}[Nhạc]{R}', 'trans_reject': f'{YL}[Từ chối]{R}',
                               'garbage': f'{DIM}[Loại bỏ]{R}', 'ollama': f'{MG}[Ollama]{R}'}
                src_badge = _src_labels.get(src, f'{DIM}[{src}]{R}') if src else ''
                lines.append(line(f"  📝 Lệnh    : {WH}{cmd}{R}  {src_badge}"))
                lines.append(line(f"  ⏱  Phản hồi: {resp_color(metrics.get('response_time_s', 0))}"))
                lines.append(line(f"  👾 RAM khi đó: {metrics.get('ram_used_mb', 0)}/{metrics.get('ram_total_mb', 0)} MB ({metrics.get('ram_pct', 0):.0f}%)"))
                # Ollama metrics: chỉ hiện khi đây là lệnh ollama
                if src == 'ollama' or metrics.get('ollama_total_s', 0) > 0:
                    lines.append(line(f"  🧠 Ollama  : {YL}{metrics.get('ollama_total_s', 0):.2f}s{R}  "
                                      f"(prompt {metrics.get('prompt_eval_s', 0):.2f}s + gen {metrics.get('gen_s', 0):.2f}s)"))
                    p_tps = metrics.get('p_tps', 0)
                    g_tps = metrics.get('g_tps', 0)
                    lines.append(line(f"  📊 Token/s : prompt {tps_color(p_tps)} | gen {tps_color(g_tps)}"))
                    lines.append(line(f"  🔢 Tokens  : {metrics.get('p_eval_count', 0)} prompt + "
                                      f"{metrics.get('eval_count', 0)} gen "
                                      f"({MG}{metrics.get('overall_tps', 0):.1f} avg t/s{R})"))
                lines.append(line(f"  🕒 Lúc     : {DIM}{metrics.get('timestamp', '')}{R}"))
            else:
                lines.append(line(f"  {DIM}(Chưa có dữ liệu — hãy nói lệnh gì đó cho Bông){R}"))
            lines.append(separator())

            # ── History ────────────────────────────────────────────────────
            history = metrics.get('history', [])
            lines.append(line(f"{B}{CY}📜 LỊCH SỬ (10 lệnh gần nhất){R}"))
            if history:
                for i, h in enumerate(reversed(history[-10:]), 1):
                    cmd_s = h.get('command', '')[:26]
                    rt    = h.get('response_time_s', 0)
                    gt    = h.get('g_tps', 0)
                    ram_h = h.get('ram_used_mb', 0)
                    t     = h.get('time', '')
                    src_s = h.get('source', '')[:8]
                    gt_str = tps_color(gt) + 't/s' if gt > 0 else f'{DIM}fast{R}'
                    lines.append(line(
                        f"  {DIM}{i:2d}.{R} [{DIM}{t}{R}] {WH}{cmd_s:<26}{R} "
                        f"{resp_color(rt)} {gt_str} {DIM}{ram_h}MB{R}"
                    ))
            else:
                lines.append(line(f"  {DIM}(Chưa có lịch sử){R}"))
            lines.append(bot_border())

            lines.append(f"\n{DIM}  [Tự cập nhật mỗi {REFRESH_RATE}s | Ctrl+C để thoát]{R}")

            # Render lên terminal
            print('\033[H', end='', flush=True)  # Về đầu trang
            output = '\n'.join(lines)
            try:
                print(output, flush=True)
            except UnicodeEncodeError:
                print(output.encode('utf-8', errors='replace').decode('ascii', errors='replace'), flush=True)

            time.sleep(REFRESH_RATE)

    except KeyboardInterrupt:
        print('\033[?25h', end='')  # Hiện lại con trỏ
        os.system('clear')
        print(f"\n{GR}✅ Đã thoát monitor.{R}\n")


if __name__ == '__main__':
    main()
