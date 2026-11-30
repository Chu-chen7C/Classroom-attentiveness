"""课后报告 Excel 生成（课程维度）。

输入为路由层准备好的数据字典，输出 (bytes, filename)。
表结构：
1. 课程概览：课程/时间/班级信息 + 核心指标 + 低专注时段 + 数据说明
2. 学生专注明细：逐学生平均分/等级/时长构成/主要状态 + 平均分柱状图
3. 课堂互动：互动场次、学生互动得分、题目正确率
"""
from __future__ import annotations

from io import BytesIO
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

_HEADER_FILL = PatternFill('solid', fgColor='2F5597')
_HEADER_FONT = Font(bold=True, color='FFFFFF')
_TITLE_FONT = Font(bold=True, size=16, color='1F3864')
_SUB_FONT = Font(size=10, color='666666')
_CENTER = Alignment(horizontal='center', vertical='center')
_WRAP = Alignment(vertical='center', wrap_text=True)
_THIN = Side(style='thin', color='D9D9D9')
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)

_LEVEL_TEXT = {'high': '高', 'medium': '中', 'low': '低', 'none': '未采集'}
_LEVEL_FILL = {
    'high': PatternFill('solid', fgColor='E2EFDA'),
    'medium': PatternFill('solid', fgColor='FFF2CC'),
    'low': PatternFill('solid', fgColor='FCE4E4'),
    'none': PatternFill('solid', fgColor='F2F2F2'),
}


def _style_header(cell) -> None:
    cell.fill = _HEADER_FILL
    cell.font = _HEADER_FONT
    cell.alignment = _CENTER
    cell.border = _BORDER


def _write_title(ws, row: int, title: str, subtitle: str) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=8)
    cell = ws.cell(row=row, column=1, value=title)
    cell.font = _TITLE_FONT
    cell.alignment = Alignment(horizontal='left', vertical='center')
    ws.row_dimensions[row].height = 28

    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=8)
    sub = ws.cell(row=row, column=1, value=subtitle)
    sub.font = _SUB_FONT
    sub.alignment = Alignment(horizontal='left', vertical='center')
    return row + 2


def _write_kv(ws, row: int, pairs: List[tuple], label_width: int = 14) -> int:
    for index in range(0, len(pairs), 2):
        left = pairs[index]
        ws.cell(row=row, column=1, value=left[0]).font = Font(bold=True)
        ws.cell(row=row, column=2, value=left[1]).alignment = _CENTER
        if index + 1 < len(pairs):
            right = pairs[index + 1]
            ws.cell(row=row, column=4, value=right[0]).font = Font(bold=True)
            ws.cell(row=row, column=5, value=right[1]).alignment = _CENTER
        row += 1
    return row


def _write_table(ws, start_row: int, headers: List[str], rows: List[List[Any]]) -> int:
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=start_row, column=col, value=header)
        _style_header(cell)
    ws.row_dimensions[start_row].height = 22

    row_index = start_row + 1
    for row in rows:
        for col, value in enumerate(row, 1):
            cell = ws.cell(row=row_index, column=col, value=value)
            cell.border = _BORDER
            cell.alignment = _CENTER if col > 3 else _WRAP
        row_index += 1
    return row_index


def _autosize(ws, widths: List[int]) -> None:
    for index, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(index)].width = width


