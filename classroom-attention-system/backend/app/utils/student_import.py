"""
学生批量导入 XLSX 解析与校验。
仅接受「学号 + 姓名」（数字 + 中文/字母）格式；列顺序或合并单元格为「姓名 + 学号」则整表拒绝。
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from app.utils.validators import validate_student_name, validate_student_number

STUDENT_ID_RE = re.compile(r'^[0-9]{4,20}$')
STUDENT_NAME_RE = re.compile(r'^[\u4e00-\u9fa5a-zA-Z]{2,20}$')
# 合并单元格：学号在前、姓名在后
COMBINED_ID_THEN_NAME = re.compile(r'^([0-9]{4,20})([\u4e00-\u9fa5a-zA-Z]{2,20})$')
# 合并单元格：姓名在前、学号在后（拒绝）
COMBINED_NAME_THEN_ID = re.compile(r'^([\u4e00-\u9fa5a-zA-Z]{2,20})([0-9]{4,20})$')

HEADER_ID_ALIASES = {'学号', '学生学号', 'studentid', 'student_id', 'id'}
HEADER_NAME_ALIASES = {'姓名', '学生姓名', 'name', 'realname', 'real_name'}

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def parse_id_name_from_stem(stem: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """
    从文件名（不含扩展名）解析学号+姓名。
    仅接受数字在前、中文/字母在后；拒绝姓名+学号。
    """
    text = (stem or '').strip()
    if not text:
        return None, '文件名为空'

    if COMBINED_NAME_THEN_ID.match(text):
        return None, '文件名为「姓名+学号」，须为「学号+姓名」（数字+中文）'

    match = COMBINED_ID_THEN_NAME.match(text)
    if not match:
        return None, '文件名须为学号+姓名（如 20210001张三）'

    student_id, name = match.group(1), match.group(2)
    ok_num, err_num = validate_student_number(student_id)
    if not ok_num:
        return None, err_num
    ok_name, err_name = validate_student_name(name)
    if not ok_name:
        return None, err_name
    return {'studentId': student_id, 'name': name}, None


def _cell_str(value: Any) -> str:
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _normalize_header(cell: str) -> str:
    return cell.strip().lower().replace(' ', '')


def _is_header_only_row(values: List[str]) -> bool:
    """判断是否为仅含表头文字、无学号数据的行。"""
    joined = ''.join(values)
    if STUDENT_ID_RE.search(joined):
        return False
    for v in values:
        h = _normalize_header(v)
        if h in {_normalize_header(x) for x in HEADER_ID_ALIASES}:
            return True
        if h in {_normalize_header(x) for x in HEADER_NAME_ALIASES}:
            return True
        if '学号' in v or '姓名' in v:
            return True
    return False


def _detect_header(row: List[str]) -> Optional[Tuple[int, int]]:
    """返回 (学号列索引, 姓名列索引)，无法识别则 None。"""
    if len(row) < 2:
        return None
    id_idx = name_idx = None
    for i, raw in enumerate(row):
        h = _normalize_header(raw)
        if h in {_normalize_header(x) for x in HEADER_ID_ALIASES}:
            id_idx = i
        if h in {_normalize_header(x) for x in HEADER_NAME_ALIASES}:
            name_idx = i
    if id_idx is not None and name_idx is not None:
        return id_idx, name_idx
    return None


def _parse_row_two_columns(
    id_val: str, name_val: str, row_num: int
) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """
    两列数据：第一列须为学号（数字），第二列为姓名（中文/字母）。
    若列为「姓名 + 学号」顺序则拒绝。
    """
    if not id_val and not name_val:
        return None, None

    if not id_val or not name_val:
        return None, f'第 {row_num} 行：学号与姓名均不能为空'

    id_is_number = bool(STUDENT_ID_RE.match(id_val))
    name_is_name = bool(STUDENT_NAME_RE.match(name_val))
    id_is_name = bool(STUDENT_NAME_RE.match(id_val)) and not id_is_number
    name_is_number = bool(STUDENT_ID_RE.match(name_val))

    # 明确「姓名 + 学号」列顺序
    if id_is_name and name_is_number:
        return None, (
            f'第 {row_num} 行：列顺序为「姓名+学号」，仅支持「学号+姓名」'
            f'（数字在前、中文/字母在后）'
        )

    if not id_is_number or not name_is_name:
        if name_is_number and id_is_name:
            return None, f'第 {row_num} 行：列顺序为「姓名+学号」，仅支持「学号+姓名」'
        return None, f'第 {row_num} 行：须为学号（4-20位数字）+ 姓名（中文或字母）'

    ok_num, err_num = validate_student_number(id_val)
    if not ok_num:
        return None, f'第 {row_num} 行：{err_num}'

    ok_name, err_name = validate_student_name(name_val)
    if not ok_name:
        return None, f'第 {row_num} 行：{err_name}'

    return {'studentId': id_val, 'name': name_val}, None


def _parse_row_single_cell(
    text: str, row_num: int
) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """单列合并：仅接受「数字+中文/字母」，拒绝「中文/字母+数字」。"""
    if not text:
        return None, None

    if COMBINED_NAME_THEN_ID.match(text):
        return None, f'第 {row_num} 行：内容为「姓名+学号」，仅支持「学号+姓名」（数字+中文）'

    m = COMBINED_ID_THEN_NAME.match(text)
    if not m:
        return None, f'第 {row_num} 行：须为「学号+姓名」连写（数字在前、姓名在后）'

    student_id, name = m.group(1), m.group(2)
    ok_num, err_num = validate_student_number(student_id)
    if not ok_num:
        return None, f'第 {row_num} 行：{err_num}'
    ok_name, err_name = validate_student_name(name)
    if not ok_name:
        return None, f'第 {row_num} 行：{err_name}'
    return {'studentId': student_id, 'name': name}, None


def parse_students_from_xlsx(file_bytes: bytes) -> Tuple[List[Dict[str, str]], List[str]]:
    """
    解析 XLSX，返回 (学生列表, 错误列表)。
    有任何错误则不返回可导入列表（由调用方根据 errors 是否为空决定）。
    """
    try:
        from openpyxl import load_workbook
    except ImportError:
        return [], ['服务器未安装 openpyxl，无法解析 Excel 文件']

    try:
        from io import BytesIO
        wb = load_workbook(BytesIO(file_bytes), read_only=True, data_only=True)
    except Exception:
        return [], ['无法读取 Excel 文件，请确认格式为 .xlsx']

    ws = wb.active
    if ws is None:
        return [], ['Excel 文件中没有工作表']

    rows_raw: List[List[str]] = []
    for row in ws.iter_rows(values_only=True):
        cells = [_cell_str(c) for c in row]
        if any(cells):
            rows_raw.append(cells)

    wb.close()

    if not rows_raw:
        return [], ['文件中没有有效数据行']

    errors: List[str] = []
    students: List[Dict[str, str]] = []
    start_idx = 0
    id_col, name_col = 0, 1

    header_map = _detect_header(rows_raw[0])
    if header_map is not None:
        id_col, name_col = header_map
        if id_col > name_col:
            return [], ['表头列顺序须为「学号」在「姓名」之前，不能为「姓名+学号」']
        start_idx = 1
    else:
        # 无表头时检查首行是否为错误的「姓名,学号」表头文字
        first = rows_raw[0]
        if len(first) >= 2:
            h0, h1 = _normalize_header(first[0]), _normalize_header(first[1])
            if h0 in {_normalize_header(x) for x in HEADER_NAME_ALIASES} and h1 in {
                _normalize_header(x) for x in HEADER_ID_ALIASES
            }:
                return [], ['表头列顺序为「姓名、学号」，请改为「学号、姓名」两列']

    seen_ids: set = set()
    for i in range(start_idx, len(rows_raw)):
        row_num = i + 1
        row = rows_raw[i]
        non_empty = [c for c in row if c]
        if not non_empty:
            continue
        if _is_header_only_row(non_empty):
            continue

        parsed: Optional[Dict[str, str]] = None
        err: Optional[str] = None

        if len(non_empty) == 1:
            parsed, err = _parse_row_single_cell(non_empty[0], row_num)
        elif len(row) >= 2:
            id_val = row[id_col] if id_col < len(row) else ''
            name_val = row[name_col] if name_col < len(row) else ''
            parsed, err = _parse_row_two_columns(id_val, name_val, row_num)
        else:
            err = f'第 {row_num} 行：数据格式无效'

        if err:
            errors.append(err)
            continue
        if parsed is None:
            continue

        sid = parsed['studentId']
        if sid in seen_ids:
            errors.append(f'第 {row_num} 行：学号 {sid} 在文件中重复')
            continue
        seen_ids.add(sid)
        students.append(parsed)

    if not students and not errors:
        return [], ['未解析到任何学生记录']

    if errors:
        return [], errors

    return students, []
