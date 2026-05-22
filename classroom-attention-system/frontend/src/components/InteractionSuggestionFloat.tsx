import { useState, useEffect } from 'react';
import { Card, Button, Tag, Space, Typography, Badge, List, message } from 'antd';
import {
  CloseOutlined,
  BellOutlined,
  TeamOutlined,
  QuestionCircleOutlined,
  MessageOutlined,
  CoffeeOutlined,
  PlayCircleOutlined,
  ClockCircleOutlined,
} from '@ant-design/icons';
import type { InteractionSuggestion } from '../types';
import {
  getSuggestions,
  generateSuggestions,
  executeSuggestion,
  dismissSuggestion,
} from '../services/suggestion';

const { Text, Paragraph } = Typography;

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
  const [activeSuggestion, setActiveSuggestion] = useState<InteractionSuggestion | null>(null);
  const [isMinimized, setIsMinimized] = useState(false);

  useEffect(() => {
    if (!visible || !classroomId) return;
    const loadSuggestions = async () => {
      try {
        let list = await getSuggestions(classroomId, 'pending');
        if (list.length === 0) {
          list = await generateSuggestions(classroomId, sessionId);
        }
        setSuggestions(list);
        setActiveSuggestion(list[0] || null);
      } catch {
        message.error('加载互动建议失败');
      }
    };
    loadSuggestions();
  }, [visible, classroomId, sessionId]);

  const refreshSuggestions = async () => {
    if (!classroomId) return;
    const list = await getSuggestions(classroomId, 'pending');
    setSuggestions(list);
    setActiveSuggestion(list[0] || null);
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
            <Tag color="red">{suggestions.length}条新建议</Tag>
          </Space>
        }
        extra={
          <Space>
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
        {activeSuggestion ? (
          <div>
            {/* 当前建议详情 */}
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

            {/* 配套素材 */}
            {activeSuggestion.materials && (
              <div
                style={{
                  backgroundColor: '#f6ffed',
                  border: '1px solid #b7eb8f',
                  borderRadius: 8,
                  padding: 12,
                  marginBottom: 16,
                }}
              >
                <Text strong style={{ color: '#52c41a', display: 'block', marginBottom: 4 }}>
                  配套素材
                </Text>
                <Text>{activeSuggestion.materials}</Text>
              </div>
            )}

            {/* 触发条件 */}
            <div style={{ marginBottom: 16 }}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                触发条件：{activeSuggestion.triggerCondition}
              </Text>
            </div>

            {/* 操作按钮 */}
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
          <List
            dataSource={suggestions}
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
        )}
      </Card>
    </div>
  );
};

export default InteractionSuggestionFloat;