def _overview_sheet(wb: Workbook, data: Dict[str, Any]) -> None:
    ws = wb.active
    ws.title = '课程概览'
    course = data.get('course') or {}
    window = data.get('window') or {}
    summary = data.get('summary') or {}

    subtitle = (
        f"{course.get('classroomName', '')} · {window.get('date', '')} "
        f"{window.get('startTime', '')}-{window.get('endTime', '')}"
    )
    row = _write_title(ws, 1, '课堂专注度课后报告', subtitle)

    row = _write_kv(ws, row, [
        ('课程名称', course.get('courseName', '')),
        ('日期', window.get('date', '')),
        ('星期', course.get('weekdayLabel', '')),
        ('节次', course.get('sectionLabel', '')),
        ('上课时间', f"{window.get('startTime', '')}-{window.get('endTime', '')}"),
        ('班级', course.get('classroomName', '')),
        ('授课教师', course.get('lecturer') or '—'),
        ('上课地点', course.get('location') or '—'),
    ])
    row += 1

    kpi_pairs = [
        ('班级人数', summary.get('students', 0)),
        ('采集到数据人数', summary.get('recordedStudents', 0)),
        ('平均专注度', summary.get('avgScore') if summary.get('avgScore') is not None else '—'),
        ('高专注占比', f"{summary.get('highRate', 0)}%"),
        ('采样帧数', summary.get('samples', 0)),
        ('采集覆盖', f"{summary.get('coveredMinutes', 0)}/{summary.get('totalMinutes', 0)} 分钟"),
    ]
    for label, value in kpi_pairs:
        ws.cell(row=row, column=1, value=label).font = Font(bold=True)
        ws.cell(row=row, column=2, value=value).alignment = _CENTER
        row += 1

    row += 1
    ws.cell(row=row, column=1, value='需关注的时段').font = Font(bold=True, size=12)
    row += 1
    segments = data.get('lowSegments') or []
    if segments:
        headers = ['时间段', '时长（分钟）', '该段平均分']
        for col, header in enumerate(headers, 1):
            _style_header(ws.cell(row=row, column=col, value=header))
        row += 1
        for segment in segments:
            ws.cell(row=row, column=1, value=f"{segment['start']}-{segment['end']}").alignment = _CENTER
            ws.cell(row=row, column=2, value=segment['minutes']).alignment = _CENTER
            ws.cell(row=row, column=3, value=segment.get('avgScore')).alignment = _CENTER
            row += 1
    else:
        ws.cell(row=row, column=1, value='本时段未出现连续低专注（≥3 分钟）')
        row += 1

    row += 1
    ws.cell(row=row, column=1, value='数据说明').font = Font(bold=True, size=12)
    row += 1
    note = (
        f"本报告基于 {window.get('date', '')} {window.get('startTime', '')}-{window.get('endTime', '')} "
        f"的课堂采集数据生成；未采集到人脸的时段不计入专注度统计，也不计为低专注。"
        "系统仅提取人脸特征与姿态，不保存原始图像。报告生成时间："
        f"{data.get('generatedAt', '')}。"
    )
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=8)
    note_cell = ws.cell(row=row, column=1, value=note)
    note_cell.alignment = _WRAP
    ws.row_dimensions[row].height = 46

    _autosize(ws, [18, 26, 12, 14, 18, 14, 14, 14])


def _student_sheet(wb: Workbook, data: Dict[str, Any]) -> None:
    ws = wb.create_sheet('学生专注明细')
    row = _write_title(ws, 1, '学生专注明细', '按平均专注度排序；未采集学生排在最后')

    students = data.get('students') or []
    headers = [
        '排名', '学号', '姓名', '平均专注度', '等级',
        '高（分钟）', '中（分钟）', '低（分钟）', '高专注率', '主要状态', '采样数', '最近记录',
    ]
    for col, header in enumerate(headers, 1):
        _style_header(ws.cell(row=row, column=col, value=header))
    ws.row_dimensions[row].height = 22

    first_data_row = row + 1
    for index, student in enumerate(students, 1):
        row += 1
        level = student.get('level', 'none')
        values = [
            '' if student.get('samples', 0) == 0 else index,
            student.get('studentNumber', ''),
            student.get('name', ''),
            student.get('avgScore') if student.get('avgScore') is not None else '—',
            _LEVEL_TEXT.get(level, level),
            student.get('highMinutes', 0),
            student.get('mediumMinutes', 0),
            student.get('lowMinutes', 0),
            f"{student.get('highRate', 0)}%",
            student.get('dominantState') or '—',
            student.get('samples', 0),
            student.get('lastAt') or '—',
        ]
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.border = _BORDER
            cell.alignment = _CENTER if col != 10 else _WRAP
            if col == 5:
                cell.fill = _LEVEL_FILL.get(level, _LEVEL_FILL['none'])

    if students:
        chart = BarChart()
        chart.title = '学生平均专注度'
        chart.y_axis.title = '平均分'
        chart.y_axis.scaling.min = 0
        chart.y_axis.scaling.max = 10
        chart.height = 8
        chart.width = 22
        data_ref = Reference(ws, min_col=4, min_row=first_data_row - 1,
                             max_row=first_data_row + len(students) - 1)
        cats = Reference(ws, min_col=3, min_row=first_data_row,
                         max_row=first_data_row + len(students) - 1)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats)
        ws.add_chart(chart, f'A{row + 3}')

    _autosize(ws, [6, 16, 12, 12, 8, 12, 12, 12, 10, 14, 8, 20])


