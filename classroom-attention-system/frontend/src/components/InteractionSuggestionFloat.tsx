import { useState, useEffect, useCallback, useRef } from 'react';
import { Card, Button, Tag, Space, Typography, Badge, List, message, Spin } from 'antd';
import {
  CloseOutlined,
  BellOutlined,
  TeamOutlined,
  QuestionCircleOutlined,
  MessageOutlined,
  CoffeeOutlined,
  PlayCircleOutlined,
  ClockCircleOutlined,
  RobotOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import type { InteractionSuggestion } from '../types';
import {
  getSuggestions,
  generateSuggestions,
  executeSuggestion,
  dismissSuggestion,
} from '../services/suggestion';

const { Text, Paragraph } = Typography;

const AI_REFRESH_MS = 5 * 60 * 1000;

function isAiSuggestion(item: InteractionSuggestion): boolean {
  return (
    item.source === 'ai'
    || item.source === 'rules_fallback'
    || Boolean(item.triggerCondition?.startsWith('[AI]'))
  );
}

interface InteractionSuggestionFloatProps {
  visible: boolean
  onClose: () => void
  classroomId?: string
  sessionId?: string
}

const InteractionSuggestionFloat = ({
  visible,
  onClose,
  classroomId,
  sessionId,
}: InteractionSuggestionFloatProps) => {
  const [suggestions, setSuggestions] = useState<InteractionSuggestion[]>([]);
  const [effects, setEffects] = useState<InteractionSuggestion[]>([]);
  const [activeSuggestion, setActiveSuggestion] = useState<InteractionSuggestion | null>(null);
  const [isMinimized, setIsMinimized] = useState(false);
  const [loading, setLoading] = useState(false);
  const [aiMeta, setAiMeta] = useState<{
    source?: string
    model?: string
    generatedAt?: string
    refreshIntervalMinutes?: number
  }>({});
  const mountedRef = useRef(true);

  const loadSuggestions = useCallback(
    async (options: { force?: boolean; silent?: boolean } = {}) => {
      if (!classroomId) return;
      if (!options.silent) {
        setLoading(true);
      }
      try {
        let list = (await getSuggestions(classroomId, 'pending')).filter(isAiSuggestion);
        const needGenerate = options.force === true;

        if (needGenerate) {
          const gen = await generateSuggestions(classroomId, sessionId, {
            force: options.force,
            useAi: true,
          });
          setAiMeta({
            source: gen.source,
            model: gen.model,
            generatedAt: gen.generatedAt,
            refreshIntervalMinutes: gen.refreshIntervalMinutes ?? 5,
          });
          if (gen.suggestions.length > 0) {
            list = gen.suggestions;
          } else if (!gen.skipped) {
            list = (await getSuggestions(classroomId, 'pending')).filter(isAiSuggestion);
          }
          if (gen.message) {
            if (gen.source === 'rules_fallback') {
              message.warning(gen.message);
            } else if (options.force || list.length === 0) {
              message.info(gen.message);
            }
          }
        }

        if (!mountedRef.current) return;
        setSuggestions(list);
        setActiveSuggestion((prev) => {
          if (prev && list.some((s) => s.id === prev.id)) {
            return prev;
          }
          return list[0] || null;
        });

        // 已执行建议的效果（后端会在执行 10 分钟后自动回收）
        try {
          const executed = await getSuggestions(classroomId, 'executed');
          if (mountedRef.current) {
            setEffects(
              executed
                .filter((item) => item.effect === 'effective' || item.effect === 'ineffective')
                .slice(0, 5),
            );
          }
        } catch {
          // 效果列表失败不影响主流程
        }
      } catch (err: unknown) {
        if (!options.silent) {
          const aborted =
            typeof err === 'object'
            && err
            && ('aborted' in err && (err as { aborted?: boolean }).aborted
              || 'name' in err && (err as { name?: string }).name === 'AbortError'
              || 'error' in err && String((err as { error?: string }).error).includes('中断'));
          const msg =
            typeof err === 'object' && err && 'error' in err && typeof (err as { error?: string }).error === 'string'
              ? (err as { error: string }).error
              : '';
          if (options.force) {
            if (aborted) {
              message.warning('AI 生成超时（约需 30～60 秒），请稍后重试或检查网络');
            } else {
              message.error(msg ? `加载互动建议失败：${msg}` : '加载互动建议失败');
            }
          } else {
            console.warn('[InteractionSuggestion] load skipped:', err);
          }
        }
      } finally {
        if (mountedRef.current && !options.silent) {
          setLoading(false);
        }
      }
    },
    [classroomId, sessionId]
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!visible || !classroomId) return;
    void loadSuggestions({ force: false });

    const timer = window.setInterval(() => {
      void loadSuggestions({ force: true, silent: true });
    }, AI_REFRESH_MS);

    return () => window.clearInterval(timer);
  }, [visible, classroomId, sessionId, loadSuggestions]);

  const refreshSuggestions = async () => {
    await loadSuggestions({ force: false });
  };

  const handleExecute = async (suggestionId: string) => {
    try {
      await executeSuggestion(suggestionId);
      message.success('建议已执行');
      await refreshSuggestions();
    } catch {
      message.error('执行建议失败');
    }
  };

  const handleDismiss = async (suggestionId: string) => {
    try {
      await dismissSuggestion(suggestionId);
      message.success('建议已忽略');
      await refreshSuggestions();
    } catch {
      message.error('忽略建议失败');
    }
  };

  const getIconByType = (type: string) => {
    switch (type) {
    case 'group_discussion':
      return <TeamOutlined />;
    case 'targeted_question':
      return <QuestionCircleOutlined />;
    case 'thinking_question':
      return <MessageOutlined />;
    case 'break':
      return <CoffeeOutlined />;
    default:
      return <BellOutlined />;
    }
  };

  const getPriorityColor = (priority?: 'high' | 'medium' | 'low' | number | string) => {
    switch (priority) {
    case 'high':
      return 'red';
    case 'medium':
      return 'orange';
    case 'low':
      return 'blue';
    default:
      return 'default';
    }
  };

  const isAiSource =
    aiMeta.source === 'ai' ||
    suggestions.some(isAiSuggestion);

  if (!visible) return null;

  if (isMinimized) {
    return (
      <div
        style={{
          position: 'fixed',
          right: 24,
          top: 100,
          zIndex: 1000,
        }}
      >
        <Badge count={suggestions.length} offset={[-5, 5]}>
          <Button
            type="primary"
            shape="circle"
            size="large"
            icon={<BellOutlined />}
            onClick={() => setIsMinimized(false)}
            style={{
              boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
              width: 56,
              height: 56,
            }}
          />
        </Badge>
      </div>
    );
  }

  return (
    <div
      style={{
        position: 'fixed',
        right: 24,
        top: 100,
        width: 360,
        zIndex: 1000,
      }}
      className="fade-in"
    >
      <Card
        title={
          <Space>
            <BellOutlined style={{ color: '#1890ff' }} />
            <span>互动建议</span>
            {isAiSource && (
              <Tag icon={<RobotOutlined />} color="purple">
                AI
              </Tag>
            )}
            <Tag color="red">{suggestions.length}条新建议</Tag>
          </Space>
        }
        extra={
          <Space>
            <Button
              type="text"
              size="small"
              icon={<SyncOutlined />}
              loading={loading}
              onClick={() => void loadSuggestions({ force: true })}
              title="立即用 AI 刷新建议"
            />
            <Button
              type="text"
              size="small"
              onClick={() => setIsMinimized(true)}
            >
              最小化
            </Button>
            <Button
              type="text"
              size="small"
              icon={<CloseOutlined />}
              onClick={onClose}
            />
          </Space>
        }
        style={{
          boxShadow: '0 8px 32px rgba(0,0,0,0.15)',
          borderRadius: 12,
        }}
        styles={{ body: { padding: 16 } }}
      >
        <Spin spinning={loading}>
          <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 12 }}>
            由 GLM 根据监控数据生成（约 30～60 秒）；失败时自动使用规则建议。每 {aiMeta.refreshIntervalMinutes ?? 5} 分钟可刷新
            {aiMeta.generatedAt ? `（上次 ${aiMeta.generatedAt}）` : ''}
          </Text>

          {activeSuggestion ? (
            <div>
              <div style={{ marginBottom: 16 }}>
                <Space style={{ marginBottom: 8 }}>
                  {getIconByType(activeSuggestion.type)}
                  <Text strong style={{ fontSize: 16 }}>
                    {activeSuggestion.title}
                  </Text>
                  <Tag color={getPriorityColor(activeSuggestion.priority)}>
                    {activeSuggestion.priority === 'high'
                      ? '高优先级'
                      : activeSuggestion.priority === 'medium'
                        ? '中优先级'
                        : '低优先级'}
                  </Tag>
                </Space>
                <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                  {activeSuggestion.description}
                </Paragraph>
                <Space size={16}>
                  <Text type="secondary">
                    <ClockCircleOutlined /> 建议时长：{activeSuggestion.duration}分钟
                  </Text>
                </Space>
              </div>

              <div style={{ marginBottom: 16 }}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  触发条件：{activeSuggestion.triggerCondition?.replace(/^\[AI\]\s*/, '')}
                </Text>
              </div>

              <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                <Button onClick={() => setActiveSuggestion(null)}>查看全部</Button>
                <Space>
                  <Button onClick={() => handleDismiss(activeSuggestion.id)}>忽略</Button>
                  <Button
                    type="primary"
                    icon={<PlayCircleOutlined />}
                    onClick={() => handleExecute(activeSuggestion.id)}
                  >
                    一键启用
                  </Button>
                </Space>
              </Space>
            </div>
          ) : (
            <>
            <List
              dataSource={suggestions}
              locale={{ emptyText: '暂无 AI 建议，请确保监控已写入数据后点击刷新' }}
              renderItem={(item) => (
                <List.Item
                  style={{ cursor: 'pointer', padding: '8px 0' }}
                  onClick={() => setActiveSuggestion(item)}
                >
                  <List.Item.Meta
                    avatar={
                      <div
                        style={{
                          width: 40,
                          height: 40,
                          borderRadius: 8,
                          backgroundColor: '#f0f0f0',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          fontSize: 18,
                          color: '#1890ff',
                        }}
                      >
                        {getIconByType(item.type)}
                      </div>
                    }
                    title={
                      <Space>
                        <span>{item.title}</span>
                        <Tag color={getPriorityColor(item.priority)}>
                          {item.priority === 'high' ? '高' : item.priority === 'medium' ? '中' : '低'}
                        </Tag>
                      </Space>
                    }
                    description={
                      <Space direction="vertical" size={0}>
                        <Text ellipsis style={{ maxWidth: 240, fontSize: 12 }}>
                          {item.description}
                        </Text>
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          <ClockCircleOutlined /> {item.duration}分钟
                        </Text>
                      </Space>
                    }
                  />
                </List.Item>
              )}
            />
            {effects.length > 0 && (
              <div style={{ marginTop: 12, borderTop: '1px solid #f0f0f0', paddingTop: 8 }}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  已执行效果（执行 10 分钟后自动回收）
                </Text>
                {effects.map((item) => {
                  const delta = item.effectDelta ?? 0;
                  return (
                    <Space
                      key={item.id}
                      style={{ width: '100%', justifyContent: 'space-between', marginTop: 6 }}
                    >
                      <Text ellipsis style={{ maxWidth: 190, fontSize: 12 }}>
                        {item.title}
                      </Text>
                      <Space size={4}>
                        <Text style={{ fontSize: 12, color: delta >= 0 ? '#52c41a' : '#f5222d' }}>
                          {delta >= 0 ? '+' : ''}{delta.toFixed(2)} 分
                        </Text>
                        <Tag color={item.effect === 'effective' ? 'green' : 'default'}>
                          {item.effect === 'effective' ? '有效' : '不明显'}
                        </Tag>
                      </Space>
                    </Space>
                  );
                })}
              </div>
            )}
            </>
          )}
        </Spin>
      </Card>
    </div>
  );
};

export default InteractionSuggestionFloat;
