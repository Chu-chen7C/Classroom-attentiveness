"""学生名单 Excel 导出。"""
import re
from io import BytesIO
from typing import Any, Dict, List, Tuple


def _sanitize_filename_part(name: str) -> str:
    """去除 Windows 文件名非法字符。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]', '_', (name or '').strip())
    cleaned = cleaned.strip('. ')
    return cleaned or '班级'


def _format_join_time(value: Any) -> str:
    if value is None:
        return ''
    try:
        if hasattr(value, 'strftime'):
            return value.strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        pass
    return str(value)


def build_students_xlsx(classroom_name: str, students: List[Dict[str, Any]]) -> Tuple[bytes, str]:
    """
    生成学生名单 xlsx 内容与下载文件名（班级名称+学生名单.xlsx）。
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = '学生名单'

    header_font = Font(bold=True)
    center = Alignment(horizontal='center', vertical='center')

    headers = ['学号', '姓名', '人脸录入', '加入时间']
    ws.append(headers)
    for col_idx, _ in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.alignment = center

    for stu in students:
        ws.append([
            stu.get('student_number') or '',
            stu.get('real_name') or '',
            '已录入' if stu.get('face_registered') else '未录入',
            _format_join_time(stu.get('join_time')),
        ])

    ws.column_dimensions['A'].width = 18
    ws.column_dimensions['B'].width = 14
    ws.column_dimensions['C'].width = 12
    ws.column_dimensions['D'].width = 22

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    safe_class = _sanitize_filename_part(classroom_name)
    filename = f'{safe_class}学生名单.xlsx'
    return buf.getvalue(), filename
