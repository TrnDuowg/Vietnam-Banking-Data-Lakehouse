/** @spec dac-ta-ky-thuat/SPEC_28_LANDING_PAGE_PRODUCTION_BRAND_REDESIGN_SPEC.md */
import React from 'react'
import {
  ArrowRight,
  Database,
  Layers,
  LineChart,
  ShieldCheck,
  Newspaper,
  GitCompare,
  Landmark,
  Cpu,
  BarChart2,
  FlaskConical,
  ExternalLink,
  GitBranch,
  Mail,
  MessageSquareText,
} from 'lucide-react'

import { BrandLogo } from './BrandLogo'
import { DayNightSwitch } from './DayNightSwitch'
import { LandingProductPreview } from './LandingProductPreview'
import {
  AUTHOR_CONTEXT,
  AUTHOR_EMAIL,
  AUTHOR_HANDLE,
  AUTHOR_NAME,
  FEEDBACK_FORM_URL,
  PROJECT_GITHUB_URL,
} from '../config/features'

export interface LandingPageProps {
  onLaunchTerminal: () => void
  onExploreFinancials: () => void
  onExploreNews: () => void
  onExploreSymbol?: (symbol?: string) => void
  onExploreComparison?: () => void
  onExploreTaLab?: (symbol?: string) => void
  onOpenAboutFeedback?: () => void
}

const MEDALLION_STAGES = [
  {
    step: '01',
    tier: 'BRONZE',
    title: 'Lưu nguyên bản dữ liệu gốc',
    desc: 'Ghi thêm bất biến (append-only) giá OHLCV, tin tức, chỉ báo vĩ mô và tệp PDF công bố thông tin lên Parquet nén ZSTD.',
    footer: 'MinIO S3 · Không sửa dữ liệu gốc',
    badgeClass: 'text-[var(--accent-tangerine)] bg-[var(--accent-tangerine-soft)] border-[var(--accent-tangerine)]/35',
    icon: Database,
  },
  {
    step: '02',
    tier: 'SILVER',
    title: 'Làm sạch & chống Lookahead Bias',
    desc: 'Khử trùng lặp, kiểm định 5 cổng chất lượng, chuẩn hóa báo cáo và nối bảng Point-in-Time (t_event ≤ t_bar).',
    footer: 'As-Of Join · Quarantine tách lỗi',
    badgeClass: 'text-[var(--accent-gold)] bg-[var(--accent-gold-soft)] border-[var(--accent-gold)]/35',
    icon: Layers,
  },
  {
    step: '03',
    tier: 'GOLD',
    title: 'Bảng phân tích & kiểm định 65 mô hình',
    desc: 'Phục vụ star schema qua DuckDB OLAP, tính tương quan chéo và chạy kiểm định giả thuyết thống kê toàn ngành.',
    footer: 'DuckDB read_only · FastAPI',
    badgeClass: 'text-[var(--bull-mint)] bg-[var(--bull-mint-soft)] border-[var(--bull-mint)]/35',
    icon: Cpu,
  },
] as const

const TECH_STACK = [
  'MinIO S3',
  'Parquet ZSTD',
  'DuckDB',
  'PySpark',
  'FastAPI',
  'React 19',
] as const

