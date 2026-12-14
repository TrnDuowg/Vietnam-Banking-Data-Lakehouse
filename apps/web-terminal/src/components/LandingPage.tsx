import React from 'react'
import {
  Compass,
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
} from 'lucide-react'

interface LandingPageProps {
  onLaunchTerminal: () => void
  onExploreFinancials: () => void
  onExploreNews: () => void
}

const MEDALLION_STAGES = [
  {
    step: '01',
    tier: 'BRONZE LAYER',
    title: 'Lưu trữ dữ liệu thô nguyên trạng',
    desc: 'Tiếp nhận dữ liệu giao dịch OHLCV, tệp PDF BCTC kiểm toán và dòng tin tức tài chính vào vùng lưu trữ bất biến (Append-only) trên MinIO S3 định dạng Parquet.',
    tags: ['MinIO S3 + Parquet ZSTD', '691.200+ bản ghi thô'],
    accentClass: 'text-[var(--accent-tangerine)] border-[var(--accent-tangerine)]/35 bg-[var(--accent-tangerine)]/10',
    icon: Database,
  },
  {
    step: '02',
    tier: 'SILVER LAYER',
    title: 'Chuẩn hóa & khóa mốc thời gian công bố',
    desc: 'Áp dụng Point-in-Time As-Of Join (t_event <= t_bar) để triệt tiêu sai lệch nhìn trước tương lai, chuẩn hóa BCTC theo Thông tư 49/NHNN và chạy cổng kiểm định 5 lớp.',
    tags: ['Point-in-Time As-Of Join', '165.900+ dòng BCTC chuẩn'],
    accentClass: 'text-[var(--accent-gold)] border-[var(--accent-gold)]/35 bg-[var(--accent-gold)]/10',
    icon: Layers,
  },
  {
    step: '03',
    tier: 'GOLD LAYER',
    title: 'Kho đặc trưng & Động cơ kiểm định định lượng',
    desc: 'Tổng hợp bảng sao đa chiều, tính sẵn chỉ số CAMELS, ma trận tương quan và chạy kiểm định thống kê 65 mô hình chuỗi thời gian (Hansen SPA, MCS 90%, FDR, CSCV PBO).',
    tags: ['DuckDB OLAP < 35ms', '65 mô hình kiểm định T+1'],
    accentClass: 'text-[var(--bull-mint)] border-emerald-500/35 bg-emerald-500/10',
    icon: Cpu,
  },
] as const

