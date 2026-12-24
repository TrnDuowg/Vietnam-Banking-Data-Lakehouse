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
  Terminal,
  CheckCircle2,
  ExternalLink,
  GitBranch,
  Mail,
  MessageSquareText,
} from 'lucide-react'

import { BrandLogo } from './BrandLogo'
import {
  AUTHOR_CONTEXT,
  AUTHOR_EMAIL,
  AUTHOR_HANDLE,
  AUTHOR_NAME,
  FEEDBACK_FORM_URL,
  PROJECT_GITHUB_URL,
} from '../config/features'

interface LandingPageProps {
  onLaunchTerminal: () => void
  onExploreFinancials: () => void
  onExploreNews: () => void
  onOpenAboutFeedback?: () => void
}

const MEDALLION_STAGES = [
  {
    step: '01',
    tier: 'BRONZE LAYER',
    title: 'Lưu nguyên bản dữ liệu đầu vào',
    desc: 'Lưu chuỗi giá OHLCV, bài báo, chỉ báo vĩ mô và tệp PDF công bố thông tin ở dạng chỉ ghi thêm (append-only) trên MinIO S3 bằng định dạng Parquet nén ZSTD.',
    tags: ['MinIO S3 + Parquet ZSTD', 'Không sửa dữ liệu gốc'],
    accentClass: 'text-[var(--accent-tangerine)] border-[var(--accent-tangerine)]/35 bg-[var(--accent-tangerine)]/10',
    icon: Database,
  },
  {
    step: '02',
    tier: 'SILVER LAYER',
    title: 'Làm sạch và chống rò rỉ mốc thời gian',
    desc: 'Khử trùng lặp, kiểm tra chất lượng dữ liệu theo 5 bước, chuẩn hóa bảng báo cáo và nối dữ liệu theo đúng mốc thời gian đã công bố (t_event <= t_bar) để không trộn dữ liệu tương lai vào quá khứ.',
    tags: ['Point-in-Time As-Of Join', 'Cách ly dữ liệu lỗi sang Quarantine'],
    accentClass: 'text-[var(--accent-gold)] border-[var(--accent-gold)]/35 bg-[var(--accent-gold)]/10',
    icon: Layers,
  },
  {
    step: '03',
    tier: 'GOLD LAYER',
    title: 'Tổng hợp bảng phân tích và chạy kiểm định',
    desc: 'Dựng sẵn bảng đặc trưng chuỗi thời gian, tính các chỉ số tổng hợp, ma trận tương quan và chạy kiểm định giả thuyết thống kê cho 65 mô hình (Hansen SPA, MCS 90%, FDR, CSCV PBO).',
    tags: ['DuckDB OLAP', '65 mô hình chuỗi thời gian'],
    accentClass: 'text-[var(--bull-mint)] border-emerald-500/35 bg-emerald-500/10',
    icon: Cpu,
  },
] as const