export const LandingPage: React.FC<LandingPageProps> = ({
  onLaunchTerminal,
  onExploreFinancials,
  onExploreNews,
  onExploreSymbol,
  onExploreComparison,
  onExploreTaLab,
  onOpenAboutFeedback,
}) => {
  const modules = [
    {
      key: 'overview',
      span: 'md:col-span-7',
      route: '/dashboard/overview',
      title: 'Tổng quan & bảng số liệu 27 mã',
      desc: 'Bản đồ định giá P/B–ROE, vĩ mô NHNN và bảng sàng lọc 27 cổ phiếu ngân hàng.',
      cta: 'Mở Tổng quan ngành',
      accentText: 'text-[var(--accent-tangerine)]',
      iconBox: 'bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] border-[var(--accent-tangerine)]/25',
      hoverBorder: 'hover:border-[var(--accent-tangerine)]/55',
      icon: BarChart2,
      onClick: onLaunchTerminal,
    },
    {
      key: 'ta-lab',
      span: 'md:col-span-5',
      route: '/dashboard/ta-lab/VCB',
      title: 'Kiểm định 65 mô hình toán học',
      desc: 'Kiểm định Hansen SPA, MCS, FDR, CSCV PBO và sai số Walk-Forward có tính trễ t+1.',
      cta: 'Vào trang Kiểm định',
      accentText: 'text-[var(--bull-mint)]',
      iconBox: 'bg-[var(--bull-mint-soft)] text-[var(--bull-mint)] border-[var(--bull-mint)]/25',
      hoverBorder: 'hover:border-[var(--bull-mint)]/55',
      icon: FlaskConical,
      onClick: () => (onExploreTaLab ? onExploreTaLab('VCB') : onLaunchTerminal()),
    },
    {
      key: 'symbol',
      span: 'md:col-span-4',
      route: '/dashboard/symbol/TCB',
      title: 'Phân tích mã & biểu đồ nến',
      desc: 'Đồ thị 15m/1H/1D/1W, VWAP, dòng tiền phiên và giả lập định giá P/B.',
      cta: 'Mở Phân tích mã',
      accentText: 'text-[var(--bull-mint)]',
      iconBox: 'bg-[var(--bull-mint-soft)] text-[var(--bull-mint)] border-[var(--bull-mint)]/25',
      hoverBorder: 'hover:border-[var(--bull-mint)]/55',
      icon: LineChart,
      onClick: () => (onExploreSymbol ? onExploreSymbol('TCB') : onLaunchTerminal()),
    },
    {
      key: 'comparison',
      span: 'md:col-span-8',
      route: '/dashboard/comparison',
      title: 'So sánh đa mã & ma trận tương quan',
      desc: 'Đặt 2–5 ngân hàng cạnh nhau trên gốc 100, biểu đồ radar CAMELS, mức giảm cực đại và hệ số Pearson.',
      cta: 'Mở So sánh ngân hàng',
      accentText: 'text-[var(--accent-gold)]',
      iconBox: 'bg-[var(--accent-gold-soft)] text-[var(--accent-gold)] border-[var(--accent-gold)]/25',
      hoverBorder: 'hover:border-[var(--accent-gold)]/55',
      icon: GitCompare,
      onClick: () => (onExploreComparison ? onExploreComparison() : onLaunchTerminal()),
    },
    {
      key: 'financials',
      span: 'md:col-span-6',
      route: '/dashboard/financials',
      title: 'BCTC chuẩn hóa & đối chiếu kiểm toán',
      desc: 'Tra cứu báo cáo theo kỳ quý/năm, cơ cấu tài sản, lịch sử cổ tức và tệp PDF gốc.',
      cta: 'Tra cứu báo cáo',
      accentText: 'text-[var(--accent-tangerine)]',
      iconBox: 'bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] border-[var(--accent-tangerine)]/25',
      hoverBorder: 'hover:border-[var(--accent-tangerine)]/55',
      icon: ShieldCheck,
      onClick: onExploreFinancials,
    },
    {
      key: 'news',
      span: 'md:col-span-6',
      route: '/news',
      title: 'Tin tức & phân loại chủ đề',
      desc: 'Bộ lọc hợp nhất theo chủ đề, mã ngân hàng, khoảng thời gian và tách tin rác sang Quarantine.',
      cta: 'Xem dòng tin',
      accentText: 'text-[var(--bull-mint)]',
      iconBox: 'bg-[var(--bull-mint-soft)] text-[var(--bull-mint)] border-[var(--bull-mint)]/25',
      hoverBorder: 'hover:border-[var(--bull-mint)]/55',
      icon: Newspaper,
      onClick: onExploreNews,
    },
  ]

  return (
    <div className="min-h-[100dvh] overflow-x-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)] font-sans selection:bg-[var(--accent-tangerine)]/25 selection:text-[var(--accent-tangerine)]">
      {/* 1. STICKY NAVBAR */}
      <header className="border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]/92 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-3">
          <button
            type="button"
            onClick={onLaunchTerminal}
            className="flex items-center gap-3 cursor-pointer text-left rounded-[8px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] min-w-0"
          >
            <div className="w-9 h-9 rounded-[8px] bg-[var(--accent-tangerine-soft)] border border-[var(--accent-tangerine)]/35 flex items-center justify-center text-[var(--text-primary)] shrink-0">
              <BrandLogo className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <span className="font-bold text-base tracking-tight text-[var(--text-primary)] flex items-center gap-1 whitespace-nowrap">
                <span>VN Bank</span>
                <span className="text-[var(--accent-tangerine)]">Lakehouse</span>
              </span>
              <div className="text-xs text-[var(--text-muted)] leading-tight whitespace-nowrap hidden sm:block">
                Vietnam Banking Data Lakehouse
              </div>
            </div>
          </button>

          <nav aria-label="Điều hướng trang chủ" className="hidden md:flex items-center gap-4 lg:gap-7 text-sm font-medium text-[var(--text-secondary)]">
            <a href="#metrics" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Dữ liệu
            </a>
            <a href="#medallion" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Kiến trúc
            </a>
            <a href="#modules" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Phân hệ
            </a>
            <a href="#trust" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Phương pháp
            </a>
          </nav>

          <div className="flex items-center gap-2.5 shrink-0">
            <DayNightSwitch compact={true} />
            <button
              type="button"
              onClick={onLaunchTerminal}
              className="px-4 py-2 rounded-[8px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-bold text-xs transition-all inline-flex items-center gap-1.5 cursor-pointer whitespace-nowrap"
            >
              <span>Mở hệ thống</span>
              <ArrowRight className="w-3.5 h-3.5" strokeWidth={2} />
            </button>
          </div>
        </div>
      </header>

      {/* 2. PRODUCT-FIRST HERO (6 / 6) */}
      <section className="relative overflow-hidden border-b border-[var(--border-hairline)]">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-28 right-0 w-[520px] h-[520px] rounded-full bg-[radial-gradient(circle,rgba(255,138,61,0.08)_0%,transparent_68%)]"
        />
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 lg:py-20 relative z-10">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
            {/* Left 6 Cols */}
            <div className="lg:col-span-6 space-y-6">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-secondary)] text-xs font-medium">
                <span className="w-2 h-2 rounded-full bg-[var(--bull-mint)] shrink-0" aria-hidden="true" />
                <span>Cập nhật EOD tự động · 27 ngân hàng niêm yết</span>
              </div>

              <h1 className="text-3xl sm:text-5xl font-extrabold tracking-[-0.03em] text-[var(--text-primary)] leading-[1.08] text-balance">
                Nền tảng dữ liệu &amp; phân tích định lượng{' '}
                <span className="text-[var(--accent-tangerine)] block mt-1">
                  27 ngân hàng Việt Nam
                </span>
              </h1>

              <p className="text-sm sm:text-base text-[var(--text-secondary)] max-w-[54ch] leading-relaxed">
                Hợp nhất chuỗi giá đa khung, báo cáo tài chính chuẩn hóa, tin tức đã lọc nhiễu và vĩ mô trên kiến trúc Data Lakehouse (Parquet ZSTD + DuckDB) — sẵn sàng cho kiểm định thống kê{' '}
                <strong className="font-mono-tabular text-[var(--text-primary)]">65</strong> mô hình không rò rỉ tương lai.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={onLaunchTerminal}
                  className="px-6 py-3 rounded-[8px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-bold text-sm transition-all inline-flex items-center gap-2 cursor-pointer group"
                >
                  <span>Mở trang phân tích</span>
                  <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" strokeWidth={2} />
                </button>

                <button
                  type="button"
                  onClick={onExploreFinancials}
                  className="px-5 py-3 rounded-[8px] bg-[var(--bg-surface)] hover:bg-[var(--bg-elevated-hover)] active:scale-[0.98] text-[var(--text-primary)] border border-[var(--border-subtle)] font-semibold text-sm transition-all inline-flex items-center gap-2 cursor-pointer"
                >
                  <Landmark className="w-4 h-4 text-[var(--accent-gold)]" strokeWidth={1.75} />
                  <span>Xem dữ liệu báo cáo</span>
                </button>
              </div>
            </div>

            {/* Right 6 Cols: Interactive Product Preview Window */}
            <div className="lg:col-span-6">
              <LandingProductPreview />
            </div>
          </div>
        </div>
      </section>

      {/* 3. PROOF & TECH STACK BAND */}
      <section id="metrics" className="border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] py-8">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-6">
          <div className="grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-[var(--border-hairline)]">
            <div className="py-3 lg:py-0 lg:pr-6">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                27
              </div>
              <div className="text-xs font-semibold text-[var(--bull-mint)] mt-1">
                Mã ngân hàng niêm yết
              </div>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">17 HOSE · 2 HNX · 8 UPCoM</p>
            </div>

            <div className="py-3 lg:py-0 lg:px-6">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                4 khung
              </div>
              <div className="text-xs font-semibold text-[var(--accent-tangerine)] mt-1">
                Chuỗi giá trên web
              </div>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">15m, 1H, 1D và 1W</p>
            </div>

            <div className="py-3 lg:py-0 lg:px-6">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                65
              </div>
              <div className="text-xs font-semibold text-[var(--accent-gold)] mt-1">
                Mô hình kiểm định
              </div>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">Hansen SPA · MCS · FDR · PBO</p>
            </div>

            <div id="performance" className="py-3 lg:py-0 lg:pl-6">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                5 cổng
              </div>
              <div className="text-xs font-semibold text-[var(--text-secondary)] mt-1">
                Kiểm soát chất lượng DQ
              </div>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">Cách ly lỗi sang Quarantine</p>
            </div>
          </div>

          <div className="pt-5 border-t border-[var(--border-hairline)] flex flex-wrap items-center justify-between gap-3 text-xs">
            <span className="font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Nền tảng kỹ thuật
            </span>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 font-mono-tabular text-[var(--text-muted)]">
              {TECH_STACK.map((item) => (
                <span key={item} className="whitespace-nowrap">
                  {item}
                </span>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* 4. HORIZONTAL 3-STEP MEDALLION FLOW */}
      <section id="medallion" className="py-16 border-b border-[var(--border-hairline)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-8">
          <div className="max-w-2xl space-y-2">
            <span className="text-xs font-mono-tabular text-[var(--accent-tangerine)] uppercase tracking-widest font-semibold">
              Kiến trúc dữ liệu
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-[var(--text-primary)] tracking-tight text-balance">
              Luồng xử lý 3 tầng Medallion
            </h2>
            <p className="text-sm text-[var(--text-secondary)] leading-relaxed">
              Lưu trữ Parquet tách rời khỏi máy truy vấn DuckDB. Mọi bản ghi giữ dấu thời gian công bố gốc để không trộn thông tin tương lai vào bài toán kiểm định.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {MEDALLION_STAGES.map((stage) => {
              const Icon = stage.icon
              return (
                <article
                  key={stage.step}
                  className="workstation-pane p-5 flex flex-col justify-between gap-4 hover:border-[var(--border-hover)] transition-colors"
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className={`px-2.5 py-1 rounded-[6px] border font-mono-tabular text-xs font-bold ${stage.badgeClass}`}>
                        {stage.step} · {stage.tier}
                      </span>
                      <Icon className="w-4 h-4 text-[var(--text-muted)] shrink-0" strokeWidth={1.75} aria-hidden="true" />
                    </div>
                    <h3 className="text-base font-bold text-[var(--text-primary)] leading-snug">
                      {stage.title}
                    </h3>
                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                      {stage.desc}
                    </p>
                  </div>
                  <div className="pt-3 border-t border-[var(--border-hairline)] font-mono-tabular text-xs text-[var(--text-muted)]">
                    {stage.footer}
                  </div>
                </article>
              )
            })}
          </div>
        </div>
      </section>

      {/* 5. 6 CORE MODULES BENTO (SEMANTIC BUTTONS WITH REAL DEEP-LINKS) */}
      <section id="modules" className="py-16 bg-[var(--bg-surface)] border-b border-[var(--border-hairline)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-8">
          <div className="max-w-2xl space-y-2">
            <span className="text-xs font-mono-tabular text-[var(--accent-tangerine)] uppercase tracking-widest font-semibold">
              6 phân hệ tích hợp
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-[var(--text-primary)] tracking-tight">
              Mở thẳng đúng trang bạn cần
            </h2>
            <p className="text-sm text-[var(--text-secondary)] leading-relaxed">
              Mỗi phân hệ truy vấn cùng một Data Lakehouse: tổng quan toàn ngành, kiểm định 65 mô hình, biểu đồ nến đa khung, so sánh tương quan, BCTC và dòng tin tức.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
            {modules.map((mod) => {
              const Icon = mod.icon
              return (
                <button
                  key={mod.key}
                  type="button"
                  onClick={mod.onClick}
                  className={`${mod.span} workstation-pane p-5 ${mod.hoverBorder} transition-colors cursor-pointer group flex flex-col justify-between gap-4 text-left`}
                >
                  <div className="space-y-3 w-full">
                    <div className="flex items-center justify-between gap-2 min-w-0">
                      <div className={`p-2 rounded-[8px] border shrink-0 ${mod.iconBox}`}>
                        <Icon className="w-5 h-5" strokeWidth={1.75} aria-hidden="true" />
                      </div>
                      <span className="font-mono-tabular text-xs text-[var(--text-muted)] truncate">
                        {mod.route}
                      </span>
                    </div>
                    <h3 className="text-base sm:text-lg font-bold text-[var(--text-primary)] leading-snug">
                      {mod.title}
                    </h3>
                    <p className="text-xs sm:text-sm text-[var(--text-secondary)] leading-relaxed">
                      {mod.desc}
                    </p>
                  </div>
                  <div className={`mt-auto inline-flex items-center text-xs font-semibold ${mod.accentText} group-hover:translate-x-1 transition-transform`}>
                    <span>{mod.cta}</span>
                    <ArrowRight className="w-3.5 h-3.5 ml-1" strokeWidth={2} aria-hidden="true" />
                  </div>
                </button>
              )
            })}
          </div>
        </div>
      </section>

      {/* 6. TRUST & METHODOLOGY SPLIT */}
      <section id="trust" className="py-14">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
          <div className="lg:col-span-8 space-y-4">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-[var(--text-primary)] tracking-tight">
              Minh bạch số liệu trước khi kết luận
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div className="workstation-pane p-4 space-y-1.5">
                <div className="font-bold text-[var(--text-primary)]">Zero-Fake Data</div>
                <p className="text-[var(--text-muted)] leading-relaxed">
                  Trường thiếu dữ liệu ghi rõ “Chưa công bố”, không nội suy giả.
                </p>
              </div>
              <div className="workstation-pane p-4 space-y-1.5">
                <div className="font-bold text-[var(--text-primary)]">Quarantine rõ ràng</div>
                <p className="text-[var(--text-muted)] leading-relaxed">
                  Tin rác và bản ghi lỗi được tách riêng để kiểm toán lại được.
                </p>
              </div>
              <div className="workstation-pane p-4 space-y-1.5">
                <div className="font-bold text-[var(--text-primary)]">Chống ngụy tạo Edge</div>
                <p className="text-[var(--text-muted)] leading-relaxed">
                  Báo trung thực khi 0/65 mô hình vượt ngưỡng kiểm định FDR/SPA.
                </p>
              </div>
            </div>
          </div>

          <div className="lg:col-span-4 lg:text-right space-y-3">
            <p className="text-sm text-[var(--text-secondary)] text-balance">
              Truy cập trực tiếp dữ liệu, biểu đồ và kết quả kiểm định.
            </p>
            <div className="flex flex-wrap lg:justify-end gap-3">
              <button
                type="button"
                onClick={onLaunchTerminal}
                className="px-6 py-3 rounded-[8px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-bold text-sm transition-all inline-flex items-center gap-2 cursor-pointer"
              >
                <span>Mở trang phân tích</span>
                <ArrowRight className="w-4 h-4" strokeWidth={2} />
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* 7. FOOTER */}
      <footer className="border-t border-[var(--border-hairline)] bg-[var(--bg-surface)] py-10 text-xs text-[var(--text-secondary)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 md:grid-cols-12 gap-6">
          <div className="md:col-span-5 space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <BrandLogo className="w-4 h-4 text-[var(--text-primary)] shrink-0" />
              <span className="font-semibold text-[var(--text-primary)]">VN Bank Lakehouse</span>
              <span>·</span>
              <span>Data Lakehouse ngành ngân hàng Việt Nam</span>
            </div>
            <p className="leading-relaxed text-[var(--text-muted)] max-w-md">
              Dữ liệu và kết quả kiểm định phục vụ mục đích nghiên cứu học thuật và phân tích kỹ thuật, không phải khuyến nghị đầu tư tài chính.
            </p>
          </div>

          <div className="md:col-span-4 space-y-2">
            <div className="uppercase tracking-wider font-bold text-[var(--text-muted)]">
              Tác giả &amp; Mã nguồn
            </div>
            <div className="text-[var(--text-primary)] font-semibold">
              {AUTHOR_NAME}{' '}
              <span className="font-mono-tabular font-normal text-[var(--text-secondary)] whitespace-nowrap">
                ({AUTHOR_HANDLE}) · {AUTHOR_CONTEXT}
              </span>
            </div>
            <div className="space-y-1.5 font-mono-tabular">
              <div>
                <a
                  href={PROJECT_GITHUB_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] hover:text-[var(--accent-tangerine)] transition-colors"
                >
                  <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>GitHub Repository</span>
                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                </a>
              </div>
              <div className="text-[var(--text-muted)]">DuckDB · MinIO S3 · PySpark · React 19</div>
            </div>
          </div>

          <div className="md:col-span-3 space-y-2">
            <div className="uppercase tracking-wider font-bold text-[var(--text-muted)]">
              Liên hệ &amp; Góp ý
            </div>
            <div className="space-y-2 font-mono-tabular">
              <div>
                <a
                  href={`mailto:${AUTHOR_EMAIL}`}
                  className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] hover:text-[var(--accent-tangerine)] transition-colors"
                >
                  <Mail className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>{AUTHOR_EMAIL}</span>
                </a>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <a
                  href={FEEDBACK_FORM_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[var(--accent-tangerine-soft)] border border-[var(--accent-tangerine)]/35 text-[var(--accent-tangerine)] hover:bg-[var(--accent-tangerine)] hover:text-white dark:hover:text-[#090d11] font-semibold transition-colors"
                >
                  <MessageSquareText className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Góp ý qua Google Form</span>
                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                </a>
                {onOpenAboutFeedback && (
                  <button
                    type="button"
                    onClick={onOpenAboutFeedback}
                    className="inline-flex items-center px-2.5 py-1 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors cursor-pointer"
                  >
                    Xem thông tin &amp; liên hệ
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </footer>
    </div>
  )
}
