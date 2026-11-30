import { describe, expect, it } from 'vitest';
import { NOTICE, endOfToday, shouldShowNotice } from './NoticeModal';

describe('update notice', () => {
  const day = (iso: string) => Date.parse(iso);

  it('shows for the week after the release and then stops', () => {
    expect(shouldShowNotice(day('2026-11-30T10:00:00+09:00'), 0)).toBe(true);
    expect(shouldShowNotice(day('2026-12-07T23:59:00+09:00'), 0)).toBe(true);
    expect(shouldShowNotice(day('2026-12-08T00:00:00+09:00'), 0)).toBe(false);
    expect(NOTICE.showUntil).toBe(day('2026-12-08T00:00:00+09:00'));
  });

  it('"오늘 하루 보지 않기" hides it until the next day starts', () => {
    const now = new Date(2026, 11, 1, 15, 30);
    const hiddenUntil = endOfToday(now);
    expect(shouldShowNotice(now.getTime(), hiddenUntil)).toBe(false);
    expect(shouldShowNotice(new Date(2026, 11, 1, 23, 59).getTime(), hiddenUntil)).toBe(false);
    expect(shouldShowNotice(new Date(2026, 11, 2, 0, 0).getTime(), hiddenUntil)).toBe(true);
  });
});