def _interaction_sheet(wb: Workbook, data: Dict[str, Any]) -> None:
    ws = wb.create_sheet('课堂互动')
    row = _write_title(ws, 1, '课堂互动', '课堂问答与投票；互动分独立于专注度，不计入专注度评分')

    interactions = data.get('interactions') or []
    if not interactions:
        ws.cell(row=row, column=1, value='本节课未创建课堂互动。')
        _autosize(ws, [16, 28, 10, 12, 14])
        return

    ws.cell(row=row, column=1, value='互动场次').font = Font(bold=True, size=12)
    row += 1
    row = _write_table(
        ws,
        row,
        ['标题', '题数', '参与人数', '作答次数', '累计互动分'],
        [[
            item.get('title', ''),
            item.get('questionCount', 0),
            item.get('participantCount', 0),
            item.get('responseCount', 0),
            item.get('totalScore', 0),
        ] for item in interactions],
    )

    row += 2
    ws.cell(row=row, column=1, value='学生互动得分').font = Font(bold=True, size=12)
    row += 1
    interaction_students = data.get('interactionStudents') or []
    row = _write_table(
        ws,
        row,
        ['排名', '姓名', '互动分', '答题数', '答对数'],
        [[
            index,
            item.get('name', ''),
            item.get('score', 0),
            item.get('answered', 0),
            item.get('correct', 0),
        ] for index, item in enumerate(interaction_students, 1)],
    )

    row += 2
    ws.cell(row=row, column=1, value='题目正确率 / 投票结果').font = Font(bold=True, size=12)
    row += 1
    question_stats = data.get('questionStats') or []
    table_rows = []
    for item in question_stats:
        qtype = item.get('type')
        type_label = '选择题' if qtype == 'choice' else '投票' if qtype == 'poll' else '填空题'
        if qtype == 'poll':
            votes = item.get('votes') or []
            result = ' / '.join(f"{vote.get('key')}:{vote.get('count')}" for vote in votes) or '—'
            table_rows.append([item.get('order'), type_label, item.get('stem', '')[:40], item.get('attempts', 0), '—', result])
        else:
            attempts = item.get('attempts', 0) or 0
            correct = item.get('correctCount', 0) or 0
            rate = f"{round(correct * 100.0 / attempts, 1)}%" if attempts else '—'
            table_rows.append([item.get('order'), type_label, item.get('stem', '')[:40], attempts, correct, rate])
    _write_table(ws, row, ['题号', '题型', '题干', '作答', '答对', '正确率 / 票数'], table_rows)

    _autosize(ws, [8, 12, 46, 12, 10, 26])


def build_course_report_xlsx(data: Dict[str, Any]) -> tuple:
    """返回 (xlsx 字节, 文件名)。"""
    from datetime import datetime

    wb = Workbook()
    _overview_sheet(wb, data)
    _student_sheet(wb, data)
    _interaction_sheet(wb, data)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    course = data.get('course') or {}
    safe_name = str(course.get('courseName') or '课程').replace('/', '_').replace('\\', '_')
    date_part = str((data.get('window') or {}).get('date') or datetime.now().strftime('%Y-%m-%d'))
    filename = f"课后报告_{safe_name}_{date_part}.xlsx"
    return buf.getvalue(), filename
