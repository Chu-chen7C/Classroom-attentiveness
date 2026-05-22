"""学生批量导入解析单元测试"""
import unittest

from app.utils.student_import import parse_id_name_from_stem, parse_students_from_xlsx


def _make_xlsx(rows):
    from io import BytesIO
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestStudentImport(unittest.TestCase):
    def test_two_columns_id_then_name(self):
        data = _make_xlsx([
            ['学号', '姓名'],
            ['20210001', '张三'],
            ['20210002', '李四'],
        ])
        students, errors = parse_students_from_xlsx(data)
        self.assertEqual(errors, [])
        self.assertEqual(len(students), 2)
        self.assertEqual(students[0]['studentId'], '20210001')
        self.assertEqual(students[0]['name'], '张三')

    def test_reject_name_then_id_columns(self):
        data = _make_xlsx([
            ['姓名', '学号'],
            ['张三', '20210001'],
        ])
        students, errors = parse_students_from_xlsx(data)
        self.assertEqual(students, [])
        self.assertTrue(len(errors) > 0)

    def test_reject_swapped_data_without_header(self):
        data = _make_xlsx([
            ['张三', '20210001'],
        ])
        students, errors = parse_students_from_xlsx(data)
        self.assertEqual(students, [])
        self.assertTrue(any('姓名+学号' in e for e in errors))

    def test_single_cell_id_then_name(self):
        data = _make_xlsx([
            ['20210001张三'],
            ['20210002李四'],
        ])
        students, errors = parse_students_from_xlsx(data)
        self.assertEqual(errors, [])
        self.assertEqual(len(students), 2)

    def test_reject_single_cell_name_then_id(self):
        data = _make_xlsx([
            ['张三20210001'],
        ])
        students, errors = parse_students_from_xlsx(data)
        self.assertEqual(students, [])
        self.assertTrue(any('姓名+学号' in e for e in errors))

    def test_any_error_blocks_all(self):
        data = _make_xlsx([
            ['学号', '姓名'],
            ['20210001', '张三'],
            ['张三', '20210002'],
        ])
        students, errors = parse_students_from_xlsx(data)
        self.assertEqual(students, [])
        self.assertTrue(len(errors) >= 1)


    def test_parse_filename_id_then_name(self):
        parsed, err = parse_id_name_from_stem('20210001张三')
        self.assertIsNone(err)
        self.assertEqual(parsed['studentId'], '20210001')
        self.assertEqual(parsed['name'], '张三')

    def test_reject_filename_name_then_id(self):
        parsed, err = parse_id_name_from_stem('张三20210001')
        self.assertIsNone(parsed)
        self.assertIn('姓名+学号', err)


if __name__ == '__main__':
    unittest.main()
