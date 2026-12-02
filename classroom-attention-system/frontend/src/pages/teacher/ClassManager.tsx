import { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Card,
  Button,
  Table,
  Modal,
  Form,
  Input,
  Space,
  Tag,
  message,
  Row,
  Col,
  Statistic,
  Popconfirm,
  Badge,
  Typography,
  Dropdown,
  Alert,
  Select,
  Tooltip,
} from 'antd';
import type { MenuProps } from 'antd';
import {
  PlusOutlined,
  EditOutlined,
  DeleteOutlined,
  TeamOutlined,
  UserOutlined,
  BookOutlined,
  ClockCircleOutlined,
  ImportOutlined,
  ExportOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import type { Classroom } from '../../types';
import {
  getClassrooms as apiGetClassrooms,
  createClassroom as apiCreateClassroom,
  updateClassroom as apiUpdateClassroom,
  deleteClassroom as apiDeleteClassroom,
} from '../../services/classroom';
import {
  getStudents as apiGetStudents,
  addStudent as apiAddStudent,
  updateStudent as apiUpdateStudent,
  deleteStudent as apiDeleteStudent,
  batchImportStudents as apiBatchImportStudents,
  batchImportStudentsFromImages as apiBatchImportImages,
  exportStudentsExcel as apiExportStudentsExcel,
  getStudentAccount as apiGetStudentAccount,
  createStudentAccount as apiCreateStudentAccount,
  resetStudentAccountPassword as apiResetStudentPassword,
  unbindStudentAccount as apiUnbindStudentAccount,
  getStudentAccounts as apiGetStudentAccounts,
  batchCreateStudentAccounts as apiBatchCreateStudentAccounts,
  setStudentAccountStatus as apiSetStudentAccountStatus,
  type StudentAccount,
  type StudentAccountRow,
  type BatchAccountResult,
} from '../../services/student';
import { partitionImportFiles } from '../../utils/importFiles';

interface Student {
  id: string
  studentId: string
  name: string
  classId: string
  faceRegistered: boolean
  faceImage?: string
  joinTime: string
}

const ClassManager = () => {
  const navigate = useNavigate();
  const [classes, setClasses] = useState<Classroom[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [isClassModalOpen, setIsClassModalOpen] = useState(false);
  const [isStudentModalOpen, setIsStudentModalOpen] = useState(false);
  const [isDetailModalOpen, setIsDetailModalOpen] = useState(false);
  const [currentClass, setCurrentClass] = useState<Classroom | null>(null);
  const [currentStudent, setCurrentStudent] = useState<Student | null>(null);
  const [accountOpen, setAccountOpen] = useState(false);
  const [accountStudent, setAccountStudent] = useState<Student | null>(null);
  const [accountInfo, setAccountInfo] = useState<StudentAccount | null>(null);
  const [accountPassword, setAccountPassword] = useState('');
  const [accountLoading, setAccountLoading] = useState(false);
  const [accountMap, setAccountMap] = useState<Record<string, StudentAccountRow>>({});
  const [batchOpen, setBatchOpen] = useState(false);
  const [batchLoading, setBatchLoading] = useState(false);
  const [batchResult, setBatchResult] = useState<BatchAccountResult | null>(null);
  const [accountFilter, setAccountFilter] = useState<'all' | 'bound' | 'unbound' | 'disabled'>('all');
  const [selectedClassId, setSelectedClassId] = useState<string>('');
  const [searchText, setSearchText] = useState('');
  const [importing, setImporting] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [, setLoading] = useState(true);
  const excelImportRef = useRef<HTMLInputElement>(null);
  const imageImportRef = useRef<HTMLInputElement>(null);
  const [classForm] = Form.useForm();
  const [studentForm] = Form.useForm();

  useEffect(() => {
    async function fetchInitialData() {
      try {
        const data = await apiGetClassrooms();
        const mappedClasses: Classroom[] = data.map((c) => ({
          id: c.id,
          name: c.name,
          description: c.description || '',
          studentCount: c.studentCount || 0,
          courseType: c.courseType || '',
          startTime: c.startTime || '待定',
          endTime: c.endTime || '',
          status: c.status || 'ongoing',
          createdAt: c.createdAt || '',
        }));
        setClasses(mappedClasses);
        if (mappedClasses.length > 0 && !selectedClassId) {
          setSelectedClassId(mappedClasses[0].id);
          await loadStudents(mappedClasses[0].id);
        }
      } catch (err) {
        console.error('获取班级列表失败:', err);
        message.error('获取班级列表失败');
      } finally {
        setLoading(false);
      }
    }
    fetchInitialData();
  }, []);

  async function loadStudents(classroomId: string) {
    try {
      const data = await apiGetStudents(classroomId);
      const mappedStudents: Student[] = data.map((s) => ({
        id: s.id,
        studentId: s.studentId,
        name: s.name,
        classId: classroomId,
        faceRegistered: s.faceRegistered,
        joinTime: s.joinTime || new Date().toLocaleString('zh-CN'),
      }));
      setStudents(mappedStudents);
    } catch (err) {
      console.error('获取学生列表失败:', err);
    }
  }

  const refreshClasses = async () => {
    try {
      const data = await apiGetClassrooms();
      const mappedClasses: Classroom[] = data.map((c) => ({
        id: c.id,
        name: c.name,
        description: c.description || '',
        studentCount: c.studentCount || 0,
        courseType: c.courseType || '',
        startTime: c.startTime || '待定',
        endTime: c.endTime || '',
        status: c.status || 'ongoing',
        createdAt: c.createdAt || '',
      }));
      setClasses(mappedClasses);
    } catch {
      message.error('刷新班级列表失败');
    }
  };
  const classColumns = [
    {
      title: '班级名称',
      dataIndex: 'name',
      key: 'name',
      render: (text: string) => (
        <Space>
          <BookOutlined style={{ color: '#1890ff' }} />
          <span style={{ fontWeight: 500 }}>{text}</span>
        </Space>
      ),
    },
    {
      title: '学生人数',
      dataIndex: 'studentCount',
      key: 'studentCount',
      render: (count: number) => (
        <Space>
          <TeamOutlined />
          <span>{count}人</span>
        </Space>
      ),
    },
    {
      title: '上课时间',
      dataIndex: 'startTime',
      key: 'startTime',
      render: (text: string) => (
        <Space>
          <ClockCircleOutlined />
          <span>{text}</span>
        </Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (status: string) => (
        <Badge
          status={status === 'ongoing' ? 'processing' : 'default'}
          text={status === 'ongoing' ? '进行中' : '已结束'}
        />
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 300,
      render: (_: any, record: Classroom) => (
        <Space>
          <Button
            type="primary"
            size="small"
            icon={<TeamOutlined />}
            onClick={() => handleViewStudents(record)}
          >
            管理学生
          </Button>
          <Button
            size="small"
            icon={<EditOutlined />}
            onClick={() => handleEditClass(record)}
          >
            编辑
          </Button>
          <Popconfirm
            title="确认删除"
            description="删除班级将同时删除所有学生数据，是否继续？"
            onConfirm={() => handleDeleteClass(record.id)}
            okText="确认"
            cancelText="取消"
          >
            <Button size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  // 学生表格列
  const studentColumns = [
    {
      title: '学号',
      dataIndex: 'studentId',
      key: 'studentId',
      width: 120,
    },
    {
      title: '姓名',
      dataIndex: 'name',
      key: 'name',
      width: 100,
    },
    {
      title: '人脸录入',
      dataIndex: 'faceRegistered',
      key: 'faceRegistered',
      width: 100,
      render: (registered: boolean) => (
        <Tag color={registered ? 'success' : 'warning'}>
          {registered ? '已录入' : '未录入'}
        </Tag>
      ),
    },
    {
      title: '登录账号',
      key: 'account',
      width: 150,
      render: (_: any, record: Student) => {
        const account = accountMap[record.id];
        if (!account) return <Tag>—</Tag>;
        if (!account.bound) return <Tag>未开通</Tag>;
        return (
          <Tag color={account.active ? 'green' : 'red'}>
            {account.username}
            {account.active ? '' : '（已停用）'}
          </Tag>
        );
      },
    },
    {
      title: '加入时间',
      dataIndex: 'joinTime',
      key: 'joinTime',
      width: 180,
    },
    {
      title: '操作',
      key: 'action',
      width: 280,
      render: (_: any, record: Student) => (
        <Space>
          <Button
            size="small"
            type={record.faceRegistered ? 'default' : 'primary'}
            onClick={() => handleRegisterFace(record)}
          >
            {record.faceRegistered ? '重新录入' : '录入人脸'}
          </Button>
          <Button size="small" onClick={() => void openAccount(record)}>
            账号
          </Button>
          <Button
            size="small"
            icon={<EditOutlined />}
            onClick={() => handleEditStudent(record)}
          >
            编辑
          </Button>
          <Popconfirm
            title="确认删除"
            onConfirm={() => handleDeleteStudent(record.id)}
            okText="确认"
            cancelText="取消"
          >
            <Tooltip title="删除学生">
              <Button size="small" danger icon={<DeleteOutlined />} />
            </Tooltip>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  // 班级操作
  const handleAddClass = () => {
    setCurrentClass(null);
    classForm.resetFields();
    setIsClassModalOpen(true);
  };

  const handleEditClass = (record: Classroom) => {
    setCurrentClass(record);
    classForm.setFieldsValue(record);
    setIsClassModalOpen(true);
  };

  const handleDeleteClass = async (id: string) => {
    try {
      await apiDeleteClassroom(id);
      setClasses(classes.filter((c) => c.id !== id));
      message.success('班级删除成功');
    } catch (err: any) {
      message.error(err?.error || '删除失败');
    }
  };

  const handleSaveClass = async (values: any) => {
    try {
      if (currentClass) {
        await apiUpdateClassroom(currentClass.id, values);
        await refreshClasses();
        message.success('班级更新成功');
      } else {
        await apiCreateClassroom({
          name: values.name,
          description: values.description,
          courseType: values.courseType,
          startTime: values.startTime,
        });
        await refreshClasses();
        message.success('班级创建成功');
      }
    } catch (err: any) {
      message.error(err?.error || '保存失败');
    }
    setIsClassModalOpen(false);
  };

  // 学生操作
  const handleViewStudents = async (record: Classroom) => {
    setCurrentClass(record);
    setSelectedClassId(record.id);
    setIsDetailModalOpen(true);
    await loadStudents(record.id);
  };

  const handleAddStudent = () => {
    setCurrentStudent(null);
    studentForm.resetFields();
    setIsStudentModalOpen(true);
  };

  const handleEditStudent = (record: Student) => {
    setCurrentStudent(record);
    studentForm.setFieldsValue(record);
    setIsStudentModalOpen(true);
  };

  const handleDeleteStudent = async (id: string) => {
    try {
      await apiDeleteStudent(id);
      setStudents(students.filter((s) => s.id !== id));
      message.success('学生删除成功');
    } catch (err: any) {
      message.error(err?.error || '删除失败');
    }
  };

  const handleSaveStudent = async (values: any) => {
    try {
      if (currentStudent) {
        await apiUpdateStudent(currentStudent.id, values);
        await loadStudents(selectedClassId);
        message.success('学生信息更新成功');
      } else {
        await apiAddStudent({
          studentId: values.studentId,
          name: values.name,
          classroomId: selectedClassId,
          seatRow: values.seatRow,
          seatCol: values.seatCol,
        });
        await loadStudents(selectedClassId);
        await refreshClasses();
        message.success('学生添加成功');
      }
    } catch (err: any) {
      message.error(err?.error || '保存失败');
    }
    setIsStudentModalOpen(false);
  };

  const handleRegisterFace = (record: Student) => {
    navigate(`/face-register?studentId=${record.id}&classroomId=${selectedClassId}`);
  };

  const batchImportMenu: MenuProps = {
    items: [
      { key: 'excel', label: '导入 Excel（.xlsx）' },
      { key: 'images', label: '导入图片（可多选）' },
    ],
    onClick: ({ key }) => {
      if (!selectedClassId) {
        message.warning('请先选择班级');
        return;
      }
      if (key === 'excel') {
        excelImportRef.current?.click();
      } else if (key === 'images') {
        imageImportRef.current?.click();
      }
    },
  };

  const showImportErrorModal = (
    title: string,
    errorMsg: string,
    hint: string,
    lines: string[],
  ) => {
    Modal.error({
      title,
      width: 520,
      content: (
        <div>
          <Typography.Paragraph type="danger">{errorMsg}</Typography.Paragraph>
          <Typography.Text type="secondary">{hint}</Typography.Text>
          {lines.length > 0 && (
            <ul style={{ marginTop: 12, maxHeight: 240, overflow: 'auto', paddingLeft: 20 }}>
              {lines.slice(0, 20).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          )}
          {lines.length > 20 && (
            <Typography.Text type="secondary">… 共 {lines.length} 条</Typography.Text>
          )}
        </div>
      ),
    });
  };

  const handleImportExcel = async (file: File) => {
    setImporting(true);
    try {
      const result = await apiBatchImportStudents(selectedClassId, file);
      await loadStudents(selectedClassId);
      await refreshClasses();
      message.success(result.message || `成功导入 ${result.importedCount} 名学生`);
    } catch (err: any) {
      const details: string[] = err?.details || err?.skipped || [];
      if (details.length > 0) {
        showImportErrorModal(
          'Excel 批量导入失败',
          err?.error || '文件中存在不符合「学号+姓名」格式的数据，整批未导入',
          '要求：每行须为「学号（数字）+ 姓名（中文）」两列。 「姓名+学号」顺序不能导入。',
          details,
        );
      } else {
        message.error(err?.error || '批量导入失败');
      }
    } finally {
      setImporting(false);
    }
  };

  const handleImportImages = async (files: File[]) => {
    setImporting(true);
    const hide = message.loading(`正在导入 ${files.length} 张图片…`, 0);
    try {
      const result = await apiBatchImportImages(selectedClassId, files);
      await loadStudents(selectedClassId);
      await refreshClasses();
      message.success(result.message);
      const skipped = result.skipped || [];
      if (skipped.length > 0) {
        showImportErrorModal(
          '部分图片未导入',
          `已导入 ${result.importedCount} 名学生，${result.skippedCount ?? skipped.length} 项被跳过`,
          '图片文件名须为「学号+姓名」，如 20210001张三.jpg；同一学生的多张图会合并录入。',
          skipped,
        );
      }
    } catch (err: any) {
      const skipped: string[] = err?.skipped || [];
      showImportErrorModal(
        '图片批量导入失败',
        err?.error || '导入失败',
          '请使用「学号+姓名」命名（如 20210001张三.jpg），且照片须为清晰正面人脸，否则不会创建学生记录。',
        skipped,
      );
    } finally {
      hide();
      setImporting(false);
    }
  };

  const handleExportStudents = async () => {
    if (!selectedClassId || !currentClass) {
      message.warning('请先选择班级');
      return;
    }
    setExporting(true);
    try {
      await apiExportStudentsExcel(selectedClassId, currentClass.name);
      message.success('学生名单已导出');
    } catch (err: any) {
      message.error(err?.error || '导出失败');
    } finally {
      setExporting(false);
    }
  };

  const handleExcelFileSelected = async (fileList: FileList | null) => {
    if (!fileList?.length) {
      return;
    }
    const files = Array.from(fileList);
    if (files.length > 1) {
      message.error('Excel 导入每次仅支持一个 .xlsx 文件');
      return;
    }
    const file = files[0];
    if (!partitionImportFiles([file]).excels.length) {
      message.error('请选择 .xlsx 格式的 Excel 文件');
      return;
    }
    await handleImportExcel(file);
  };

  const handleImageFilesSelected = async (fileList: FileList | null) => {
    if (!fileList?.length) {
      return;
    }
    const files = Array.from(fileList);
    const { images } = partitionImportFiles(files);
    if (images.length === 0) {
      message.error('请选择 jpg/png 等人脸图片');
      return;
    }
    if (images.length < files.length) {
      message.warning(`已忽略 ${files.length - images.length} 个非图片文件`);
    }
    await handleImportImages(images);
  };

  // 学生登录账号
  const openAccount = async (record: Student) => {
    setAccountStudent(record);
    setAccountOpen(true);
    setAccountInfo(null);
    setAccountPassword('');
    try {
      setAccountInfo(await apiGetStudentAccount(record.id));
    } catch (err: any) {
      message.error(err?.error || '获取账号状态失败');
    }
  };

  const handleCreateAccount = async () => {
    if (!accountStudent) return;
    if (accountPassword.length < 8) {
      message.warning('初始密码至少 8 位');
      return;
    }
    setAccountLoading(true);
    try {
      const result = await apiCreateStudentAccount(accountStudent.id, accountPassword);
      message.success(`账号已开通：${result.username}，请将密码告知学生`);
      setAccountInfo(await apiGetStudentAccount(accountStudent.id));
      setAccountPassword('');
    } catch (err: any) {
      message.error(err?.error || '开通账号失败');
    } finally {
      setAccountLoading(false);
    }
  };

  const handleResetAccountPassword = async () => {
    if (!accountStudent) return;
    if (accountPassword.length < 8) {
      message.warning('新密码至少 8 位');
      return;
    }
    setAccountLoading(true);
    try {
      await apiResetStudentPassword(accountStudent.id, accountPassword);
      message.success('密码已重置');
      await loadAccounts(selectedClassId);
      setAccountPassword('');
    } catch (err: any) {
      message.error(err?.error || '重置密码失败');
    } finally {
      setAccountLoading(false);
    }
  };

  const handleUnbindAccount = async () => {
    if (!accountStudent) return;
    setAccountLoading(true);
    try {
      await apiUnbindStudentAccount(accountStudent.id);
      message.success('账号已解绑');
      setAccountInfo(await apiGetStudentAccount(accountStudent.id));
      await loadAccounts(selectedClassId);
    } catch (err: any) {
      message.error(err?.error || '解绑失败');
    } finally {
      setAccountLoading(false);
    }
  };

  // 学生登录账号：列表状态与批量开通
  const loadAccounts = async (classId: string) => {
    try {
      const rows = await apiGetStudentAccounts(classId);
      const map: Record<string, StudentAccountRow> = {};
      rows.forEach((row) => {
        map[row.studentId] = row;
      });
      setAccountMap(map);
    } catch {
      // 账号状态加载失败不影响学生列表
    }
  };

  useEffect(() => {
    if (selectedClassId) void loadAccounts(selectedClassId);
  }, [selectedClassId]);

  const handleBatchCreate = async () => {
    if (!selectedClassId) return;
    setBatchLoading(true);
    try {
      const result = await apiBatchCreateStudentAccounts(selectedClassId);
      setBatchResult(result);
      setBatchOpen(true);
      message.success(`已开通 ${result.created.length} 个账号`);
      await loadAccounts(selectedClassId);
    } catch (err: any) {
      message.error(err?.error || '批量开通失败');
    } finally {
      setBatchLoading(false);
    }
  };

  const downloadBatchCsv = () => {
    if (!batchResult || batchResult.created.length === 0) return;
    const header = '学号,姓名,登录名,初始密码\n';
    const rows = batchResult.created
      .map((row) => `${row.studentNumber},${row.name},${row.username},${row.password}`)
      .join('\n');
    const blob = new Blob(['\ufeff' + header + rows], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = '学生账号.csv';
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  };

  const handleToggleStatus = async () => {
    if (!accountStudent || !accountInfo?.bound) return;
    setAccountLoading(true);
    try {
      const next = !accountInfo.active;
      await apiSetStudentAccountStatus(accountStudent.id, next);
      message.success(next ? '账号已启用' : '账号已停用');
      setAccountInfo(await apiGetStudentAccount(accountStudent.id));
      await loadAccounts(selectedClassId);
    } catch (err: any) {
      message.error(err?.error || '操作失败');
    } finally {
      setAccountLoading(false);
    }
  };

  // 筛选当前班级的学生
  const currentClassStudents = students.filter((s) => {
    if (s.classId !== selectedClassId) return false;
    if (!(s.name.includes(searchText) || s.studentId.includes(searchText))) return false;
    const account = accountMap[s.id];
    if (accountFilter === 'unbound') return !account?.bound;
    if (accountFilter === 'bound') return Boolean(account?.bound);
    if (accountFilter === 'disabled') return Boolean(account?.bound) && account?.active === false;
    return true;
  });

  // 统计信息
  const stats = {
    totalClasses: classes.length,
    totalStudents: students.length,
    faceRegisteredCount: students.filter((s) => s.faceRegistered).length,
    faceNotRegisteredCount: students.filter((s) => !s.faceRegistered).length,
  };

  return (
    <div>
      {/* 统计卡片 */}
      <Row gutter={16} style={{ marginBottom: 24 }}>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title="班级总数"
              value={stats.totalClasses}
              prefix={<BookOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title="学生总数"
              value={stats.totalStudents}
              prefix={<TeamOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title="已录人脸"
              value={stats.faceRegisteredCount}
              valueStyle={{ color: '#52c41a' }}
              prefix={<UserOutlined />}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title="未录人脸"
              value={stats.faceNotRegisteredCount}
              valueStyle={{ color: '#faad14' }}
              prefix={<UserOutlined />}
            />
          </Card>
        </Col>
      </Row>

      {/* 班级列表 */}
      <Card
        title="班级管理"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={handleAddClass}>
            新建班级
          </Button>
        }
      >
        <Table
          dataSource={classes}
          columns={classColumns}
          rowKey="id"
          pagination={{ pageSize: 10 }}
        />
      </Card>

      {/* 班级编辑弹窗 */}
      <Modal
        title={currentClass ? '编辑班级' : '新建班级'}
        open={isClassModalOpen}
        onCancel={() => setIsClassModalOpen(false)}
        onOk={() => classForm.submit()}
      >
        <Form form={classForm} layout="vertical" onFinish={handleSaveClass}>
          <Form.Item
            name="name"
            label="班级名称"
            rules={[{ required: true, message: '请输入班级名称' }]}
          >
            <Input placeholder="例如：计算机网络原理" />
          </Form.Item>
          <Form.Item
            name="startTime"
            label="上课时间"
            rules={[{ required: true, message: '请输入上课时间' }]}
          >
            <Input placeholder="例如：2024-01-15 08:00" />
          </Form.Item>
        </Form>
      </Modal>

      {/* 学生管理弹窗 */}
      <Modal
        title={`${currentClass?.name} - 学生管理`}
        open={isDetailModalOpen}
        onCancel={() => setIsDetailModalOpen(false)}
        width={900}
        footer={[
          <Button key="close" onClick={() => setIsDetailModalOpen(false)}>
            关闭
          </Button>,
        ]}
      >
        <Typography.Paragraph type="secondary" style={{ marginBottom: 12 }}>
          批量导入：Excel 每行「学号 + 姓名」两列；图片须命名为「学号+姓名」（如 20210001张三.jpg），可在文件对话框中按住 Ctrl 多选。
        </Typography.Paragraph>
        <Card
          size="small"
          style={{ marginBottom: 16 }}
          extra={
            <Space wrap>
              <Input
                placeholder="搜索学生"
                prefix={<SearchOutlined />}
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                style={{ width: 200 }}
              />
              <Select
                value={accountFilter}
                onChange={setAccountFilter}
                style={{ width: 140 }}
                options={[
                  { value: 'all', label: '全部账号' },
                  { value: 'bound', label: '已开通' },
                  { value: 'unbound', label: '未开通' },
                  { value: 'disabled', label: '已停用' },
                ]}
              />
              <Button type="primary" icon={<PlusOutlined />} onClick={handleAddStudent}>
                添加学生
              </Button>
              <Button loading={batchLoading} onClick={() => void handleBatchCreate()}>
                批量开通账号
              </Button>
              <Dropdown menu={batchImportMenu} disabled={importing}>
                <Button icon={<ImportOutlined />} loading={importing}>
                  批量导入
                </Button>
              </Dropdown>
              <input
                ref={excelImportRef}
                type="file"
                accept=".xlsx,.xlsm,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                style={{ display: 'none' }}
                onChange={(e) => {
                  void handleExcelFileSelected(e.target.files);
                  e.target.value = '';
                }}
              />
              <input
                ref={imageImportRef}
                type="file"
                multiple
                accept="image/jpeg,image/png,image/webp,image/bmp,.jpg,.jpeg,.png,.webp,.bmp"
                style={{ display: 'none' }}
                onChange={(e) => {
                  void handleImageFilesSelected(e.target.files);
                  e.target.value = '';
                }}
              />
              <Button
                icon={<ExportOutlined />}
                loading={exporting}
                onClick={() => void handleExportStudents()}
              >
                导出
              </Button>
            </Space>
          }
        >
          <Table
            dataSource={currentClassStudents}
            columns={studentColumns}
            rowKey="id"
            pagination={{ pageSize: 10 }}
            size="small"
          />
        </Card>
      </Modal>

      {/* 学生编辑弹窗 */}
      <Modal
        title={currentStudent ? '编辑学生' : '添加学生'}
        open={isStudentModalOpen}
        onCancel={() => setIsStudentModalOpen(false)}
        onOk={() => studentForm.submit()}
      >
        <Form form={studentForm} layout="vertical" onFinish={handleSaveStudent}>
          <Form.Item
            name="studentId"
            label="学号"
            rules={[{ required: true, message: '请输入学号' }]}
          >
            <Input placeholder="请输入学号" />
          </Form.Item>
          <Form.Item
            name="name"
            label="姓名"
            rules={[{ required: true, message: '请输入姓名' }]}
          >
            <Input placeholder="请输入姓名" />
          </Form.Item>
        </Form>
      </Modal>

      {/* 批量开通账号结果 */}
      <Modal
        title="批量开通账号结果"
        open={batchOpen}
        onCancel={() => setBatchOpen(false)}
        width={680}
        footer={[
          <Button
            key="csv"
            onClick={downloadBatchCsv}
            disabled={!batchResult || batchResult.created.length === 0}
          >
            下载账号表（CSV）
          </Button>,
          <Button key="close" type="primary" onClick={() => setBatchOpen(false)}>
            关闭
          </Button>,
        ]}
      >
        {batchResult && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Typography.Text type="warning">
              初始密码只显示这一次，请下载后发给学生；学生首次登录会提示修改密码。
            </Typography.Text>
            {batchResult.created.length > 0 ? (
              <Table
                size="small"
                rowKey="studentId"
                pagination={false}
                dataSource={batchResult.created}
                columns={[
                  { title: '学号', dataIndex: 'studentNumber', key: 'studentNumber' },
                  { title: '姓名', dataIndex: 'name', key: 'name' },
                  { title: '登录名', dataIndex: 'username', key: 'username' },
                  { title: '初始密码', dataIndex: 'password', key: 'password' },
                ]}
              />
            ) : (
              <Typography.Text type="secondary">
                没有需要开通的学生（可能都已开通）。
              </Typography.Text>
            )}
            {batchResult.skipped.length > 0 && (
              <Alert
                type="warning"
                showIcon
                message="以下学生未开通"
                description={batchResult.skipped.map((row) => `${row.name}：${row.reason}`).join('；')}
              />
            )}
          </Space>
        )}
      </Modal>

      {/* 学生登录账号 */}
      <Modal
        title="学生登录账号"
        open={accountOpen}
        onCancel={() => setAccountOpen(false)}
        footer={null}
        width={480}
      >
        {accountStudent && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Typography.Text>
              学生：{accountStudent.name}（{accountStudent.studentId}）
            </Typography.Text>
            {!accountInfo && <Typography.Text type="secondary">加载中…</Typography.Text>}
            {accountInfo && accountInfo.bound && (
              <>
                <Typography.Text>
                  登录账号：<Typography.Text strong>{accountInfo.username}</Typography.Text>
                </Typography.Text>
                <Typography.Text type="secondary">
                  上次登录：{accountInfo.lastLogin || '从未登录'}
                </Typography.Text>
                <Input.Password
                  placeholder="新密码（至少 8 位）"
                  value={accountPassword}
                  onChange={(e) => setAccountPassword(e.target.value)}
                />
                <Space>
                  <Button type="primary" loading={accountLoading} onClick={() => void handleResetAccountPassword()}>
                    重置密码
                  </Button>
                  <Button loading={accountLoading} onClick={() => void handleToggleStatus()}>
                    {accountInfo.active ? '停用账号' : '启用账号'}
                  </Button>
                  <Popconfirm
                    title="解绑后该学生将无法登录，确认？"
                    okText="解绑"
                    cancelText="取消"
                    onConfirm={() => void handleUnbindAccount()}
                  >
                    <Button danger loading={accountLoading}>
                      解绑账号
                    </Button>
                  </Popconfirm>
                </Space>
              </>
            )}
            {accountInfo && !accountInfo.bound && (
              <>
                <Typography.Text type="secondary">
                  用户名将使用学号 {accountInfo.suggestedUsername}，初始密码至少 8 位，开通后请告知学生。
                </Typography.Text>
                <Input.Password
                  placeholder="初始密码（至少 8 位）"
                  value={accountPassword}
                  onChange={(e) => setAccountPassword(e.target.value)}
                />
                <Button type="primary" loading={accountLoading} onClick={() => void handleCreateAccount()}>
                  开通账号
                </Button>
              </>
            )}
          </Space>
        )}
      </Modal>
    </div>
  );
};

export default ClassManager;
