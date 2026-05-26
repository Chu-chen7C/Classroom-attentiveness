import { useState, useEffect, useRef } from 'react';
import {
  Card,
  Button,
  Select,
  Space,
  Tag,
  message,
  Row,
  Col,
  Avatar,
  Alert,
  Modal,
  List,
  Typography,
  Progress,
  Divider,
} from 'antd';
import {
  CameraOutlined,
  UserOutlined,
  ReloadOutlined,
  SaveOutlined,
  DeleteOutlined,
  CheckCircleOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import { useFaceRegistration } from '../../hooks/useFaceRegistration';
import { getClassrooms } from '../../services/classroom';
import {
  batchImportStudentsFromImages,
  deleteFace,
  getStudents,
  registerFace,
} from '../../services/student';

interface Student {
  id: string;
  studentId: string;
  name: string;
  classId: string;
  className: string;
  faceRegistered: boolean;
  joinTime: string;
}

interface ClassOption {
  id: string;
  name: string;
}

const { Title } = Typography;

const FaceRegister = () => {
  const [classes, setClasses] = useState<ClassOption[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [selectedClassId, setSelectedClassId] = useState<string>('');
  const [selectedStudent, setSelectedStudent] = useState<Student | null>(null);
  const [loading, setLoading] = useState(false);
  const [uploadImage, setUploadImage] = useState<string | null>(null);
  const [uploadPreview, setUploadPreview] = useState<string | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isBatchImporting, setIsBatchImporting] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const batchFileInputRef = useRef<HTMLInputElement>(null);

  // 使用人脸注册Hook
  const {
    isCameraActive,
    isLoading: isDetectionLoading,
    faceDetected,
    capturedSamples,
    captureProgress,
    isAutoCapturing,
    isSaving,
    videoRef,
    canvasRef,
    overlayCanvasRef,
    startCamera,
    stopCamera,
    captureFrame,
    startAutoCapture,
    stopAutoCapture,
    clearSamples,
    saveSamples,
  } = useFaceRegistration({
    studentId: selectedStudent?.id || null,
    onSaveSuccess: () => {
      if (selectedClassId) {
        loadStudents(selectedClassId);
      }
      setSelectedStudent(null);
    },
    onError: (error) => {
      console.error('人脸注册错误:', error);
    },
  });

  useEffect(() => {
    loadClasses();
  }, []);

  useEffect(() => {
    if (selectedClassId) {
      loadStudents(selectedClassId);
    }
  }, [selectedClassId]);

  // 当选择学生变化时，如果摄像头已开启则停止
  const selectedStudentId = selectedStudent?.id;
  useEffect(() => {
    if (isCameraActive) {
      stopCamera();
      clearSamples();
    }
  }, [selectedStudentId]);

  const loadClasses = async () => {
    try {
      const list = await getClassrooms();
      setClasses(list.map((c: any) => ({ id: c.id, name: c.name })));
      if (list.length > 0) {
        setSelectedClassId(list[0].id);
      }
    } catch (err) {
      console.error('获取班级列表失败:', err);
    }
  };

  const loadStudents = async (classId: string) => {
    setLoading(true);
    try {
      const data = await getStudents(classId);
      setStudents(data as any);
    } catch (err) {
      console.error('获取学生列表失败:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteFace = async (student: Student) => {
    Modal.confirm({
      title: '确认删除人脸数据',
      content: `确定要删除学生 "${student.name}" 的人脸数据吗？`,
      onOk: async () => {
        try {
          await deleteFace(student.id);
          message.success('人脸数据已删除');
          loadStudents(selectedClassId);
        } catch {
          message.error('网络错误');
        }
      },
    });
  };

  const handleManualCapture = () => {
    if (captureFrame()) {
      message.success('照片已采集');
    }
  };

  const handleImageUpload = () => {
    fileInputRef.current?.click();
  };

  const handleBatchImageImportClick = () => {
    if (!selectedClassId) {
      message.warning('请先选择班级');
      return;
    }
    batchFileInputRef.current?.click();
  };

  const handleBatchImageImport = async (fileList: FileList | null) => {
    if (!selectedClassId || !fileList?.length) {
      return;
    }
    const files = Array.from(fileList);
    setIsBatchImporting(true);
    const hide = message.loading(`正在导入 ${files.length} 张图片…`, 0);
    try {
      const result = await batchImportStudentsFromImages(selectedClassId, files);
      message.success(result.message);
      await loadStudents(selectedClassId);
      const skipped = result.skipped || [];
      if (skipped.length > 0) {
        Modal.warning({
          title: '部分图片未导入',
          width: 520,
          content: (
            <div>
              <Typography.Paragraph>
                已处理 {result.importedCount} 名学生；{result.skippedCount ?? skipped.length} 项被跳过。
              </Typography.Paragraph>
              <Typography.Text type="secondary">
                文件名须为「学号+姓名」，如 20210001张三.jpg
              </Typography.Text>
              <ul style={{ marginTop: 8, maxHeight: 200, overflow: 'auto', paddingLeft: 20 }}>
                {skipped.slice(0, 15).map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>
          ),
        });
      }
    } catch (err: any) {
      message.error(err?.error || '批量导入失败');
    } finally {
      hide();
      setIsBatchImporting(false);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (!file.type.startsWith('image/')) {
      message.error('请选择图片文件');
      return;
    }

    if (file.size > 5 * 1024 * 1024) {
      message.error('图片大小不能超过 5MB');
      return;
    }

    const reader = new FileReader();
    reader.onload = (event) => {
      const base64 = event.target?.result as string;
      setUploadImage(base64);
      setUploadPreview(base64);
    };
    reader.onerror = () => {
      message.error('读取图片失败');
    };
    reader.readAsDataURL(file);

    e.target.value = '';
  };

  const handleImageRegister = async () => {
    if (!selectedStudent) {
      message.warning('请先选择学生');
      return;
    }
    if (!uploadImage) {
      message.warning('请先选择图片');
      return;
    }

    setIsUploading(true);
    console.log('[FaceReg] 开始图片录入，图片大小:', uploadImage.length);

    // 显示处理中提示
    const hideLoading = message.loading('正在处理图片，请稍候...', 0);

    try {
      const startTime = Date.now();
      const data = await registerFace(selectedStudent.id, [uploadImage], { timeoutMs: 120000 });
      const elapsed = Date.now() - startTime;
      console.log(`[FaceReg] 请求耗时: ${elapsed}ms`);
      console.log('[FaceReg] 后端响应:', data);
      message.success(`人脸录入成功！共提取 ${data.sampleCount || 1} 个样本，耗时${elapsed/1000}秒`);
      setUploadImage(null);
      setUploadPreview(null);
      if (selectedClassId) {
        loadStudents(selectedClassId);
      }
    } catch (err: any) {
      console.error('图片录入失败:', err);
      if (err?.aborted || err?.name === 'AbortError') {
        message.error('请求超时(120秒)，图片处理时间过长，请尝试使用更小的图片或联系管理员');
      } else {
        message.error(err?.error || err?.message || '图片录入失败，请重试');
      }
    } finally {
      hideLoading();
      setIsUploading(false);
    }
  };

  return (
    <div style={{ padding: 24 }}>
      <Title level={3}>人脸录入</Title>

      <Alert
        style={{ marginBottom: 16 }}
        type="info"
        showIcon
        message="批量图片导入"
        description="可选择多张人脸照片一键导入：文件名须为「学号+姓名」（如 20210001张三.jpg）。每张图片只能包含该学生本人一张脸（合照、合影无法正确录入）；须清晰正面且特征合格才会创建学生；同一学号的多张图会合并录入到一名学生。若此前用合照导入导致监控无法识别，请用单人照重新录入。"
      />

      <Card size="small" style={{ marginBottom: 16 }}>
        <Space wrap>
          <Select
            placeholder="选择班级"
            style={{ minWidth: 220 }}
            value={selectedClassId || undefined}
            onChange={setSelectedClassId}
            options={classes.map((c) => ({ label: c.name, value: c.id }))}
          />
          <Button
            icon={<UploadOutlined />}
            loading={isBatchImporting}
            disabled={!selectedClassId}
            onClick={handleBatchImageImportClick}
          >
            批量导入图片（学号+姓名）
          </Button>
          <input
            ref={batchFileInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp,image/bmp,.jpg,.jpeg,.png,.webp,.bmp"
            multiple
            style={{ display: 'none' }}
            onChange={(e) => {
              void handleBatchImageImport(e.target.files);
              e.target.value = '';
            }}
          />
        </Space>
      </Card>

      <Row gutter={24}>
        <Col xs={24} md={8}>
          <Card title="选择学生" loading={loading}>
            <Space direction="vertical" style={{ width: '100%' }}>
              <Select
                placeholder="选择班级"
                style={{ width: '100%' }}
                value={selectedClassId || undefined}
                onChange={setSelectedClassId}
                options={classes.map((c) => ({ label: c.name, value: c.id }))}
              />

              <List
                size="small"
                dataSource={students}
                style={{ maxHeight: 400, overflow: 'auto' }}
                renderItem={(student) => (
                  <List.Item
                    key={student.id}
                    actions={[
                      student.faceRegistered && (
                        <Button
                          key="delete"
                          type="link"
                          danger
                          icon={<DeleteOutlined />}
                          onClick={() => handleDeleteFace(student)}
                        >
                          删除人脸
                        </Button>
                      ),
                    ]}
                    onClick={() => setSelectedStudent(student)}
                    style={{
                      cursor: 'pointer',
                      background: selectedStudent?.id === student.id ? '#e6f7ff' : 'transparent',
                    }}
                  >
                    <List.Item.Meta
                      avatar={<Avatar icon={<UserOutlined />} />}
                      title={
                        <Space>
                          {student.name}
                          {student.faceRegistered && (
                            <Tag color="success" icon={<CheckCircleOutlined />}>
                              已录入
                            </Tag>
                          )}
                        </Space>
                      }
                      description={`学号: ${student.studentId}`}
                    />
                  </List.Item>
                )}
              />
            </Space>
          </Card>
        </Col>

        <Col xs={24} md={16}>
          <Card
            title={
              <Space>
                <CameraOutlined />
                {selectedStudent
                  ? `为 ${selectedStudent.name} 录入人脸`
                  : '请选择学生'}
              </Space>
            }
          >
            {selectedStudent ? (
              <Space direction="vertical" style={{ width: '100%' }}>
                {!isCameraActive ? (
                  <Button
                    type="primary"
                    icon={<CameraOutlined />}
                    onClick={startCamera}
                    loading={isDetectionLoading}
                    disabled={!selectedStudent}
                  >
                    启动摄像头
                  </Button>
                ) : (
                  <Space>
                    <Button icon={<ReloadOutlined />} onClick={stopCamera}>
                      关闭摄像头
                    </Button>
                    <Button
                      type="primary"
                      icon={<CameraOutlined />}
                      onClick={handleManualCapture}
                      disabled={!faceDetected || capturedSamples.length >= 8}
                    >
                      拍照
                    </Button>
                    <Button
                      type="dashed"
                      onClick={isAutoCapturing ? stopAutoCapture : startAutoCapture}
                      disabled={!faceDetected}
                      loading={isAutoCapturing}
                    >
                      {isAutoCapturing ? '停止自动采集' : '自动采集'}
                    </Button>
                  </Space>
                )}

                <Divider>或</Divider>

                <Card size="small" title="从图片录入（已选学生）">
                  <Space direction="vertical" style={{ width: '100%' }}>
                    <Typography.Text type="secondary">
                      单张录入：直接选图；也可将图片命名为「学号+姓名」后使用上方批量导入。
                    </Typography.Text>
                    <input
                      type="file"
                      ref={fileInputRef}
                      style={{ display: 'none' }}
                      accept="image/*"
                      onChange={handleFileChange}
                    />
                    <Button icon={<UploadOutlined />} onClick={handleImageUpload}>
                      选择图片
                    </Button>
                    {uploadPreview && (
                      <div style={{ marginTop: 8 }}>
                        <img
                          src={uploadPreview}
                          alt="预览"
                          style={{
                            width: 200,
                            height: 'auto',
                            borderRadius: 8,
                            border: '2px solid #d9d9d9',
                          }}
                        />
                        <div style={{ marginTop: 8 }}>
                          <Button
                            type="primary"
                            icon={<SaveOutlined />}
                            loading={isUploading}
                            onClick={handleImageRegister}
                          >
                            录入人脸
                          </Button>
                          <Button
                            style={{ marginLeft: 8 }}
                            onClick={() => {
                              setUploadImage(null);
                              setUploadPreview(null);
                            }}
                          >
                            清除
                          </Button>
                        </div>
                      </div>
                    )}
                  </Space>
                </Card>

                {isCameraActive && (
                  <>
                    <div
                      style={{
                        position: 'relative',
                        width: '100%',
                        maxWidth: 640,
                        // Use a stable 4:3 viewport to avoid clipping on responsive layouts.
                        aspectRatio: '4 / 3',
                        background: '#000',
                        borderRadius: 8,
                        overflow: 'hidden',
                      }}
                    >
                      <video
                        ref={videoRef}
                        style={{
                          position: 'absolute',
                          inset: 0,
                          width: '100%',
                          height: '100%',
                          display: 'block',
                          objectFit: 'contain',
                          transform: 'scaleX(-1)',
                        }}
                        autoPlay
                        playsInline
                        muted
                      />
                      <canvas
                        ref={overlayCanvasRef}
                        style={{
                          position: 'absolute',
                          inset: 0,
                          width: '100%',
                          height: '100%',
                          pointerEvents: 'none',
                          // Keep overlay text readable (no mirror). We mirror coordinates in drawing code instead.
                          transform: 'none',
                        }}
                      />
                    </div>
                    <canvas ref={canvasRef} style={{ display: 'none' }} />

                    {isAutoCapturing && (
                      <Progress percent={captureProgress} status="active" />
                    )}

                    <Alert
                      message={
                        faceDetected
                          ? '已检测到人脸，可以进行采集'
                          : '未检测到人脸，请正对摄像头'
                      }
                      type={faceDetected ? 'success' : 'warning'}
                      showIcon
                    />
                  </>
                )}

                {capturedSamples.length > 0 && (
                  <>
                    <Title level={5}>
                      已采集样本 ({capturedSamples.length}/8)
                    </Title>
                    <Space wrap>
                      {capturedSamples.map((sample, index) => (
                        <div key={index} style={{ position: 'relative' }}>
                          <img
                            src={sample}
                            alt={`样本 ${index + 1}`}
                            style={{
                              width: 80,
                              height: 80,
                              objectFit: 'cover',
                              borderRadius: 4,
                            }}
                          />
                        </div>
                      ))}
                    </Space>
                    <Space>
                      <Button
                        type="primary"
                        icon={<SaveOutlined />}
                        loading={isSaving}
                        onClick={saveSamples}
                      >
                        保存人脸数据
                      </Button>
                      <Button icon={<ReloadOutlined />} onClick={clearSamples}>
                        重新拍摄
                      </Button>
                    </Space>
                  </>
                )}
              </Space>
            ) : (
              <Alert message="请从左侧选择要录入人脸的学生" type="info" />
            )}
          </Card>
        </Col>
      </Row>
    </div>
  );
};

export default FaceRegister;