export const LandingPage: React.FC<LandingPageProps> = ({
  onLaunchTerminal,
  onExploreFinancials,
  onExploreNews,
  onOpenAboutFeedback,
}) => {
  return (
    <div className="min-h-[100dvh] bg-[var(--bg-canvas)] text-[var(--text-primary)] font-sans selection:bg-[var(--accent-tangerine)]/25 selection:text-[var(--accent-tangerine)]">
      {/* 1. TOP NAVIGATION */}
      <header className="border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]/90 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <button
            type="button"
            onClick={onLaunchTerminal}
            className="flex items-center space-x-3 cursor-pointer text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] rounded-[2px]"
          >
            <div className="w-9 h-9 rounded-[4px] bg-sky-500/10 border border-sky-500/35 flex items-center justify-center text-[var(--text-primary)]">
              <BrandLogo className="w-5 h-5" />
            </div>
            <div>
              <span className="font-bold text-base tracking-tight font-mono-tabular text-[var(--text-primary)] flex items-center space-x-1.5">
                <span>VN Bank</span>
                <span className="text-[var(--accent-tangerine)]">Lakehouse</span>
              </span>
              <div className="text-[10px] font-mono-tabular text-[var(--text-secondary)] tracking-wider uppercase -mt-0.5">
                Data Lakehouse · Applied Math &amp; CS
              </div>
            </div>
          </button>

          <nav className="hidden md:flex items-center space-x-8 text-xs font-mono-tabular text-[var(--text-secondary)]">
            <a href="#metrics" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Dữ liệu
            </a>
            <a href="#medallion" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Quy trình xử lý
            </a>
            <a href="#modules" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Chức năng
            </a>
          </nav>

          <div className="flex items-center space-x-3">
            <button
              type="button"
              onClick={onLaunchTerminal}
              className="px-4 py-2 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-mono-tabular font-bold text-xs transition-all flex items-center space-x-1.5 cursor-pointer"
            >
              <span>Mở hệ thống</span>
              <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.75} />
            </button>
          </div>
        </div>
      </header>

      {/* 2. ASYMMETRIC EDITORIAL HERO */}
      <section className="relative overflow-hidden border-b border-[var(--border-hairline)]">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-32 right-0 w-[560px] h-[560px] rounded-full bg-[radial-gradient(circle,rgba(249,115,22,0.09)_0%,rgba(16,185,129,0.04)_45%,transparent_70%)]"
        />
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 lg:py-20 relative z-10">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
            {/* Left 7 Cols: Editorial Statement */}
            <div className="lg:col-span-7 space-y-6">
              <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--accent-tangerine)] font-mono-tabular text-xs">
                <span className="w-2 h-2 rounded-[1px] bg-[var(--bull-mint)]" />
                <span>Dữ liệu thực tế · Cập nhật tự động mỗi ngày</span>
              </div>

              <h1 className="text-3xl sm:text-5xl lg:text-[3.25rem] font-extrabold tracking-[-0.03em] text-[var(--text-primary)] leading-[1.1] text-balance">
                Data Lakehouse &amp; kiểm định thống kê{' '}
                <span className="text-[var(--accent-tangerine)] block sm:inline">
                  27 ngân hàng Việt Nam
                </span>
              </h1>

              <p className="text-sm sm:text-base text-[var(--text-secondary)] max-w-[60ch] leading-relaxed font-normal">
                Dự án gom chuỗi thời gian giá theo nhiều khung, báo cáo dạng bảng, tin tức đã gắn nhãn và chỉ báo vĩ mô trên một nền tảng Data Lakehouse (Parquet + DuckDB). Trên nền dữ liệu đó, hệ thống chạy kiểm định giả thuyết thống kê cho{' '}
                <strong className="text-[var(--text-primary)] font-mono-tabular">65 mô hình</strong> và phục vụ truy vấn trực tiếp qua API.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={onLaunchTerminal}
                  className="px-6 py-3 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-mono-tabular font-bold text-sm transition-all flex items-center space-x-2 cursor-pointer group"
                >
                  <span>Mở trang phân tích</span>
                  <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" strokeWidth={1.75} />
                </button>

                <button
                  type="button"
                  onClick={onExploreFinancials}
                  className="px-5 py-3 rounded-[3px] bg-[var(--bg-surface)] hover:bg-[var(--bg-elevated)] active:scale-[0.98] text-[var(--text-primary)] border border-[var(--border-hairline)] font-mono-tabular font-semibold text-sm transition-all flex items-center space-x-2 cursor-pointer"
                >
                  <Landmark className="w-4 h-4 text-[var(--accent-gold)]" strokeWidth={1.75} />
                  <span>Xem dữ liệu báo cáo</span>
                </button>
              </div>
            </div>

            {/* Right 5 Cols: Live Lakehouse Spec Console Card */}
            <div className="lg:col-span-5">
              <div className="workstation-pane rounded-[4px] border border-[var(--border-hairline)] bg-[var(--bg-surface)]/95 overflow-hidden shadow-[0_18px_48px_-24px_rgba(0,0,0,0.65)]">
                <div className="px-4 py-2.5 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] flex items-center justify-between text-[11px] font-mono-tabular">
                  <div className="flex items-center space-x-2 text-[var(--text-primary)] font-semibold">
                    <Terminal className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" strokeWidth={1.75} />
                    <span>lakehouse.duckdb · read_only=true</span>
                  </div>
                  <span className="text-[10px] px-1.5 py-0.5 rounded-[2px] bg-emerald-500/15 text-[var(--bull-mint)] font-bold">
                    ONLINE
                  </span>
                </div>

                <div className="p-4 space-y-3 font-mono-tabular text-xs">
                  <div className="grid grid-cols-2 gap-2.5">
                    <div className="p-2.5 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
                      <div className="text-[10px] text-[var(--text-muted)] uppercase">Quy tắc nối bảng</div>
                      <div className="text-[var(--text-primary)] font-bold mt-0.5">As-Of Join (t_event &le; t_bar)</div>
                    </div>
                    <div className="p-2.5 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
                      <div className="text-[10px] text-[var(--text-muted)] uppercase">Độ trễ đánh giá</div>
                      <div className="text-[var(--bull-mint)] font-bold mt-0.5">Đẩy lùi 1 kỳ (t+1)</div>
                    </div>
                  </div>

                  <div className="p-3 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-hairline)] space-y-1.5 text-[11px]">
                    <div className="text-[var(--text-muted)] uppercase text-[10px] tracking-wider">
                      5 schema chính trong DuckDB
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[var(--accent-tangerine)]">mdm.banks</span>
                      <span className="text-[var(--text-secondary)]">17 HOSE · 2 HNX · 8 UPCoM</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[var(--accent-gold)]">silver.market_bars_clean</span>
                      <span className="text-[var(--text-secondary)]">Chuỗi giá đã làm sạch</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[var(--bull-mint)]">gold.ta_model_scorecard</span>
                      <span className="text-[var(--text-secondary)]">Kết quả kiểm định 65 mô hình</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sky-400">gold.fact_financial_statements</span>
                      <span className="text-[var(--text-secondary)]">Bảng số liệu theo quý/năm</span>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)] pt-1">
                    <span>Tiêu chí lọc nhiễu:</span>
                    <span className="text-[var(--text-primary)] font-semibold">SPA &lt; 0.1 · FDR &lt; 0.1 · PBO &lt; 0.5</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 3. METRIC STRIP */}
      <section id="metrics" className="border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] py-7">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-6">
            <div className="lg:border-r border-[var(--border-hairline)] pr-4">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                27
              </div>
              <div className="text-xs font-mono-tabular text-[var(--bull-mint)] mt-1 uppercase tracking-wider font-semibold">
                Mã ngân hàng
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">17 HOSE, 2 HNX và 8 UPCoM</p>
            </div>

            <div className="lg:border-r border-[var(--border-hairline)] pr-4">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                4 khung
              </div>
              <div className="text-xs font-mono-tabular text-[var(--accent-tangerine)] mt-1 uppercase tracking-wider font-semibold">
                Chuỗi thời gian trên web
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">15m, 1H, 1D và 1W (gộp từ 1D)</p>
            </div>

            <div className="lg:border-r border-[var(--border-hairline)] pr-4">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                65
              </div>
              <div className="text-xs font-mono-tabular text-[var(--accent-gold)] mt-1 uppercase tracking-wider font-semibold">
                Mô hình kiểm định
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">Hansen SPA, MCS 90%, FDR và PBO</p>
            </div>

            <div id="performance">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--bull-mint)] tracking-tight">
                DuckDB
              </div>
              <div className="text-xs font-mono-tabular text-[var(--bull-mint)] mt-1 uppercase tracking-wider font-semibold">
                Truy vấn tại chỗ
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">Đọc trực tiếp tệp cột Parquet ZSTD</p>
            </div>
          </div>
        </div>
      </section>

      {/* 4. MEDALLION ARCHITECTURE (Asymmetric 4 + 8 Stepped Flow) */}
      <section id="medallion" className="py-16 border-b border-[var(--border-hairline)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-start">
            <div className="lg:col-span-4 space-y-3">
              <span className="text-xs font-mono-tabular text-[var(--accent-tangerine)] uppercase tracking-widest font-semibold">
                QUY TRÌNH DỮ LIỆU
              </span>
              <h2 className="text-2xl sm:text-3xl font-extrabold text-[var(--text-primary)] tracking-tight text-balance">
                Luồng xử lý 3 tầng Medallion
              </h2>
              <p
                className="text-xs sm:text-sm text-[var(--text-secondary)] leading-relaxed"
                title="Separation of Compute & Storage, Point-in-Time As-Of Join"
              >
                Phần lưu trữ Parquet tách riêng khỏi phần truy vấn DuckDB. Dữ liệu đi qua ba bước làm sạch và giữ nguyên dấu thời gian công bố để không lẫn thông tin tương lai vào bài toán kiểm định.
              </p>
            </div>

            <div className="lg:col-span-8 space-y-4">
              {MEDALLION_STAGES.map((stage) => {
                const Icon = stage.icon
                return (
                  <div
                    key={stage.step}
                    className="workstation-pane rounded-[3px] p-5 border border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)]/45 transition-colors"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-2.5">
                      <div className="flex items-center space-x-3">
                        <span className={`px-2.5 py-1 rounded-[2px] border font-mono-tabular text-[11px] font-bold uppercase ${stage.accentClass}`}>
                          {stage.step} · {stage.tier}
                        </span>
                        <h3 className="text-sm sm:text-base font-bold text-[var(--text-primary)] font-mono-tabular">
                          {stage.title}
                        </h3>
                      </div>
                      <Icon className="w-4 h-4 text-[var(--text-muted)] shrink-0 hidden sm:block" strokeWidth={1.75} />
                    </div>
                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-3">
                      {stage.desc}
                    </p>
                    <div className="flex flex-wrap gap-4 pt-2.5 border-t border-[var(--border-hairline)] text-[11px] font-mono-tabular text-[var(--text-secondary)]">
                      {stage.tags.map((tag) => (
                        <span key={tag} className="inline-flex items-center space-x-1.5">
                          <CheckCircle2 className="w-3.5 h-3.5 text-[var(--bull-mint)]" strokeWidth={1.75} />
                          <span>{tag}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </section>

      {/* 5. 6 CORE TERMINAL MODULES (Asymmetric Bento Grid) */}
      <section id="modules" className="py-16 bg-[var(--bg-surface)] border-b border-[var(--border-hairline)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl mb-10">
            <span className="text-xs font-mono-tabular text-[var(--accent-tangerine)] uppercase tracking-widest font-semibold">
              CÁC PHÂN HỆ CHÍNH
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-[var(--text-primary)] mt-2 tracking-tight">
              6 trang chức năng
            </h2>
            <p className="text-xs sm:text-sm text-[var(--text-secondary)] mt-2 leading-relaxed">
              Mỗi trang đọc cùng một hệ thống Data Lakehouse: tổng quan toàn bộ 27 mã, biểu đồ chuỗi thời gian, so sánh tương quan giữa các mã, bảng số liệu theo kỳ, kiểm định 65 mô hình và dòng tin đã phân loại.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
            {/* Module 1: Overview (Col 7) */}
            <div
              onClick={onLaunchTerminal}
              className="md:col-span-7 workstation-pane rounded-[3px] p-5 hover:border-[var(--accent-tangerine)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/25">
                    <BarChart2 className="w-5 h-5" strokeWidth={1.75} />
                  </div>
                  <div>
                    <h3 className="font-bold text-base text-[var(--text-primary)] font-mono-tabular">
                      Tổng quan &amp; bảng số liệu 27 mã
                    </h3>
                    <p className="text-[11px] font-mono-tabular text-[var(--text-secondary)]">
                      Phân nhóm dữ liệu · Biểu đồ phân tán · Sắp xếp đa cột
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Lọc theo nhóm ngân hàng, xem biểu đồ phân tán giữa các chỉ số tổng hợp và sắp xếp bảng dữ liệu theo nhiều tiêu chí cùng lúc.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--accent-tangerine)] group-hover:translate-x-1 transition-transform">
                <span>Mở Tổng quan ngành</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" strokeWidth={1.75} />
              </div>
            </div>

            {/* Module 2: Verification Lab 65 Models (Col 5) */}
            <div
              onClick={onLaunchTerminal}
              className="md:col-span-5 workstation-pane rounded-[3px] p-5 hover:border-[var(--bull-mint)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-emerald-500/10 text-[var(--bull-mint)] border border-emerald-500/25">
                    <FlaskConical className="w-5 h-5" strokeWidth={1.75} />
                  </div>
                  <div>
                    <h3 className="font-bold text-base text-[var(--text-primary)] font-mono-tabular">
                      Kiểm định 65 mô hình toán học
                    </h3>
                    <p className="text-[11px] font-mono-tabular text-[var(--text-secondary)]">
                      Hansen SPA · FDR · PBO · Diebold-Mariano
                    </p>
                  </div>
                </div>
                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                      Chạy kiểm định giả thuyết trên chuỗi thời gian với độ trễ 1 kỳ (t+1), có xét chi phí giao dịch giả định và đối chiếu sai số dự báo Walk-Forward.
                    </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--bull-mint)] group-hover:translate-x-1 transition-transform">
                <span>Vào trang Kiểm định</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" strokeWidth={1.75} />
              </div>
            </div>

            {/* Module 3: Technical Analysis (Col 4) */}
            <div
              onClick={onLaunchTerminal}
              className="md:col-span-4 workstation-pane rounded-[3px] p-5 hover:border-[var(--bull-mint)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-emerald-500/10 text-[var(--bull-mint)] border border-emerald-500/25">
                    <LineChart className="w-5 h-5" strokeWidth={1.75} />
                  </div>
                  <div>
                    <h3 className="font-bold text-sm text-[var(--text-primary)] font-mono-tabular">
                      Biểu đồ chuỗi thời gian
                    </h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">
                      Khung 15m, 1H, 1D, 1W · EMA, RSI, MACD
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Xem biểu đồ nến bốn khung thời gian kèm khối lượng, đường trung bình trượt và các chỉ số thống kê của từng mã.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--bull-mint)] group-hover:translate-x-1 transition-transform">
                <span>Mở Phân tích mã</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" strokeWidth={1.75} />
              </div>
            </div>

            {/* Module 4: Peer Comparison (Col 8) */}
            <div
              onClick={onLaunchTerminal}
              className="md:col-span-8 workstation-pane rounded-[3px] p-5 hover:border-[var(--accent-gold)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-[var(--accent-gold)]/10 text-[var(--accent-gold)] border border-[var(--accent-gold)]/25">
                    <GitCompare className="w-5 h-5" strokeWidth={1.75} />
                  </div>
                  <div>
                    <h3 className="font-bold text-sm text-[var(--text-primary)] font-mono-tabular">
                      So sánh &amp; ma trận tương quan
                    </h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">
                      Chuẩn hóa mốc 100 · Mức giảm cực đại · Hệ số Pearson
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Đặt 2 đến 5 mã cạnh nhau trên cùng hệ quy chiếu mốc 100, so sánh các chỉ số định kỳ, mức sụt giảm lớn nhất từ đỉnh và ma trận tương quan lợi suất.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--accent-gold)] group-hover:translate-x-1 transition-transform">
                <span>Mở So sánh ngân hàng</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" strokeWidth={1.75} />
              </div>
            </div>

            {/* Module 5: Financial Statements (Col 6) */}
            <div
              onClick={onExploreFinancials}
              className="md:col-span-6 workstation-pane rounded-[3px] p-5 hover:border-[var(--accent-tangerine)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/25">
                    <ShieldCheck className="w-5 h-5" strokeWidth={1.75} />
                  </div>
                  <div>
                    <h3 className="font-bold text-sm text-[var(--text-primary)] font-mono-tabular">
                      Bảng báo cáo &amp; đối chiếu nguồn
                    </h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">
                      Dữ liệu chuẩn hóa theo kỳ quý và năm
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Tra cứu dữ liệu các bảng báo cáo đã chuẩn hóa theo kỳ, xuất tệp Excel và đối chiếu lại với thông tin kiểm toán từ tệp PDF gốc.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--accent-tangerine)] group-hover:translate-x-1 transition-transform">
                <span>Tra cứu báo cáo</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" strokeWidth={1.75} />
              </div>
            </div>

            {/* Module 6: News & Event Study (Col 6) */}
            <div
              onClick={onExploreNews}
              className="md:col-span-6 workstation-pane rounded-[3px] p-5 hover:border-[var(--bull-mint)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-emerald-500/10 text-[var(--bull-mint)] border border-emerald-500/25">
                    <Newspaper className="w-5 h-5" strokeWidth={1.75} />
                  </div>
                  <div>
                    <h3 className="font-bold text-sm text-[var(--text-primary)] font-mono-tabular">
                      Tin tức &amp; phân loại chủ đề
                    </h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">
                      Đã lọc trùng · Gắn mã và chủ đề tự động
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Tìm kiếm bài viết theo mã ngân hàng, nhóm chủ đề và khoảng thời gian; các tin không liên quan được tách riêng sang bảng cách ly.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--bull-mint)] group-hover:translate-x-1 transition-transform">
                <span>Xem dòng tin</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" strokeWidth={1.75} />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 6. CALL TO ACTION SECTION (Editorial Split) */}
      <section className="py-14">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="max-w-2xl">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-[var(--text-primary)] tracking-tight">
              Xem dữ liệu trực tiếp
            </h2>
            <p className="text-xs sm:text-sm text-[var(--text-secondary)] mt-2 font-normal">
              Truy cập toàn bộ bảng dữ liệu, biểu đồ và kết quả kiểm định của 27 mã ngân hàng.
            </p>
          </div>
          <button
            type="button"
            onClick={onLaunchTerminal}
            className="px-7 py-3.5 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-mono-tabular font-bold text-sm transition-all inline-flex items-center space-x-2.5 cursor-pointer shrink-0 w-fit"
          >
            <span>Mở trang phân tích</span>
            <ArrowRight className="w-4 h-4" strokeWidth={1.75} />
          </button>
        </div>
      </section>

      {/* 7. FOOTER */}
      <footer className="border-t border-[var(--border-hairline)] bg-[var(--bg-surface)] py-9 text-xs text-[var(--text-secondary)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 md:grid-cols-12 gap-6">
          {/* Column 1: Brand & Academic Disclaimer */}
          <div className="md:col-span-5 space-y-2.5">
            <div className="flex flex-wrap items-center gap-2 font-mono-tabular">
              <BrandLogo className="w-4 h-4 text-[var(--text-primary)] shrink-0" />
              <span className="font-semibold text-[var(--text-primary)]">VN Bank Lakehouse</span>
              <span>·</span>
              <span>Data Lakehouse ngành ngân hàng Việt Nam</span>
            </div>
            <p className="text-[11px] leading-relaxed text-[var(--text-muted)] max-w-md">
              Dữ liệu và kết quả kiểm định phục vụ mục đích nghiên cứu học thuật và phân tích kỹ thuật, không phải khuyến nghị đầu tư tài chính.
            </p>
          </div>

          {/* Column 2: Author & Stack */}
          <div className="md:col-span-4 space-y-2">
            <div className="text-[10px] font-mono-tabular uppercase tracking-wider font-bold text-[var(--text-muted)]">
              Tác giả &amp; Mã nguồn
            </div>
            <div className="text-xs text-[var(--text-primary)] font-semibold">
              {AUTHOR_NAME}{' '}
              <span className="font-mono-tabular font-normal text-[var(--text-secondary)]">
                ({AUTHOR_HANDLE}) · {AUTHOR_CONTEXT}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono-tabular">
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
              <span className="text-[var(--text-muted)]">·</span>
              <span className="text-[var(--text-muted)]">DuckDB · MinIO S3 · PySpark · React 19</span>
            </div>
          </div>

          {/* Column 3: Contact & Feedback */}
          <div className="md:col-span-3 space-y-2">
            <div className="text-[10px] font-mono-tabular uppercase tracking-wider font-bold text-[var(--text-muted)]">
              Liên hệ &amp; Góp ý
            </div>
            <div className="space-y-1.5 font-mono-tabular text-[11px]">
              <div>
                <a
                  href={`mailto:${AUTHOR_EMAIL}`}
                  className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] hover:text-[var(--accent-tangerine)] transition-colors"
                >
                  <Mail className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>{AUTHOR_EMAIL}</span>
                </a>
              </div>
              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                <a
                  href={FEEDBACK_FORM_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[3px] bg-[var(--accent-tangerine)]/12 border border-[var(--accent-tangerine)]/35 text-[var(--accent-tangerine)] hover:bg-[var(--accent-tangerine)] hover:text-white dark:hover:text-[#090d11] font-semibold transition-colors"
                >
                  <MessageSquareText className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Góp ý qua Google Form</span>
                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                </a>
                {onOpenAboutFeedback && (
                  <button
                    type="button"
                    onClick={onOpenAboutFeedback}
                    className="inline-flex items-center px-2.5 py-1 rounded-[3px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors cursor-pointer"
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
