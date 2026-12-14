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
  CheckCircle2
} from 'lucide-react'

interface LandingPageProps {
  onLaunchTerminal: () => void
  onExploreFinancials: () => void
  onExploreNews: () => void
}

export const LandingPage: React.FC<LandingPageProps> = ({
  onLaunchTerminal,
  onExploreFinancials,
  onExploreNews,
}) => {
  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] font-sans selection:bg-[var(--accent-tangerine)]/25 selection:text-[var(--accent-tangerine)]">
      {/* 1. TOP ANNOUNCEMENT & NAVIGATION */}
      <header className="border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]/90 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center space-x-3 cursor-pointer" onClick={onLaunchTerminal}>
            <div className="w-10 h-10 rounded-[2px] bg-[var(--accent-tangerine)]/15 border border-[var(--accent-tangerine)]/40 flex items-center justify-center text-[var(--accent-tangerine)]">
              <Compass className="w-5 h-5" />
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
          </div>

          <nav className="hidden md:flex items-center space-x-8 text-xs font-mono-tabular text-[var(--text-secondary)]">
            <a href="#medallion" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Kiến trúc Medallion
            </a>
            <a href="#metrics" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Dữ liệu Định lượng
            </a>
            <a href="#modules" className="hover:text-[var(--accent-tangerine)] transition-colors">
              5 Phân hệ Terminal
            </a>
            <a href="#performance" className="hover:text-[var(--accent-tangerine)] transition-colors">
              Hiệu năng DuckDB
            </a>
          </nav>

          <div className="flex items-center space-x-3">
            <button
              type="button"
              onClick={onLaunchTerminal}
              className="px-4 py-2 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 text-white dark:text-[#090d11] font-mono-tabular font-bold text-xs transition-colors flex items-center space-x-1.5 cursor-pointer"
            >
              <span>Vào Terminal</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </header>

      {/* 2. HERO SECTION */}
      <section className="relative pt-16 pb-20 border-b border-[var(--border-hairline)]">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 text-center relative z-10">
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--accent-tangerine)] font-mono-tabular text-xs mb-6">
            <span className="w-2 h-2 rounded-[1px] bg-[var(--bull-mint)]" />
            <span>Hệ thống dữ liệu định lượng 27 ngân hàng Việt Nam</span>
          </div>

          <h1 className="text-3xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight text-[var(--text-primary)] leading-[1.15] mb-6">
            Hồ dữ liệu &amp; Bàn làm việc <br />
            <span className="text-[var(--accent-tangerine)]">
              Phân Tích 27 Ngân Hàng Niêm Yết
            </span>
          </h1>

          <p className="text-sm sm:text-base text-[var(--text-secondary)] max-w-3xl mx-auto leading-relaxed mb-10 font-normal">
            Hợp nhất <strong className="text-[var(--text-primary)] font-mono-tabular">280,000+</strong> bản ghi nến giá lịch sử,{' '}
            <strong className="text-[var(--text-primary)] font-mono-tabular">12,000+</strong> hồ sơ BCTC chuẩn hóa và{' '}
            <strong className="text-[var(--text-primary)] font-mono-tabular">57,000+</strong> bản tin tài chính qua bộ lọc NLP.
            Động cơ truy vấn <strong className="text-[var(--bull-mint)] font-mono-tabular">DuckDB OLAP</strong> phản hồi dưới{' '}
            <strong className="text-[var(--bull-mint)] font-mono-tabular">35ms</strong>.
          </p>

          <div className="flex flex-wrap items-center justify-center gap-4">
            <button
              type="button"
              onClick={onLaunchTerminal}
              className="px-6 py-3 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 text-white dark:text-[#090d11] font-mono-tabular font-bold text-sm transition-colors flex items-center space-x-2 cursor-pointer group"
            >
              <span>Vào terminal phân tích</span>
              <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
            </button>

            <button
              type="button"
              onClick={onExploreFinancials}
              className="px-6 py-3 rounded-[3px] bg-[var(--bg-surface)] hover:bg-[var(--bg-elevated)] text-[var(--text-primary)] border border-[var(--border-hairline)] font-mono-tabular font-semibold text-sm transition-colors flex items-center space-x-2 cursor-pointer"
            >
              <Landmark className="w-4 h-4 text-[var(--accent-gold)]" />
              <span>Khám phá BCTC & Kiểm toán</span>
            </button>
          </div>
        </div>
      </section>

      {/* 3. LIVE METRIC COUNTERS BAR */}
      <section id="metrics" className="border-b border-[var(--border-hairline)] bg-[var(--bg-surface)] py-8 relative">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-6 text-center">
            <div className="border-r last:border-r-0 border-[var(--border-hairline)] p-3">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                27
              </div>
              <div className="text-xs font-mono-tabular text-[var(--bull-mint)] mt-1 uppercase tracking-wider font-semibold">
                Ngân Hàng Niêm Yết
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">HOSE, HNX &amp; UPCoM</p>
            </div>

            <div className="border-r last:border-r-0 border-[var(--border-hairline)] p-3">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                280,000+
              </div>
              <div className="text-xs font-mono-tabular text-[var(--accent-tangerine)] mt-1 uppercase tracking-wider font-semibold">
                Bản Ghi Nến Giá
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">Chuỗi lịch sử 20 năm (2006 - 2026)</p>
            </div>

            <div className="border-r last:border-r-0 border-[var(--border-hairline)] p-3">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--text-primary)] tracking-tight">
                57,000+
              </div>
              <div className="text-xs font-mono-tabular text-[var(--accent-gold)] mt-1 uppercase tracking-wider font-semibold">
                Bản Tin Tinh Lọc NLP
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">Sàng lọc từ nguồn báo tài chính</p>
            </div>

            <div id="performance" className="p-3">
              <div className="text-3xl sm:text-4xl font-extrabold font-mono-tabular text-[var(--bull-mint)] tracking-tight">
                &lt; 35ms
              </div>
              <div className="text-xs font-mono-tabular text-[var(--bull-mint)] mt-1 uppercase tracking-wider font-semibold">
                Tốc Độ Truy Vấn OLAP
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">Truy vấn DuckDB trực tiếp trên Parquet</p>
            </div>
          </div>
        </div>
      </section>

      {/* 4. MEDALLION LAKEHOUSE ARCHITECTURE */}
      <section id="medallion" className="py-16 relative">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-3xl mx-auto mb-12">
            <span className="text-xs font-mono-tabular text-[var(--accent-tangerine)] uppercase tracking-widest font-semibold">
              KIẾN TRÚC HỒ DỮ LIỆU
            </span>
            <h2 className="text-2xl sm:text-4xl font-extrabold text-[var(--text-primary)] mt-2 tracking-tight">
              Quy Trình Xử Lý Medallion 3 Tầng
            </h2>
            <p
              className="text-xs sm:text-sm text-[var(--text-secondary)] mt-3 font-normal"
              title="Separation of Compute & Storage — Point-in-Time As-Of Join"
            >
              Dữ liệu được lưu tách riêng khỏi phần tính toán, làm sạch qua 3 bước và khóa đúng giờ công bố để không bị sai lệch nhìn trước tương lai.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {/* Bronze Layer */}
            <div className="workstation-pane rounded-[2px] p-5 relative overflow-hidden hover:border-[var(--accent-tangerine)]/50 transition-colors">
              <div className="flex items-center justify-between mb-4">
                <span className="px-2.5 py-1 rounded-[2px] bg-[var(--accent-tangerine)]/15 border border-[var(--accent-tangerine)]/30 text-[var(--accent-tangerine)] font-mono-tabular text-xs font-bold uppercase">
                  BRONZE LAYER
                </span>
                <Database className="w-5 h-5 text-[var(--accent-tangerine)]" />
              </div>
              <h3 className="text-base font-bold text-[var(--text-primary)] mb-2 font-mono-tabular">Hồ Dữ Liệu Thô (Raw Ingestion)</h3>
              <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                Lưu trữ nguyên trạng trên MinIO S3 và định dạng Parquet. Tiếp nhận dữ liệu giao dịch từ sàn, tệp PDF báo cáo tài chính và tin tức tài chính gốc.
              </p>
              <ul className="text-[11px] font-mono-tabular text-[var(--text-secondary)] space-y-1.5 pt-3 border-t border-[var(--border-hairline)]">
                <li className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
                  <span>Lưu trữ bất biến (Append-only)</span>
                </li>
                <li className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
                  <span>MinIO S3 Compatible Storage</span>
                </li>
              </ul>
            </div>

            {/* Silver Layer */}
            <div className="workstation-pane rounded-[2px] p-5 relative overflow-hidden hover:border-[var(--accent-gold)]/50 transition-colors">
              <div className="flex items-center justify-between mb-4">
                <span className="px-2.5 py-1 rounded-[2px] bg-[var(--accent-gold)]/15 border border-[var(--accent-gold)]/30 text-[var(--accent-gold)] font-mono-tabular text-xs font-bold uppercase">
                  SILVER LAYER
                </span>
                <Layers className="w-5 h-5 text-[var(--accent-gold)]" />
              </div>
              <h3 className="text-base font-bold text-[var(--text-primary)] mb-2 font-mono-tabular">Dữ Liệu Chuẩn Hóa (Cleansed)</h3>
              <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                Làm sạch và gắn mốc thời gian công bố (Point-in-Time As-Of Join). Chuẩn hóa BCTC theo hệ thống tài khoản Ngân hàng Nhà nước và đối chiếu hồ sơ kiểm toán.
              </p>
              <ul className="text-[11px] font-mono-tabular text-[var(--text-secondary)] space-y-1.5 pt-3 border-t border-[var(--border-hairline)]">
                <li className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[var(--accent-gold)]" />
                  <span>Chống sai lệch Lookahead Bias</span>
                </li>
                <li className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[var(--accent-gold)]" />
                  <span>Cổng kiểm định chất lượng 5 lớp</span>
                </li>
              </ul>
            </div>

            {/* Gold Layer */}
            <div className="workstation-pane rounded-[2px] p-5 relative overflow-hidden hover:border-[var(--bull-mint)]/50 transition-colors">
              <div className="flex items-center justify-between mb-4">
                <span className="px-2.5 py-1 rounded-[2px] bg-emerald-500/15 border border-emerald-500/30 text-[var(--bull-mint)] font-mono-tabular text-xs font-bold uppercase">
                  GOLD LAYER
                </span>
                <Cpu className="w-5 h-5 text-[var(--bull-mint)]" />
              </div>
              <h3 className="text-base font-bold text-[var(--text-primary)] mb-2 font-mono-tabular">Chỉ Số Định Lượng (Quant Mart)</h3>
              <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                Tính toán sẵn các tham số định lượng: Sharpe, Beta, Max Drawdown, định giá P/B so với ROE, ma trận tương quan và bảng xếp hạng 27 ngân hàng.
              </p>
              <ul className="text-[11px] font-mono-tabular text-[var(--text-secondary)] space-y-1.5 pt-3 border-t border-[var(--border-hairline)]">
                <li className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[var(--bull-mint)]" />
                  <span>Columnar Vectorized Aggregation</span>
                </li>
                <li className="flex items-center space-x-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[var(--bull-mint)]" />
                  <span>DuckDB Fast Serving &lt; 35ms</span>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      {/* 5. 5 CORE TERMINAL MODULES (Interactive Bento Grid) */}
      <section id="modules" className="py-16 border-t border-[var(--border-hairline)] bg-[var(--bg-surface)]">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-3xl mx-auto mb-12">
            <span className="text-xs font-mono-tabular text-[var(--accent-tangerine)] uppercase tracking-widest font-semibold">
              CẤU TRÚC PHÂN HỆ
            </span>
            <h2 className="text-2xl sm:text-4xl font-extrabold text-[var(--text-primary)] mt-2 tracking-tight">
              5 Phân Hệ Phân Tích Trong Một Bàn Làm Việc
            </h2>
            <p className="text-xs sm:text-sm text-[var(--text-secondary)] mt-3 font-normal">
              Giao diện Terminal mật độ thông tin cao, phục vụ theo dõi danh sách mã, kỹ thuật, đối chuẩn, báo cáo tài chính và dòng tin tức.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
            {/* Card 1: Overview Cockpit (Col 7) */}
            <div
              onClick={onLaunchTerminal}
              className="md:col-span-7 workstation-pane rounded-[2px] p-5 hover:border-[var(--accent-tangerine)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/25">
                    <BarChart2 className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="font-bold text-base text-[var(--text-primary)] font-mono-tabular">Tổng Quan Thị Trường &amp; Bảng Xếp Hạng</h3>
                    <p className="text-[11px] font-mono-tabular text-[var(--text-secondary)]">Chỉ số toàn ngành • Slicers động • Bảng lọc 27 mã</p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Theo dõi diễn biến toàn hệ thống với bộ lọc nhóm (Quốc doanh, Tư nhân, Theo vốn hóa), biểu đồ định giá P/B so với ROE và bảng xếp hạng 14 cột số liệu.
                </p>
              </div>
              <div className="flex items-center text-xs font-mono-tabular text-[var(--accent-tangerine)] group-hover:translate-x-1 transition-transform">
                <span>Mở màn hình Tổng quan</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" />
              </div>
            </div>

            {/* Card 2: Technical Charting (Col 5) */}
            <div
              onClick={onLaunchTerminal}
              className="md:col-span-5 workstation-pane rounded-[2px] p-5 hover:border-[var(--bull-mint)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-emerald-500/10 text-[var(--bull-mint)] border border-emerald-500/25">
                    <LineChart className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="font-bold text-base text-[var(--text-primary)] font-mono-tabular">Phân Tích Mã &amp; Chỉ Báo</h3>
                    <p className="text-[11px] font-mono-tabular text-[var(--text-secondary)]">Đồ thị nến • EMA, RSI, MACD • Định giá P/B</p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Biểu đồ nến OHLCV nhiều khung thời gian kèm khối lượng giao dịch, chỉ số định lượng và thanh theo dõi phiên tăng giảm.
                </p>
              </div>
              <div className="flex items-center text-xs font-mono-tabular text-[var(--bull-mint)] group-hover:translate-x-1 transition-transform">
                <span>Mở phân tích kỹ thuật</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" />
              </div>
            </div>

            {/* Card 3: Peer Comparison (Col 4) */}
            <div
              onClick={onLaunchTerminal}
              className="md:col-span-4 workstation-pane rounded-[2px] p-5 hover:border-[var(--accent-gold)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-[var(--accent-gold)]/10 text-[var(--accent-gold)] border border-[var(--accent-gold)]/25">
                    <GitCompare className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="font-bold text-sm text-[var(--text-primary)] font-mono-tabular">So Sánh Ngân Hàng</h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">CAMELS Radar • Base 100 • Drawdown</p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  So sánh hiệu suất giá chuẩn hóa mốc 100, mức sụt giảm từ đỉnh và ma trận tương quan lợi suất giữa 2 đến 5 ngân hàng.
                </p>
              </div>
              <div className="flex items-center text-xs font-mono-tabular text-[var(--accent-gold)] group-hover:translate-x-1 transition-transform">
                <span>So sánh cặp mã</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" />
              </div>
            </div>

            {/* Card 4: Financial Statements & Audit (Col 4) */}
            <div
              onClick={onExploreFinancials}
              className="md:col-span-4 workstation-pane rounded-[2px] p-5 hover:border-[var(--accent-tangerine)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/25">
                    <ShieldCheck className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="font-bold text-sm text-[var(--text-primary)] font-mono-tabular">BCTC &amp; Thuyết minh Kiểm toán</h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">Tài liệu PDF &amp; Chuẩn Thông tư 49</p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Phân tích bảng cân đối kế toán, kết quả kinh doanh dạng thác nước và đối chiếu ý kiến kiểm toán từ báo cáo tài chính đã công bố.
                </p>
              </div>
              <div className="flex items-center text-xs font-mono-tabular text-[var(--accent-tangerine)] group-hover:translate-x-1 transition-transform">
                <span>Tra cứu Báo cáo</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" />
              </div>
            </div>

            {/* Card 5: News & NLP Sentiment (Col 4) */}
            <div
              onClick={onExploreNews}
              className="md:col-span-4 workstation-pane rounded-[2px] p-5 hover:border-[var(--bull-mint)]/60 transition-colors cursor-pointer group flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center space-x-3 mb-3">
                  <div className="p-2 rounded-[2px] bg-emerald-500/10 text-[var(--bull-mint)] border border-emerald-500/25">
                    <Newspaper className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="font-bold text-sm text-[var(--text-primary)] font-mono-tabular">Tin Tức &amp; Phân Tích Sắc Thái</h3>
                    <p className="text-[10px] font-mono-tabular text-[var(--text-secondary)]">57,000+ Bài viết lọc sạch • Event Study</p>
                  </div>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed mb-4">
                  Tổng hợp tin tức báo chí kinh tế tài chính theo từng mã ngân hàng, phân loại chủ đề và đánh giá phản ứng giá sau sự kiện.
                </p>
              </div>
              <div className="flex items-center text-xs font-mono-tabular text-[var(--bull-mint)] group-hover:translate-x-1 transition-transform">
                <span>Xem Dòng Tin</span>
                <ArrowRight className="w-3.5 h-3.5 ml-1" />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 6. CALL TO ACTION SECTION */}
      <section className="py-16 border-t border-[var(--border-hairline)] text-center">
        <div className="max-w-4xl mx-auto px-4 relative z-10">
          <h2 className="text-2xl sm:text-4xl font-extrabold text-[var(--text-primary)] mb-4 tracking-tight">
            Truy Cập Trực Tiếp Hệ Thống Dữ Liệu Ngân Hàng
          </h2>
          <p className="text-xs sm:text-sm text-[var(--text-secondary)] max-w-xl mx-auto mb-8 font-normal">
            Khai thác toàn bộ bảng số liệu và đồ thị của các ngân hàng thương mại Việt Nam từ kho dữ liệu DuckDB.
          </p>
          <button
            type="button"
            onClick={onLaunchTerminal}
            className="px-8 py-3.5 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 text-white dark:text-[#090d11] font-mono-tabular font-bold text-sm transition-colors inline-flex items-center space-x-2.5 cursor-pointer"
          >
            <span>Khởi chạy VietBank Terminal Ngay</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </section>

      {/* 7. FOOTER */}
      <footer className="border-t border-[var(--border-hairline)] bg-[var(--bg-surface)] py-8 text-xs font-mono-tabular text-[var(--text-secondary)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center space-x-2">
            <Compass className="w-4 h-4 text-[var(--accent-tangerine)]" />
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
