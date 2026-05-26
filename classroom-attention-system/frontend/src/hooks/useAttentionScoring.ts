import { useEffect, useState } from 'react';
import {
  loadAttentionScoringConfig,
  getAttentionScoringConfig,
  classifyAttentionScore,
  attentionScoreStrokeColor,
  type AttentionScoringConfig,
} from '../services/attention';

export function useAttentionScoring(): AttentionScoringConfig & {
  classify: typeof classifyAttentionScore
  scoreColor: typeof attentionScoreStrokeColor
} {
  const [cfg, setCfg] = useState<AttentionScoringConfig>(getAttentionScoringConfig());

  useEffect(() => {
    loadAttentionScoringConfig().then(setCfg).catch(() => {
      setCfg(getAttentionScoringConfig());
    });
  }, []);

  return {
    ...cfg,
    classify: classifyAttentionScore,
    scoreColor: attentionScoreStrokeColor,
  };
}
