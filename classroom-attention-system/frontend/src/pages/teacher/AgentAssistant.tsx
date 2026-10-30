/**
 * AI 助教页面：多步工具调用 + SSE 流式回答 + 证据链展示。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Avatar,
  Button,
  Card,
  Col,
  Empty,
  Input,
  Row,
  Select,
  Space,
  Spin,
  Tag,
  Typography,
  message as antdMessage,
} from 'antd';
import {
  BulbOutlined,
  CheckCircleFilled,
  CloseCircleFilled,
  DatabaseOutlined,
  RobotOutlined,
  SafetyCertificateOutlined,
  SendOutlined,
  StopOutlined,
  ToolOutlined,
  UserOutlined,
} from '@ant-design/icons';
import type { Classroom } from '../../types';
import { getClassrooms } from '../../services/classroom';
import {
  getAgentTools,
  streamAgent,
  type AgentToolsResponse,
  type AgentToolStep,
} from '../../services/agent';

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

const TOOL_LABELS: Record<string, string> = {
  list_classrooms: '查询班级',
  classroom_overview: '课堂概览',
  student_detail: '学生详情',
  session_summary: '课堂会话',
  class_rankings: '专注排行',
  search_strategies: '策略检索',
  create_intervention: '创建干预建议',
};

const QUICK_PROMPTS = [
  '这节课最近 10 分钟的整体专注度如何？',
  '哪些学生需要重点关注？请给出数据依据',
  '针对当前低专注情况，给我 3 条可执行的课堂调整建议',
  '最近一次课堂有什么值得复盘的问题？',
];

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  steps: AgentToolStep[]
  streaming?: boolean
  warning?: string
  error?: string
  source?: string
  activeStep?: number
}

let messageSeq = 0;
function nextId(): string {
  messageSeq += 1;
  return `msg_${Date.now()}_${messageSeq}`;
}

function toolLabel(name: string): string {
  return TOOL_LABELS[name] || name;
}

/** 去除模型偶发的 Markdown 装饰符号，保证纯文本阅读体验。 */
function plainText(text: string): string {
  return (text || '')
    .replace(/```/g, '')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/__(.+?)__/g, '$1')
    .replace(/`([^`]+)`/g, '$1');
}

const AgentAssistant = () => {
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);
  const [classroomId, setClassroomId] = useState<number | null>(null);
  const [agentInfo, setAgentInfo] = useState<AgentToolsResponse | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const [classroomResult, toolResult] = await Promise.allSettled([
        getClassrooms(),
        getAgentTools(),
      ]);
      if (cancelled) return;
      if (classroomResult.status === 'fulfilled') {
        const list = classroomResult.value || [];
        setClassrooms(list);
        if (list.length > 0) setClassroomId(Number(list[0].id));
      }
      if (toolResult.status === 'fulfilled') {
        setAgentInfo(toolResult.value);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages]);

  const classroomOptions = useMemo(
    () => classrooms.map((c) => ({ value: Number(c.id), label: c.name })),
    [classrooms],
  );

  const updateAssistant = useCallback(
    (id: string, updater: (m: ChatMessage) => ChatMessage) => {
      setMessages((prev) => prev.map((m) => (m.id === id ? updater(m) : m)));
    },
    [],
  );

  const send = useCallback(async (raw: string) => {
    const question = raw.trim();
    if (!question || streaming) return;

    const history = messages
      .filter((m) => m.content && !m.error)
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.content }));

    const userId = nextId();
    const assistantId = nextId();
    setMessages((prev) => [
      ...prev,
      { id: userId, role: 'user', content: question, steps: [] },
      { id: assistantId, role: 'assistant', content: '', steps: [], streaming: true },
    ]);
    setInput('');
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;
    let toolCallSeq = 0;
    let pendingIndex = -1;
    let settled = false;

    try {
      await streamAgent(
        { message: question, classroomId, history },
        (event) => {
          if (event.type === 'delta') {
            updateAssistant(assistantId, (m) => ({ ...m, content: m.content + event.content }));
          } else if (event.type === 'step') {
            updateAssistant(assistantId, (m) => ({ ...m, activeStep: event.step }));
          } else if (event.type === 'tool_call') {
            pendingIndex = toolCallSeq;
            toolCallSeq += 1;
            const index = pendingIndex;
            updateAssistant(assistantId, (m) => {
              const steps = [...m.steps];
              steps[index] = {
                step: m.activeStep || 1,
                tool: event.name,
                arguments: event.arguments,
                ok: true,
                summary: '正在调用工具...',
              };
              return { ...m, steps };
            });
          } else if (event.type === 'tool_result') {
            const index = pendingIndex >= 0 ? pendingIndex : toolCallSeq - 1;
            updateAssistant(assistantId, (m) => {
              const steps = [...m.steps];
              steps[index] = {
                step: event.step,
                tool: event.tool,
                arguments: event.arguments,
                ok: event.ok,
                summary: event.summary,
                evidence: event.evidence,
                durationMs: event.durationMs,
              };
              return { ...m, steps };
            });
          } else if (event.type === 'done') {
            settled = true;
            updateAssistant(assistantId, (m) => ({
              ...m,
              streaming: false,
              steps: event.steps && event.steps.length > 0 ? event.steps : m.steps,
              warning: event.warning,
              source: event.source,
              content: event.answer || m.content || '（模型未返回文本内容，请重试）',
            }));
          } else if (event.type === 'error') {
            updateAssistant(assistantId, (m) => ({ ...m, error: event.message }));
          }
        },
        controller.signal,
      );
      if (!settled) {
        updateAssistant(assistantId, (m) => ({
          ...m,
          streaming: false,
          content: m.content || '（连接已结束，但未收到完整回答）',
        }));
      }
    } catch (err: any) {
      if (err?.name === 'AbortError') {
        updateAssistant(assistantId, (m) => ({
          ...m,
          streaming: false,
          content: `${m.content}\n\n[已停止生成]`,
        }));
      } else {
        const detail = err?.message || String(err);
        updateAssistant(assistantId, (m) => ({
          ...m,
          streaming: false,
          error: detail,
          content: m.content || 'AI 助教暂时无法回答，请稍后重试。',
        }));
        antdMessage.error('AI 助教请求失败');
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }, [classroomId, messages, streaming, updateAssistant]);

  const handleSend = useCallback(() => {
    void send(input);
  }, [input, send]);

  const quickSend = useCallback((prompt: string) => {
    void send(prompt);
  }, [send]);

  const stop = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  const renderSteps = (steps: AgentToolStep[]) => {
    if (steps.length === 0) return null;
    return (
      <div style={{ marginTop: 12, paddingTop: 10, borderTop: '1px dashed #e2e8f0' }}>
        <div style={{ fontSize: 12, color: '#94a3b8', marginBottom: 6 }}>
          工具调用链路（{steps.length} 步）
        </div>
        <Space direction="vertical" size={6} style={{ width: '100%' }}>
          {steps.map((s, index) => (
            <div key={`${s.tool}_${index}`} style={{ display: 'flex', gap: 8 }}>
              <span style={{ marginTop: 2 }}>
                {s.ok ? (
                  <CheckCircleFilled style={{ color: '#22c55e', fontSize: 13 }} />
                ) : (
                  <CloseCircleFilled style={{ color: '#f5222d', fontSize: 13 }} />
                )}
              </span>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontSize: 13, color: '#334155' }}>
                  <span style={{ fontWeight: 600 }}>{toolLabel(s.tool)}</span>
                  <span style={{ color: '#94a3b8', marginLeft: 8 }}>
                    {s.durationMs ? `${s.durationMs} ms` : ''}
                  </span>
                </div>
                {s.summary ? (
                  <div style={{ fontSize: 12, color: '#64748b', lineHeight: 1.6 }}>{s.summary}</div>
                ) : null}
                {s.evidence && s.evidence.length > 0 ? (
                  <div style={{ fontSize: 11, color: '#94a3b8', lineHeight: 1.6 }}>
                    依据：{s.evidence.join('；')}
                  </div>
                ) : null}
              </div>
            </div>
          ))}
        </Space>
      </div>
    );
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Card
        bordered={false}
        style={{
          borderRadius: 16,
          background: 'linear-gradient(120deg, rgba(59,130,246,0.12), rgba(139,92,246,0.10) 60%, rgba(255,255,255,0.9))',
          boxShadow: '0 10px 30px rgba(15, 23, 42, 0.06)',
        }}
        bodyStyle={{ padding: '18px 22px' }}
      >
        <Row gutter={[16, 16]} align="middle" justify="space-between">
          <Col>
            <Space align="start" size={14}>
              <div
                style={{
                  width: 46,
                  height: 46,
                  borderRadius: 14,
                  background: 'linear-gradient(135deg, #4f7cff, #8b5cf6)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  boxShadow: '0 8px 18px rgba(79, 124, 255, 0.32)',
                }}
              >
                <RobotOutlined style={{ color: '#fff', fontSize: 22 }} />
              </div>
              <div>
                <div style={{ fontSize: 18, fontWeight: 600, color: '#1e293b' }}>AI 教学助教</div>
                <Text type="secondary" style={{ fontSize: 13 }}>
                  基于课堂真实数据做多步工具分析，回答附带证据链，不替代教师判断
                </Text>
              </div>
            </Space>
          </Col>
          <Col>
            <Space wrap size={8}>
              <Tag icon={<ToolOutlined />} color="blue">Function Calling</Tag>
              <Tag icon={<DatabaseOutlined />} color="geekblue">RAG 策略库</Tag>
              <Tag icon={<SafetyCertificateOutlined />} color="green">隐私保护</Tag>
            </Space>
          </Col>
        </Row>
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={17}>
          <Card
            bordered={false}
            style={{ borderRadius: 16, boxShadow: '0 8px 24px rgba(15, 23, 42, 0.06)' }}
            bodyStyle={{ padding: 0 }}
          >
            <div
              style={{
                padding: '14px 18px',
                borderBottom: '1px solid #eef2f7',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 12,
                flexWrap: 'wrap',
              }}
            >
              <Space size={10}>
                <Text strong>分析班级</Text>
                <Select
                  allowClear
                  value={classroomId ?? undefined}
                  onChange={(value) => setClassroomId(value ?? null)}
                  options={classroomOptions}
                  placeholder="选择班级（可选）"
                  style={{ width: 220 }}
                />
              </Space>
              <Text type="secondary" style={{ fontSize: 12 }}>
                未选择班级时，Agent 会先查询你的班级列表
              </Text>
            </div>

            <div ref={scrollRef} style={{ height: 460, overflowY: 'auto', padding: '18px 18px 8px' }}>
              {messages.length === 0 ? (
                <div style={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                  <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description={
                      <Space direction="vertical" size={4}>
                        <Text type="secondary">向 AI 助教提问课堂专注度、学生表现或干预策略</Text>
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          例如：最近 10 分钟课堂专注度如何？哪些学生需要关注？
                        </Text>
                      </Space>
                    }
                  />
                </div>
              ) : (
                messages.map((msg) => {
                  const isUser = msg.role === 'user';
                  return (
                    <div
                      key={msg.id}
                      style={{
                        display: 'flex',
                        justifyContent: isUser ? 'flex-end' : 'flex-start',
                        marginBottom: 16,
                        gap: 10,
                      }}
                    >
                      {!isUser && (
                        <Avatar
                          size={34}
                          icon={<RobotOutlined />}
                          style={{ background: 'linear-gradient(135deg, #4f7cff, #8b5cf6)', flexShrink: 0 }}
                        />
                      )}
                      <div style={{ maxWidth: isUser ? '76%' : '84%' }}>
                        <div
                          style={{
                            padding: '12px 16px',
                            borderRadius: isUser ? '16px 16px 4px 16px' : '16px 16px 16px 4px',
                            background: isUser ? 'linear-gradient(135deg, #4f7cff, #7c6cf6)' : '#ffffff',
                            color: isUser ? '#fff' : '#1e293b',
                            border: isUser ? 'none' : '1px solid #eef2f7',
                            boxShadow: isUser ? '0 8px 18px rgba(79, 124, 255, 0.22)' : '0 4px 14px rgba(15, 23, 42, 0.04)',
                          }}
                        >
                          <Paragraph
                            style={{
                              margin: 0,
                              color: isUser ? '#fff' : '#1e293b',
                              whiteSpace: 'pre-wrap',
                              lineHeight: 1.75,
                              fontSize: 14,
                            }}
                          >
                            {plainText(msg.content)}
                          </Paragraph>
                          {msg.streaming ? (
                            <Space size={6} style={{ marginTop: 8, color: '#64748b', fontSize: 12 }}>
                              <Spin size="small" />
                              <span>正在分析课堂数据...</span>
                            </Space>
                          ) : null}
                          {msg.error ? (
                            <Alert
                              type="error"
                              showIcon
                              style={{ marginTop: 10 }}
                              message={msg.error}
                            />
                          ) : null}
                          {msg.warning ? (
                            <Alert
                              type="warning"
                              showIcon
                              style={{ marginTop: 10 }}
                              message={msg.warning}
                            />
                          ) : null}
                          {!isUser ? renderSteps(msg.steps) : null}
                        </div>
                        {!isUser && msg.source ? (
                          <div style={{ marginTop: 6, fontSize: 11, color: '#94a3b8' }}>
                            来源：{msg.source === 'agent' ? 'Agent 工具链' : '规则兜底'}
                            {agentInfo?.model ? ` · ${agentInfo.model}` : ''}
                          </div>
                        ) : null}
                      </div>
                      {isUser && (
                        <Avatar
                          size={34}
                          icon={<UserOutlined />}
                          style={{ background: '#e2e8f0', color: '#475569', flexShrink: 0 }}
                        />
                      )}
                    </div>
                  );
                })
              )}
            </div>

            <div style={{ padding: '10px 18px 16px', borderTop: '1px solid #eef2f7' }}>
              <Space.Compact style={{ width: '100%' }}>
                <TextArea
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="问问课堂专注度、学生表现或干预建议...（Enter 发送，Shift+Enter 换行）"
                  autoSize={{ minRows: 2, maxRows: 5 }}
                  onPressEnter={(e) => {
                    if (e.shiftKey || e.nativeEvent.isComposing) return;
                    e.preventDefault();
                    handleSend();
                  }}
                />
                {streaming ? (
                  <Button danger icon={<StopOutlined />} onClick={stop} style={{ height: 'auto' }}>
                    停止
                  </Button>
                ) : (
                  <Button
                    type="primary"
                    icon={<SendOutlined />}
                    onClick={handleSend}
                    disabled={!input.trim()}
                    style={{ height: 'auto' }}
                  >
                    发送
                  </Button>
                )}
              </Space.Compact>
            </div>
          </Card>
        </Col>

        <Col xs={24} lg={7}>
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Card
              title={<Space><BulbOutlined style={{ color: '#f59e0b' }} /><span>快捷提问</span></Space>}
              bordered={false}
              style={{ borderRadius: 16, boxShadow: '0 8px 24px rgba(15, 23, 42, 0.06)' }}
              bodyStyle={{ padding: 12 }}
            >
              <Space direction="vertical" size={8} style={{ width: '100%' }}>
                {QUICK_PROMPTS.map((prompt) => (
                  <Button
                    key={prompt}
                    block
                    type="text"
                    disabled={streaming}
                    onClick={() => quickSend(prompt)}
                    style={{
                      textAlign: 'left',
                      height: 'auto',
                      padding: '8px 10px',
                      whiteSpace: 'normal',
                      lineHeight: 1.6,
                      background: '#f8fafc',
                      borderRadius: 10,
                      color: '#334155',
                    }}
                  >
                    {prompt}
                  </Button>
                ))}
              </Space>
            </Card>

            <Card
              title={<Space><ToolOutlined style={{ color: '#4f7cff' }} /><span>Agent 能力</span></Space>}
              bordered={false}
              style={{ borderRadius: 16, boxShadow: '0 8px 24px rgba(15, 23, 42, 0.06)' }}
              bodyStyle={{ padding: 14 }}
            >
              {agentInfo ? (
                <Space direction="vertical" size={10} style={{ width: '100%' }}>
                  <Space wrap size={[6, 6]}>
                    {agentInfo.tools.map((tool) => (
                      <Tag key={tool.name} color="blue" style={{ margin: 0 }}>
                        {toolLabel(tool.name)}
                      </Tag>
                    ))}
                  </Space>
                  <Text type="secondary" style={{ fontSize: 12, lineHeight: 1.7 }}>
                    最多 {agentInfo.maxSteps} 步工具调用 · RAG {agentInfo.ragEnabled ? '已启用' : '未启用'} · 模型 {agentInfo.model}
                  </Text>
                  {!agentInfo.enabled ? (
                    <Alert
                      type="warning"
                      showIcon
                      message="Agent 未启用或未配置 GLM_API_KEY，将使用规则兜底回答"
                    />
                  ) : null}
                </Space>
              ) : (
                <Text type="secondary" style={{ fontSize: 12 }}>正在加载工具清单...</Text>
              )}
            </Card>

            <Card
              bordered={false}
              style={{ borderRadius: 16, background: 'rgba(34,197,94,0.08)', boxShadow: 'none' }}
              bodyStyle={{ padding: 14 }}
            >
              <Space align="start" size={8}>
                <SafetyCertificateOutlined style={{ color: '#16a34a', marginTop: 2 }} />
                <Text style={{ fontSize: 12, color: '#475569', lineHeight: 1.7 }}>
                  Agent 只读取你本人班级的数据，回答保留时间窗口与样本量；不保存原始画面，也不给学生贴人格标签。
                </Text>
              </Space>
            </Card>
          </Space>
        </Col>
      </Row>
    </div>
  );
};

export default AgentAssistant;