export const LandingPage: React.FC<LandingPageProps> = ({
  onLaunchTerminal,
  onExploreFinancials,
  onExploreNews,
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
            <div className="w-9 h-9 rounded-[2px] bg-[var(--accent-tangerine)]/15 border border-[var(--accent-tangerine)]/40 flex items-center justify-center text-[var(--accent-tangerine)]">
              <Compass className="w-5 h-5" strokeWidth={1.75} />
            </div>
            <div>
              <span className="font-bold text-base tracking-tight font-mono-tabular text-[var(--text-primary)] flex items-center space-x-1.5">
                <span>VietBank</span>
                <span className="text-[var(--accent-tangerine)]">Lakehouse</span>
              </span>
              <div className="text-[10px] font-mono-tabular text-[var(--text-secondary)] tracking-wider uppercase -mt-0.5">
                Banking Quant Terminal
              </div>
            </div>
          </button>

          <nav className="hidden md:flex items-center space-x-8 text-xs font-mono-tabular text-[var(--text-secondary)]">
            <a href="#metrics" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Quy mô dữ liệu
            </a>
            <a href="#medallion" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Kiến trúc 3 tầng
            </a>
            <a href="#modules" className="hover:text-[var(--accent-tangerine)] transition-colors">
              6 Phân hệ
            </a>
          </nav>

          <div className="flex items-center space-x-3">
            <button
              type="button"
              onClick={onLaunchTerminal}
              className="px-4 py-2 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-mono-tabular font-bold text-xs transition-all flex items-center space-x-1.5 cursor-pointer"
            >
              <span>Vào Terminal</span>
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
                <span>27 ngân hàng niêm yết • Dữ liệu thị trường thực tế 2006–2026</span>
              </div>

              <h1 className="text-3xl sm:text-5xl lg:text-[3.35rem] font-extrabold tracking-[-0.03em] text-[var(--text-primary)] leading-[1.08] text-balance">
                Hồ dữ liệu &amp; Bàn làm việc{' '}
                <span className="text-[var(--accent-tangerine)] block sm:inline">
                  Phân Tích 27 Ngân Hàng Niêm Yết
                </span>
              </h1>

              <p className="text-sm sm:text-base text-[var(--text-secondary)] max-w-[62ch] leading-relaxed font-normal">
                Hợp nhất <strong className="text-[var(--text-primary)] font-mono-tabular">289,400+</strong> thanh giá lịch sử trên 7 khung thời gian,{' '}
                <strong className="text-[var(--text-primary)] font-mono-tabular">165,900+</strong> dòng BCTC chuẩn hóa theo Thông tư 49 và{' '}
                <strong className="text-[var(--text-primary)] font-mono-tabular">65</strong> mô hình kiểm định thống kê trên động cơ{' '}
                <strong className="text-[var(--bull-mint)] font-mono-tabular">DuckDB OLAP</strong> phản hồi dưới{' '}
                <strong className="text-[var(--bull-mint)] font-mono-tabular">35ms</strong>.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={onLaunchTerminal}
                  className="px-6 py-3 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-mono-tabular font-bold text-sm transition-all flex items-center space-x-2 cursor-pointer group"
                >
                  <span>Vào terminal phân tích</span>
                  <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" strokeWidth={1.75} />
                </button>

                <button
                  type="button"
                  onClick={onExploreFinancials}
                  className="px-5 py-3 rounded-[3px] bg-[var(--bg-surface)] hover:bg-[var(--bg-elevated)] active:scale-[0.98] text-[var(--text-primary)] border border-[var(--border-hairline)] font-mono-tabular font-semibold text-sm transition-all flex items-center space-x-2 cursor-pointer"
                >
                  <Landmark className="w-4 h-4 text-[var(--accent-gold)]" strokeWidth={1.75} />
                  <span>Khám phá BCTC &amp; Kiểm toán</span>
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
                      <div className="text-[10px] text-[var(--text-muted)] uppercase">Chuẩn nối đa nguồn</div>
                      <div className="text-[var(--text-primary)] font-bold mt-0.5">As-Of Join (t_ev &le; t_bar)</div>
                    </div>
                    <div className="p-2.5 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
                      <div className="text-[10px] text-[var(--text-muted)] uppercase">Độ trễ kiểm định</div>
                      <div className="text-[var(--bull-mint)] font-bold mt-0.5">T+1 · Ma sát 0.35%</div>
                    </div>
                  </div>

                  <div className="p-3 rounded-[2px] bg-[var(--bg-canvas)] border border-[var(--border-hairline)] space-y-1.5 text-[11px]">
                    <div className="text-[var(--text-muted)] uppercase text-[10px] tracking-wider">
                      5 Schema DuckDB chuẩn hóa
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[var(--accent-tangerine)]">mdm.banks</span>
                      <span className="text-[var(--text-secondary)]">18 HOSE · 2 HNX · 7 UPCoM</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[var(--accent-gold)]">silver.market_bars_clean</span>
                      <span className="text-[var(--text-secondary)]">289,420 thanh giá</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[var(--bull-mint)]">gold.ta_model_scorecard</span>
                      <span className="text-[var(--text-secondary)]">126,360 kết quả (65 mô hình)</span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-sky-400">gold.fact_financial_statements</span>
                      <span className="text-[var(--text-secondary)]">165,976 dòng BCTC</span>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)] pt-1">
                    <span>Kiểm định đa giả thuyết:</span>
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
                Ngân Hàng Niêm Yết
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">18 HOSE, 2 HNX &amp; 7 UPCoM</p>
            </div>

            <div className="lg:border-r border-[var(--border-hairline)] pr-4">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                289,400+
              </div>
              <div className="text-xs font-mono-tabular text-[var(--accent-tangerine)] mt-1 uppercase tracking-wider font-semibold">
                Thanh Giá Lịch Sử
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">7 khung thời gian (2006–2026)</p>
            </div>

            <div className="lg:border-r border-[var(--border-hairline)] pr-4">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                65
              </div>
              <div className="text-xs font-mono-tabular text-[var(--accent-gold)] mt-1 uppercase tracking-wider font-semibold">
                Mô Hình Kiểm Định
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">Hansen SPA, MCS 90%, FDR &amp; PBO</p>
            </div>

            <div id="performance">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--bull-mint)] tracking-tight">
                &lt; 35ms
              </div>
              <div className="text-xs font-mono-tabular text-[var(--bull-mint)] mt-1 uppercase tracking-wider font-semibold">
                Tốc Độ Truy Vấn OLAP
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">DuckDB đọc trực tiếp Parquet ZSTD</p>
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
                KIẾN TRÚC HỒ DỮ LIỆU
              </span>
              <h2 className="text-2xl sm:text-3xl font-extrabold text-[var(--text-primary)] tracking-tight text-balance">
                Quy Trình Xử Lý Medallion 3 Tầng
              </h2>
              <p
                className="text-xs sm:text-sm text-[var(--text-secondary)] leading-relaxed"
                title="Separation of Compute & Storage — Point-in-Time As-Of Join"
              >
                Tách biệt lớp lưu trữ Parquet trên MinIO S3 khỏi lớp tính toán DuckDB. Dữ liệu đi qua 3 tầng tinh lọc và khóa chặt mốc thời gian công bố để không bị rò rỉ dữ liệu tương lai.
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
              CẤU TRÚC PHÂN HỆ
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-[var(--text-primary)] mt-2 tracking-tight">
              6 Phân Hệ Nghiệp Vụ Trong Một Terminal
            </h2>
            <p className="text-xs sm:text-sm text-[var(--text-secondary)] mt-2 leading-relaxed">
              Bố cục mật độ cao cho tra cứu nhanh: tổng quan ngành, đồ thị kỹ thuật, so sánh ngân hàng, BCTC chuẩn hóa, kiểm định thống kê 65 mô hình và dòng tin tức.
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
                      Tổng Quan Ngành &amp; Bảng Xếp Hạng
                    </h3>
                    <p className="text-[11px] font-mono-tabular text-[var(--text-secondary)]">
                      Vốn hóa toàn ngành • Bộ lọc động • Bảng 27 mã
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Theo dõi diễn biến toàn hệ thống với bộ lọc nhóm (Quốc doanh, Tư nhân, Quy mô vừa &amp; nhỏ), biểu đồ P/B so với ROE và bảng xếp hạng 14 chỉ số tài chính.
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
                      Kiểm Định 65 Mô Hình Toán Học
                    </h3>
                    <p className="text-[11px] font-mono-tabular text-[var(--text-secondary)]">
                      Hansen SPA • FDR • PBO • Diebold-Mariano
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Kiểm định giả thuyết chuỗi thời gian với độ trễ t+1, ma sát 0.35%, đối chứng Walk-Forward và đánh giá công thức tự viết qua AST Formula Studio.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--bull-mint)] group-hover:translate-x-1 transition-transform">
                <span>Vào phòng kiểm định</span>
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
                      Phân Tích Mã &amp; Chỉ Báo
                    </h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">
                      Đồ thị nến • EMA, RSI, MACD • Định giá P/B
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Biểu đồ nến OHLCV nhiều khung thời gian kèm khối lượng, độ biến động quy năm và mô phỏng định giá.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--bull-mint)] group-hover:translate-x-1 transition-transform">
                <span>Mở phân tích mã</span>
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
                      So Sánh Cùng Ngành Ngân Hàng
                    </h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">
                      6 trụ cột CAMELS • Quy chuẩn mốc 100 • Độ sụt giảm từ đỉnh • Ma trận tương quan
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Đối chiếu 2 đến 5 ngân hàng theo 6 trụ cột CAMELS, diễn biến giá quy về mốc 100, mức giảm giá tối đa từ đỉnh và ma trận tương quan Pearson.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--accent-gold)] group-hover:translate-x-1 transition-transform">
                <span>So sánh cặp mã</span>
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
                      BCTC &amp; Thuyết minh Kiểm toán
                    </h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">
                      Tài liệu PDF &amp; Chuẩn Thông tư 49/NHNN
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Phân tích bảng cân đối kế toán, kết quả kinh doanh dạng thác nước và đối chiếu ý kiến kiểm toán từ báo cáo tài chính đã công bố.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--accent-tangerine)] group-hover:translate-x-1 transition-transform">
                <span>Tra cứu Báo cáo</span>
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
                      Tin Tức &amp; Dòng Sự Kiện Ngành
                    </h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">
                      17,000+ Bài viết lọc sạch • Phân loại chủ đề
                    </p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Tổng hợp tin tức kinh tế tài chính theo từng mã ngân hàng, phân loại theo nhóm chủ đề và theo dõi diễn biến thị trường liên ngân hàng.
                </p>
              </div>
              <div className="mt-auto flex items-center text-xs font-mono-tabular text-[var(--bull-mint)] group-hover:translate-x-1 transition-transform">
                <span>Xem Dòng Tin</span>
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
              Truy Cập Trực Tiếp Hệ Thống Dữ Liệu Ngân Hàng
            </h2>
            <p className="text-xs sm:text-sm text-[var(--text-secondary)] mt-2 font-normal">
              Khai thác toàn bộ bảng số liệu, đồ thị và kết quả kiểm định của 27 ngân hàng thương mại Việt Nam từ kho dữ liệu DuckDB.
            </p>
          </div>
          <button
            type="button"
            onClick={onLaunchTerminal}
            className="px-7 py-3.5 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.98] text-white dark:text-[#090d11] font-mono-tabular font-bold text-sm transition-all inline-flex items-center space-x-2.5 cursor-pointer shrink-0 w-fit"
          >
            <span>Khởi chạy VietBank Terminal Ngay</span>
            <ArrowRight className="w-4 h-4" strokeWidth={1.75} />
          </button>
        </div>
      </section>

      {/* 7. FOOTER */}
      <footer className="border-t border-[var(--border-hairline)] bg-[var(--bg-surface)] py-7 text-xs font-mono-tabular text-[var(--text-secondary)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center space-x-2">
            <Compass className="w-4 h-4 text-[var(--accent-tangerine)]" strokeWidth={1.75} />
            <span className="font-semibold text-[var(--text-primary)]">VietBank Financial Lakehouse</span>
            <span>•</span>
            <span>Terminal Dữ liệu Ngân hàng</span>
          </div>

          <div className="text-[11px] text-center sm:text-right">
            Hệ thống dữ liệu DuckDB, MinIO S3, PySpark và React 19.
          </div>
        </div>
      </footer>
    </div>
  )
}
