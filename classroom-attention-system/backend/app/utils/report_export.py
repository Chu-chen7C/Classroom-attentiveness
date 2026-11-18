"""课堂优化报告 Excel 导出（含可视化图表）。

生成的 xlsx 可直接用 WPS / Excel 打开，包含：
1. 报告概览页：核心统计 + 专注度分布环形图
2. 学生专注分析页：学生明细 + 平均专注度柱状图 + 专注等级堆叠柱状图
"""
from __future__ import annotations

import re
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import SeriesLabel
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# 专注等级语义配色：高=绿、中=蓝、低=红，与系统分档含义保持一致
LEVEL_COLORS = {
    'high': '00B050',
    'medium': '2E75B6',
    'low': 'FF0000',
}

_HEADER_FILL = PatternFill('solid', fgColor='4472C4')
_HEADER_FONT = Font(bold=True, color='FFFFFF')
_CENTER = Alignment(horizontal='center', vertical='center')
_THIN = Side(style='thin', color='D9D9D9')
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _sanitize_filename_part(name: str) -> str:
    """去除 Windows 文件名非法字符。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]', '_', (name or '').strip())
    cleaned = cleaned.strip('. ')
    return cleaned or '课堂'


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def _style_header_cell(cell) -> None:
    """统一样式表头单元格。"""
    cell.font = _HEADER_FONT
    cell.fill = _HEADER_FILL
    cell.alignment = _CENTER


def _write_overview(
    ws,
    classroom_name: str,
    summary: Optional[Dict[str, Any]],
    start_date: Optional[str],
    end_date: Optional[str],
) -> None:
    """写入报告概览页：标题、元信息、核心统计与饼图数据块。"""
    from datetime import datetime

    ws.merge_cells('A1:B1')
    title = ws['A1']
    title.value = '课堂优化报告'
    title.font = Font(bold=True, size=16)
    title.alignment = Alignment(horizontal='center', vertical='center')

    meta = [
        ('班级名称', classroom_name or ''),
        ('导出时间', datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
        ('时间范围', f"{start_date or '全部'} ~ {end_date or '全部'}"),
    ]
    row = 3
    for label, value in meta:
        ws.cell(row=row, column=1, value=label).font = Font(bold=True)
        ws.cell(row=row, column=2, value=value)
        row += 1

    # 核心统计表
    row = 6
    _style_header_cell(ws.cell(row=row, column=1, value='统计项'))
    _style_header_cell(ws.cell(row=row, column=2, value='数值'))

    s = summary or {}
    stats = [
        ('总记录数', _int(s.get('total_records'))),
        ('平均专注度', round(_num(s.get('avg_score')), 2)),
        ('高专注次数', _int(s.get('high_count'))),
        ('中专注次数', _int(s.get('medium_count'))),
        ('低专注次数', _int(s.get('low_count'))),
    ]
    for i, (label, value) in enumerate(stats, start=1):
        r = row + i
        ws.cell(row=r, column=1, value=label).border = _BORDER
        ws.cell(row=r, column=2, value=value).border = _BORDER

    # 饼图数据块（D/E 列）
    drow = 6
    _style_header_cell(ws.cell(row=drow, column=4, value='专注等级'))
    _style_header_cell(ws.cell(row=drow, column=5, value='次数'))

    levels = [
        ('高专注', _int(s.get('high_count')), 'high'),
        ('中专注', _int(s.get('medium_count')), 'medium'),
        ('低专注', _int(s.get('low_count')), 'low'),
    ]
    for i, (label, value, key) in enumerate(levels, start=1):
        r = drow + i
        c = ws.cell(row=r, column=4, value=label)
        c.fill = PatternFill('solid', fgColor=LEVEL_COLORS[key])
        c.font = Font(color='FFFFFF', bold=True)
        c.alignment = _CENTER
        ws.cell(row=r, column=5, value=value).border = _BORDER

    ws.column_dimensions['A'].width = 16
    ws.column_dimensions['B'].width = 14
    ws.column_dimensions['C'].width = 4
    ws.column_dimensions['D'].width = 12
    ws.column_dimensions['E'].width = 10


def _add_level_pie_chart(ws, summary: Optional[Dict[str, Any]]) -> None:
    """报告概览页：专注度分布环形图。"""
    s = summary or {}
    total = _int(s.get('high_count')) + _int(s.get('medium_count')) + _int(s.get('low_count'))
    if total <= 0:
        return

    pie = PieChart()
    pie.title = '专注度分布'
    pie.style = 10
    data = Reference(ws, min_col=5, max_col=5, min_row=7, max_row=9)
    cats = Reference(ws, min_col=4, max_col=4, min_row=7, max_row=9)
    pie.add_data(data, titles_from_data=False)
    pie.set_categories(cats)
    pie.dataLabels = DataLabelList()
    pie.dataLabels.showPercent = True
    pie.dataLabels.showCatName = True
    pie.width = 14
    pie.height = 9
    ws.add_chart(pie, 'G2')


def _write_student_analysis(ws, students: List[Dict[str, Any]]) -> None:
    """写入学生专注分析页：明细表与图表数据。"""
    headers = [
        '学号', '姓名', '平均专注度', '记录数',
        '高专注次数', '中专注次数', '低专注次数', '高专注率(%)',
    ]
    for col, h in enumerate(headers, start=1):
        _style_header_cell(ws.cell(row=1, column=col, value=h))

    for i, stu in enumerate(students, start=2):
        record_count = _int(stu.get('record_count'))
        high_count = _int(stu.get('high_count'))
        medium_count = _int(stu.get('medium_count'))
        low_count = _int(stu.get('low_count'))
        high_rate = round(high_count * 100.0 / record_count, 1) if record_count > 0 else 0.0

        ws.cell(row=i, column=1, value=stu.get('student_number') or '')
        ws.cell(row=i, column=2, value=stu.get('real_name') or '')
        ws.cell(row=i, column=3, value=round(_num(stu.get('avg_score')), 2))
        ws.cell(row=i, column=4, value=record_count)
        ws.cell(row=i, column=5, value=high_count)
        ws.cell(row=i, column=6, value=medium_count)
        ws.cell(row=i, column=7, value=low_count)
        ws.cell(row=i, column=8, value=high_rate)

    for col, width in zip(range(1, 9), [12, 12, 12, 10, 12, 12, 12, 13]):
        ws.column_dimensions[get_column_letter(col)].width = width

    n = len(students)
    if n == 0:
        return

    _add_student_avg_bar_chart(ws, n)
    _add_student_level_stacked_chart(ws, n)


def _add_student_avg_bar_chart(ws, n: int) -> None:
    """学生平均专注度横向柱状图（按分数降序，便于对比个体）。"""
    chart = BarChart()
    chart.type = 'bar'
    chart.style = 10
    chart.title = '学生平均专注度'
    chart.x_axis.title = '平均专注度'
    chart.y_axis.title = '学生'

    data = Reference(ws, min_col=3, max_col=3, min_row=1, max_row=n + 1)
    cats = Reference(ws, min_col=2, max_col=2, min_row=2, max_row=n + 1)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(cats)
    chart.dataLabels = DataLabelList()
    chart.dataLabels.showVal = True
    chart.width = 15
    chart.height = max(8, min(26, n * 0.5))
    ws.add_chart(chart, 'J2')


def _add_student_level_stacked_chart(ws, n: int) -> None:
    """学生专注等级堆叠柱状图（高/中/低次数占比，便于定位需要关注的学生）。"""
    chart = BarChart()
    chart.type = 'col'
    chart.grouping = 'stacked'
    chart.overlap = 100
    chart.style = 10
    chart.title = '学生专注等级分布'
    chart.x_axis.title = '学生'
    chart.y_axis.title = '次数'

    cats = Reference(ws, min_col=2, max_col=2, min_row=2, max_row=n + 1)
    series_meta = [
        (5, '高专注', 'high'),
        (6, '中专注', 'medium'),
        (7, '低专注', 'low'),
    ]
    for col, name, key in series_meta:
        data = Reference(ws, min_col=col, max_col=col, min_row=1, max_row=n + 1)
        chart.add_data(data, titles_from_data=True)
        ser = chart.series[-1]
        ser.tx = SeriesLabel(v=name)
        ser.graphicalProperties.solidFill = LEVEL_COLORS[key]

    chart.set_categories(cats)
    chart.width = 15
    chart.height = 9
    anchor_row = max(30, n + 14)
    ws.add_chart(chart, f'J{anchor_row}')


def build_classroom_report_xlsx(
    classroom_name: str,
    summary: Optional[Dict[str, Any]],
    students: List[Dict[str, Any]],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Tuple[bytes, str]:
    """生成课堂优化报告 xlsx 内容与下载文件名。"""
    from datetime import datetime

    wb = Workbook()
    ws = wb.active
    ws.title = '报告概览'
    _write_overview(ws, classroom_name, summary, start_date, end_date)
    _add_level_pie_chart(ws, summary)

    ws2 = wb.create_sheet('学生专注分析')
    _write_student_analysis(ws2, students)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    safe_name = _sanitize_filename_part(classroom_name)
    filename = f"课堂优化报告_{safe_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return buf.getvalue(), filename
