import React, { useEffect, useRef, useState } from 'react';
import { X, Sparkles, CheckCircle2 } from 'lucide-react';

/**
 * Update notice shown on arrival for a week after a release.
 * "오늘 하루 보지 않기" hides it until the end of the visitor's day; "닫기" hides it for this visit only.
 */
export const NOTICE = {
  id: 'v3.0',
  /** Shown until this moment (end of 2026-12-07, Korea time). */
  showUntil: Date.parse('2026-12-08T00:00:00+09:00'),
};

const hideKey = (id: string) => `acv-notice-hide-until:${id}`;

function readHiddenUntil(id: string): number {
  try {
    return Number(window.localStorage.getItem(hideKey(id))) || 0;
  } catch {
    return 0;
  }
}

/** End of the visitor's current day, in their own time zone. */
export function endOfToday(now: Date): number {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).getTime();
}

export function shouldShowNotice(now: number, hiddenUntil: number, showUntil = NOTICE.showUntil): boolean {
  return now < showUntil && now >= hiddenUntil;
}

const CHANGES: Array<{ title: string; items: string[] }> = [
  {
    title: '공식 규격 대폭 갱신 (429 → 514개 지면)',
    items: [
      '매체가 제공한 가이드로 전면 갱신: Appier, 에이스트레이더, TNK, 카울리, 애디슨 오퍼월(네이버페이·네이버웹툰 쿠키오븐 포함), 원스토어',
      '공식 가이드 재대조: 카카오 비즈보드 익스팬더블·애드뷰 이미지 11종 추가, 크리테오 35종, Google Ads, 링크드인, META, 스포티파이, 타불라, 틱톡, 토스, 당근',
      '가이드에 없는 추정 지면은 삭제하고, 확인이 필요한 지면은 "매체 확인 중"으로 표시',
    ],
  },
  {
    title: '폴더째 올리면 매체 자동 분류',
    items: ['폴더 이름이나 파일 이름에 있는 매체명으로 검수할 매체를 자동으로 고릅니다.'],
  },
  {
    title: '등록되지 않은 규격은 "규격 미등록"으로 표시, 바로 제보',
    items: [
      'GitHub 계정 없이 공식 규격을 제보할 수 있고, 가이드 파일도 첨부할 수 있습니다.',
      '첨부 파일은 이름과 내용 모두 공개되지 않고 90일 뒤 자동 삭제됩니다.',
    ],
  },
  {
    title: '규격 자동 감시 강화',
    items: ['매주 공식 가이드를 확인해 크기·용량 숫자가 바뀌면 바로 알아챕니다.'],
  },
];

export const NoticeModal: React.FC = () => {
  const [open, setOpen] = useState(() => shouldShowNotice(Date.now(), readHiddenUntil(NOTICE.id)));
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  if (!open) return null;

  const hideToday = () => {
    try {
      window.localStorage.setItem(hideKey(NOTICE.id), String(endOfToday(new Date())));
    } catch {
      // Storage blocked (private mode): closing for this visit is the best we can do.
    }
    setOpen(false);
  };

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm"
      onClick={() => setOpen(false)}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="acv-notice-title"
        className="w-full max-w-lg max-h-[90vh] flex flex-col overflow-hidden rounded-3xl border border-line bg-surface shadow-soft-lg break-keep"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 px-6 pt-6 pb-4 border-b border-line">
          <div className="flex items-start gap-3 min-w-0">
            <div className="p-2.5 rounded-2xl bg-[#A8FF1A] text-black flex-shrink-0">
              <Sparkles className="w-5 h-5" strokeWidth={2.2} />
            </div>
            <div className="min-w-0">
              <p className="text-[11px] font-mono font-bold tracking-wider text-ink-tertiary">UPDATE · 2026.11.30</p>
              <h2 id="acv-notice-title" className="text-lg font-extrabold text-ink-primary leading-snug">
                ACV v3.0 업데이트 안내
              </h2>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setOpen(false)}
            aria-label="공지 닫기"
            className="p-2 -mr-1 rounded-full text-ink-secondary hover:text-ink-primary hover:bg-canvas-subtle transition-colors cursor-pointer flex-shrink-0"
          >
            <X className="w-5 h-5" strokeWidth={2.4} />
          </button>
        </div>

        {/* Body */}
        <div className="px-6 py-5 overflow-y-auto space-y-4">
          {CHANGES.map((c) => (
            <section key={c.title}>
              <h3 className="flex items-start gap-2 text-sm font-bold text-ink-primary">
                <CheckCircle2 className="w-4 h-4 mt-0.5 flex-shrink-0 text-emerald-600 dark:text-[#A8FF1A]" strokeWidth={2.4} />
                <span>{c.title}</span>
              </h3>
              <ul className="mt-1.5 ml-6 space-y-1 text-[13px] leading-relaxed text-ink-secondary list-disc marker:text-ink-faint">
                {c.items.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </section>
          ))}
        </div>

        {/* Footer: both choices as full buttons, so neither is hard to find */}
        <div className="grid grid-cols-2 gap-2.5 px-6 py-4 border-t border-line bg-canvas-subtle">
          <button
            type="button"
            onClick={hideToday}
            className="h-12 rounded-2xl border-2 border-line-strong bg-surface text-sm font-bold text-ink-primary hover:bg-canvas transition-colors cursor-pointer"
          >
            오늘 하루 보지 않기
          </button>
          <button
            ref={closeRef}
            type="button"
            onClick={() => setOpen(false)}
            className="h-12 rounded-2xl bg-[#A8FF1A] text-sm font-extrabold text-black hover:bg-[#b8ff33] transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-black dark:focus-visible:ring-white"
          >
            닫기
          </button>
        </div>
      </div>
    </div>
  );
};
