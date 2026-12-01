"""学生端周报图片生成（Pillow）。

输出 1080x1440 PNG，可直接保存/分享；不包含其他同学数据。
"""
from io import BytesIO
from typing import Any, Dict, List

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1080, 1440
MARGIN = 72

BG_TOP = (244, 250, 246)
BG_BOTTOM = (232, 245, 237)
CARD = (255, 255, 255)
TEXT = (26, 43, 34)
TEXT_SECONDARY = (107, 124, 114)
ACCENT = (82, 196, 26)
ACCENT_DARK = (47, 111, 78)
ACCENT_LIGHT = (232, 245, 236)

_FONT_CANDIDATES = [
    (r'C:\Windows\Fonts\msyhbd.ttc', r'C:\Windows\Fonts\msyh.ttc'),
    (r'C:\Windows\Fonts\simhei.ttf', r'C:\Windows\Fonts\simhei.ttf'),
    (r'C:\Windows\Fonts\simsun.ttc', r'C:\Windows\Fonts\simsun.ttc'),
]


def _font(size: int, bold: bool = False):
    for bold_path, regular_path in _FONT_CANDIDATES:
        path = bold_path if bold else regular_path
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _vertical_gradient(width: int, height: int) -> Image.Image:
    image = Image.new('RGB', (width, height), BG_TOP)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(
            int(BG_TOP[channel] + (BG_BOTTOM[channel] - BG_TOP[channel]) * ratio)
            for channel in range(3)
        )
        draw.line([(0, y), (width, y)], fill=color)
    return image


def _rounded_card(draw: ImageDraw.ImageDraw, box, radius=24, fill=CARD):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def _wrap(text: str, font, max_width: int, max_lines: int = 2) -> List[str]:
    lines: List[str] = []
    current = ''
    for char in text:
        candidate = current + char
        if font.getlength(candidate) > max_width and current:
            lines.append(current)
            current = char
            if len(lines) >= max_lines:
                break
        else:
            current = candidate
    if current and len(lines) < max_lines:
        lines.append(current)
    if lines and len(lines) == max_lines:
        last = lines[-1]
        while font.getlength(last + '…') > max_width and len(last) > 1:
            last = last[:-1]
        lines[-1] = last + ('…' if font.getlength(text) > sum(font.getlength(l) for l in lines) else '')
    return lines


def build_weekly_card_png(payload: Dict[str, Any]) -> bytes:
    image = _vertical_gradient(WIDTH, HEIGHT)
    draw = ImageDraw.Draw(image)
    student = payload.get('student') or {}
    stats = payload.get('stats') or {}
    daily: List[Dict[str, Any]] = payload.get('daily') or []

    # 顶部色条
    draw.rectangle([0, 0, WIDTH, 10], fill=ACCENT)

    title_font = _font(58, bold=True)
    subtitle_font = _font(28)
    section_font = _font(32, bold=True)
    number_font = _font(62, bold=True)
    label_font = _font(26)
    small_font = _font(22)

    draw.text((MARGIN, 56), '我的课堂周报', font=title_font, fill=TEXT)
    draw.text(
        (MARGIN, 136),
        f"{student.get('name', '')} · {student.get('classroomName', '')} · {payload.get('range', '')}",
        font=subtitle_font,
        fill=TEXT_SECONDARY,
    )

    # 2x2 指标卡
    cards = [
        ('专注时长', f"{int(stats.get('focusMinutes') or 0)}", '分钟'),
        ('互动次数', f"{int(stats.get('interactions') or 0)}", '次'),
        ('答题正确率', f"{round(float(stats.get('accuracy') or 0))}", '%'),
        ('连续记录', f"{int(stats.get('streakDays') or 0)}", '天'),
    ]
    card_width = (WIDTH - MARGIN * 2 - 28) // 2
    card_height = 168
    for index, (label, value, unit) in enumerate(cards):
        row, column = divmod(index, 2)
        x = MARGIN + column * (card_width + 28)
        y = 216 + row * (card_height + 24)
        _rounded_card(draw, [x, y, x + card_width, y + card_height])
        draw.text((x + 36, y + 28), label, font=label_font, fill=TEXT_SECONDARY)
        draw.text((x + 36, y + 66), value, font=number_font, fill=ACCENT_DARK)
        value_width = number_font.getlength(value)
        draw.text((x + 44 + value_width, y + 100), unit, font=label_font, fill=TEXT_SECONDARY)

    # 近 7 天柱状图
    chart_top = 610
    chart_height = 320
    _rounded_card(draw, [MARGIN, chart_top, WIDTH - MARGIN, chart_top + chart_height + 120])
    draw.text((MARGIN + 36, chart_top + 30), '近 7 天专注时长（分钟）', font=section_font, fill=TEXT)

    area_left = MARGIN + 56
    area_right = WIDTH - MARGIN - 56
    baseline = chart_top + 330
    max_minutes = max([int(item.get('minutes') or 0) for item in daily] + [30])
    bar_width = 78
    gap = (area_right - area_left - bar_width * len(daily)) // max(1, len(daily) - 1) if len(daily) > 1 else 0
    gap = max(18, min(gap, 60))
    peak_index = max(range(len(daily)), key=lambda i: int(daily[i].get('minutes') or 0)) if daily else -1

    for index, item in enumerate(daily):
        minutes = int(item.get('minutes') or 0)
        height = int((baseline - (chart_top + 110)) * minutes / max_minutes) if max_minutes else 0
        x = area_left + index * (bar_width + gap)
        color = ACCENT if index == peak_index and minutes > 0 else ACCENT_LIGHT
        draw.rounded_rectangle(
            [x, baseline - height, x + bar_width, baseline],
            radius=10,
            fill=color,
        )
        value = str(minutes)
        draw.text(
            (x + (bar_width - small_font.getlength(value)) / 2, baseline - height - 34),
            value,
            font=small_font,
            fill=TEXT_SECONDARY,
        )
        label = f"{item.get('weekday', '')}\n{item.get('label', '')}"
        draw.multiline_text(
            (x + (bar_width - small_font.getlength(item.get('label', ''))) / 2, baseline + 14),
            label,
            font=small_font,
            fill=TEXT_SECONDARY,
            align='center',
            spacing=4,
        )

    # 小结
    suggestion_top = chart_top + chart_height + 156
    _rounded_card(draw, [MARGIN, suggestion_top, WIDTH - MARGIN, suggestion_top + 190], fill=ACCENT_LIGHT)
    draw.text((MARGIN + 36, suggestion_top + 28), '本周小结', font=section_font, fill=ACCENT_DARK)
    suggestion_font = _font(28)
    lines = _wrap(str(payload.get('suggestion') or ''), suggestion_font, WIDTH - MARGIN * 2 - 72, max_lines=3)
    for index, line in enumerate(lines):
        draw.text(
            (MARGIN + 36, suggestion_top + 84 + index * 42),
            line,
            font=suggestion_font,
            fill=TEXT,
        )

    # 页脚
    footer_font = _font(22)
    draw.text(
        (MARGIN, HEIGHT - 96),
        '课堂专注度智能分析系统 · 学生端周报',
        font=footer_font,
        fill=TEXT_SECONDARY,
    )
    draw.text(
        (MARGIN, HEIGHT - 62),
        '数据仅用于自我了解，不保存原始图像，同学不可见',
        font=footer_font,
        fill=TEXT_SECONDARY,
    )

    buffer = BytesIO()
    image.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()
