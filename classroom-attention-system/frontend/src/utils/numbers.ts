/** Coerce API values (string Decimal, null) to finite numbers for display math. */
export function asNumber(value: unknown, fallback = 0): number {
  if (value === null || value === undefined || value === '') {
    return fallback;
  }
  const n = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(n) ? n : fallback;
}

export function formatScore(value: unknown, digits = 1, fallback = 0): string {
  return asNumber(value, fallback).toFixed(digits);
}

/** Extract HH:mm from formatted datetime strings for charts. */
export function timeLabelFromDatetime(raw: string | null | undefined): string {
  if (!raw) return '00:00';
  const s = String(raw);
  const match = s.match(/(\d{1,2}):(\d{2})/);
  if (match) {
    return `${match[1].padStart(2, '0')}:${match[2]}`;
  }
  return s.length >= 16 ? s.substring(11, 16) : '00:00';
}
