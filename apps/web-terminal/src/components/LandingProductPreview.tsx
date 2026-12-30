/** @spec dac-ta-ky-thuat/SPEC_28_LANDING_PAGE_PRODUCTION_BRAND_REDESIGN_SPEC.md */
import React, { useState, useRef } from 'react'

export type PreviewTabId = 'overview' | 'symbol' | 'talab'

const PREVIEW_TABS: ReadonlyArray<{ id: PreviewTabId; label: string }> = [
  { id: 'overview', label: 'Tổng quan 27 mã' },
  { id: 'symbol', label: 'Phân tích TCB' },
  { id: 'talab', label: 'Kiểm định 65 mô hình' },
]

export const LandingProductPreview: React.FC = () => {
  const [activeTab, setActiveTab] = useState<PreviewTabId>('overview')
  const tabRefs = useRef<Record<PreviewTabId, HTMLButtonElement | null>>({
    overview: null,
    symbol: null,
    talab: null,
  })

  const handleTabKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, currentIndex: number) => {
    let nextIndex: number | null = null
    if (e.key === 'ArrowRight') nextIndex = (currentIndex + 1) % PREVIEW_TABS.length
    else if (e.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + PREVIEW_TABS.length) % PREVIEW_TABS.length
    else if (e.key === 'Home') nextIndex = 0
    else if (e.key === 'End') nextIndex = PREVIEW_TABS.length - 1

    if (nextIndex !== null) {
      e.preventDefault()
      const nextTab = PREVIEW_TABS[nextIndex]
      setActiveTab(nextTab.id)
      tabRefs.current[nextTab.id]?.focus()
    }
  }

  return (
    <div className="workstation-pane overflow-hidden bg-[var(--bg-surface)] shadow-[0_24px_60px_-28px_rgba(0,0,0,0.55)]">
      {/* Window Chrome */}
      <div className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 bg-[var(--bg-surface-subtle)] border-b border-[var(--border-hairline)]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="w-2.5 h-2.5 rounded-full bg-[var(--bear-coral)] opacity-75 shrink-0" aria-hidden="true" />
          <span className="w-2.5 h-2.5 rounded-full bg-[var(--accent-gold)] opacity-75 shrink-0" aria-hidden="true" />
          <span className="w-2.5 h-2.5 rounded-full bg-[var(--bull-mint)] opacity-75 shrink-0" aria-hidden="true" />
          <span className="font-mono-tabular text-xs text-[var(--text-muted)] ml-1.5 truncate">
            Minh họa giao diện · EOD Read-Only
          </span>
        </div>
        <span className="px-2 py-0.5 rounded-[6px] text-xs font-mono-tabular font-semibold bg-[var(--bull-mint-soft)] text-[var(--bull-mint)] shrink-0">
          27 mã
        </span>
      </div>

      {/* Accessible Tab Switcher */}
      <div
        role="tablist"
        aria-label="Xem trước 3 phân hệ chính"
        className="px-4 pt-3 pb-2 flex items-center gap-2 overflow-x-auto whitespace-nowrap border-b border-[var(--border-hairline)]"
      >
        {PREVIEW_TABS.map((tab, idx) => {
          const isActive = activeTab === tab.id
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[tab.id] = el
              }}
              id={`preview-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={isActive}
              aria-controls={`preview-panel-${tab.id}`}
              tabIndex={isActive ? 0 : -1}
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(e) => handleTabKeyDown(e, idx)}
              className={`px-3 py-1.5 rounded-[8px] text-xs font-semibold border transition-colors cursor-pointer shrink-0 ${
                isActive
                  ? 'bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] border-[var(--accent-tangerine)]/45'
                  : 'bg-transparent text-[var(--text-secondary)] border-transparent hover:bg-[var(--bg-surface-subtle)] hover:text-[var(--text-primary)]'
              }`}
            >
              {tab.label}
            </button>
          )
        })}
      </div>

      {/* Active Tab Panel */}
      <div className="p-4 min-h-[268px]">
        {activeTab === 'overview' && (
          <div
            id="preview-panel-overview"
            role="tabpanel"
            aria-labelledby="preview-tab-overview"
            className="space-y-3.5"
          >
            <div className="grid grid-cols-3 gap-2.5">
              <div className="p-3 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                <div className="text-xs text-[var(--text-muted)]">P/B trung vị</div>
                <div className="font-mono-tabular text-lg font-bold text-[var(--text-primary)] mt-0.5">1.02x</div>
              </div>
              <div className="p-3 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                <div className="text-xs text-[var(--text-muted)]">ROE dẫn đầu</div>
                <div className="font-mono-tabular text-lg font-bold text-[var(--bull-mint)] mt-0.5">LPB</div>
              </div>
              <div className="p-3 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                <div className="text-xs text-[var(--text-muted)]">Độ rộng ngành</div>
                <div className="font-mono-tabular text-lg font-bold text-[var(--accent-tangerine)] mt-0.5">17 / 27</div>
              </div>
            </div>

            <div className="p-3 rounded-[8px] bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
              <div className="flex items-center justify-between text-xs mb-1.5">
                <span className="font-semibold text-[var(--text-primary)]">Ma trận định giá P/B – ROE</span>
                <span className="font-mono-tabular text-[var(--text-muted)]">Big4 · Top Private</span>
              </div>
              <svg viewBox="0 0 360 118" className="w-full h-28 text-[var(--text-primary)]" aria-hidden="true">
                <line x1="28" y1="96" x2="346" y2="96" stroke="currentColor" strokeOpacity="0.18" />
                <line x1="28" y1="14" x2="28" y2="96" stroke="currentColor" strokeOpacity="0.18" />
                <line x1="28" y1="55" x2="346" y2="55" stroke="currentColor" strokeOpacity="0.12" strokeDasharray="4 4" />
                <circle cx="95" cy="40" r="10" fill="var(--accent-tangerine)" fillOpacity="0.85" />
                <text x="110" y="44" fontSize="11" fill="currentColor">TCB</text>
                <circle cx="145" cy="52" r="9" fill="var(--bull-mint)" fillOpacity="0.85" />
                <text x="159" y="56" fontSize="11" fill="currentColor">MBB</text>
                <circle cx="265" cy="30" r="12" fill="var(--accent-gold)" fillOpacity="0.85" />
                <text x="282" y="34" fontSize="11" fill="currentColor">VCB</text>
                <circle cx="195" cy="44" r="9" fill="var(--bull-mint)" fillOpacity="0.7" />
                <text x="208" y="48" fontSize="11" fill="currentColor">ACB</text>
                <circle cx="215" cy="68" r="9" fill="var(--accent-tangerine)" fillOpacity="0.65" />
                <text x="228" y="72" fontSize="11" fill="currentColor">BID</text>
                <circle cx="122" cy="74" r="7" fill="currentColor" fillOpacity="0.45" />
                <text x="133" y="78" fontSize="11" fill="currentColor">VPB</text>
                <text x="34" y="24" fontSize="10.5" fill="var(--text-muted)">ROE cao</text>
                <text x="292" y="112" fontSize="10.5" fill="var(--text-muted)">P/B cao</text>
              </svg>
            </div>
          </div>
        )}

        {activeTab === 'symbol' && (
          <div
            id="preview-panel-symbol"
            role="tabpanel"
            aria-labelledby="preview-tab-symbol"
            className="space-y-3.5"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <span className="px-2.5 py-1 rounded-[6px] bg-[var(--accent-tangerine-soft)] border border-[var(--accent-tangerine)]/35 font-mono-tabular text-xs font-bold text-[var(--accent-tangerine)]">
                  TCB
                </span>
                <div>
                  <div className="text-sm font-bold text-[var(--text-primary)] leading-tight">Techcombank · HOSE</div>
                  <div className="text-xs font-mono-tabular text-[var(--text-muted)]">Khung 1D · OHLCV + VWAP</div>
                </div>
              </div>
              <div className="text-right">
                <div className="font-mono-tabular text-lg font-bold text-[var(--text-primary)] leading-tight">18.15</div>
                <div className="font-mono-tabular text-xs font-semibold text-[var(--bull-mint)]">+3.12%</div>
              </div>
            </div>

            <div className="p-3 rounded-[8px] bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
              <svg viewBox="0 0 360 132" className="w-full h-36 text-[var(--text-primary)]" aria-hidden="true">
                <path
                  d="M12,78 L52,68 L94,74 L132,50 L170,56 L214,32 L254,44 L298,26 L348,34"
                  fill="none"
                  stroke="var(--accent-tangerine)"
                  strokeWidth="2.4"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
                <path
                  d="M12,78 L52,68 L94,74 L132,50 L170,56 L214,32 L254,44 L298,26 L348,34 L348,94 L12,94 Z"
                  fill="var(--accent-tangerine)"
                  fillOpacity="0.14"
                />
                <path
                  d="M12,84 L94,74 L170,62 L254,48 L348,40"
                  fill="none"
                  stroke="var(--accent-gold)"
                  strokeWidth="1.6"
                  strokeDasharray="4 4"
                />
                <rect x="24" y="114" width="12" height="10" rx="2" fill="var(--bull-mint)" fillOpacity="0.55" />
                <rect x="64" y="110" width="12" height="14" rx="2" fill="var(--bear-coral)" fillOpacity="0.55" />
                <rect x="128" y="106" width="12" height="18" rx="2" fill="var(--bull-mint)" fillOpacity="0.55" />
                <rect x="210" y="103" width="12" height="21" rx="2" fill="var(--bull-mint)" fillOpacity="0.65" />
                <rect x="294" y="100" width="12" height="24" rx="2" fill="var(--bull-mint)" fillOpacity="0.7" />
                <text x="14" y="18" fontSize="10.5" fill="var(--text-muted)">Chuỗi minh họa · Đường nét đứt: VWAP</text>
              </svg>
            </div>
          </div>
        )}

        {activeTab === 'talab' && (
          <div
            id="preview-panel-talab"
            role="tabpanel"
            aria-labelledby="preview-tab-talab"
            className="space-y-3"
          >
            <div className="flex items-center justify-between gap-2 text-xs p-2.5 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
              <span className="font-semibold text-[var(--text-primary)]">Bộ lọc chống ăn may (Data Snooping Guard)</span>
              <span className="font-mono-tabular font-bold text-[var(--accent-gold)] shrink-0">SPA · FDR · PBO</span>
            </div>

            <div className="divide-y divide-[var(--border-hairline)] text-xs">
              <div className="py-3 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--text-primary)]">Trend &amp; Moving Average (S01–S02)</div>
                  <div className="font-mono-tabular text-[var(--text-muted)] mt-0.5">Trễ tín hiệu t+1 · Walk-Forward</div>
                </div>
                <span className="px-2 py-0.5 rounded-[6px] bg-[var(--bull-mint-soft)] font-mono-tabular font-semibold text-[var(--bull-mint)] shrink-0">
                  Đã kiểm định
                </span>
              </div>
              <div className="py-3 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--text-primary)]">Oscillator &amp; Volatility (S03–S06)</div>
                  <div className="font-mono-tabular text-[var(--text-muted)] mt-0.5">Kiểm soát FDR Benjamini-Hochberg</div>
                </div>
                <span className="px-2 py-0.5 rounded-[6px] bg-[var(--accent-gold-soft)] font-mono-tabular font-semibold text-[var(--accent-gold)] shrink-0">
                  Cảnh báo nhiễu
                </span>
              </div>
              <div className="py-3 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--text-primary)]">Multi-Horizon Diebold-Mariano</div>
                  <div className="font-mono-tabular text-[var(--text-muted)] mt-0.5">Trung thực khi 0/65 đạt ngưỡng</div>
                </div>
                <span className="px-2 py-0.5 rounded-[6px] bg-[var(--accent-tangerine-soft)] font-mono-tabular font-semibold text-[var(--accent-tangerine)] shrink-0">
                  Minh bạch
                </span>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
