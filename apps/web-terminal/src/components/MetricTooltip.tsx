import React, { useState, useRef, useEffect, useId } from 'react'
import { HelpCircle, Lightbulb } from 'lucide-react'

export interface MetricExplainer {
  title: string
  definition: string
  guideline: string
  goodRange: string
}

export const METRIC_EXPLANATIONS: Record<string, MetricExplainer> = {
  PB: {
    title: 'P/B (Price-to-Book Ratio)',
    definition: 'So sánh thị giá cổ phiếu với giá trị sổ sách (tài sản ròng) trên mỗi cổ phần của ngân hàng.',
    guideline: 'P/B < 1.0x thường phản ánh định giá chiết khấu rẻ hơn vốn tự có; P/B > 1.8x là phụ trội cao (thường ở ngân hàng bán lẻ hoặc sinh lời vượt trội).',
    goodRange: 'Trung vị ngành VN: 1.1x - 1.4x'
  },
  PE: {
    title: 'P/E (Price-to-Earnings Ratio)',
    definition: 'Số năm hòa vốn của khoản đầu tư dựa trên mức lợi nhuận sau thuế hiện tại của ngân hàng.',
    guideline: 'P/E thấp (dưới 8x) thường hấp dẫn nếu chất lượng tài sản lành mạnh và không tiềm ẩn rủi ro nợ xấu lớn.',
    goodRange: 'Mức phổ biến: 6.5x - 9.5x'
  },
  ROE: {
    title: 'ROE (Return on Equity)',
    definition: 'Tỷ suất sinh lời trên vốn chủ sở hữu, đo lường 100 đồng vốn cổ đông tạo ra bao nhiêu đồng lợi nhuận.',
    guideline: 'Chỉ số đo lường năng lực sinh lời cốt lõi. Ngân hàng vận hành hiệu quả thường duy trì ROE ổn định từ 15% - 22%.',
    goodRange: 'Chuẩn an toàn & sinh lời tốt: ≥ 16.0%'
  },
  NIM: {
    title: 'NIM (Net Interest Margin)',
    definition: 'Biên lãi thuần, thể hiện chênh lệch phần trăm giữa lãi cho vay thu được và lãi huy động tiền gửi phải trả.',
    guideline: 'NIM cao phản ánh lợi thế chi phí vốn rẻ (nhiều CASA) hoặc khả năng cho vay khách hàng cá nhân biên lợi nhuận tốt.',
    goodRange: 'Mức tốt tại VN: ≥ 3.5% - 4.5%'
  },
  LDR: {
    title: 'LDR (Loan-to-Deposit Ratio)',
    definition: 'Tỷ lệ cho vay trên tổng tiền gửi huy động của khách hàng, thước đo an toàn thanh khoản.',
    guideline: 'Ngân hàng Nhà nước quy định trần an toàn thanh khoản tối đa là 85% theo Thông tư 22/2019/TT-NHNN.',
    goodRange: 'Chuẩn an toàn NHNN: ≤ 85%'
  },
  NPL: {
    title: 'NPL (Non-Performing Loans Ratio)',
    definition: 'Tỷ lệ nợ xấu (nợ nhóm 3, 4, 5 có nguy cơ mất vốn) trên tổng dư nợ cho vay.',
    guideline: 'Tỷ lệ nợ xấu càng thấp thì chất lượng tài sản càng an toàn và áp lực trích lập dự phòng càng nhẹ.',
    goodRange: 'Chuẩn kiểm soát tốt: < 1.5% (Trần NHNN: < 3%)'
  },
  CASA: {
    title: 'CASA (Current Account Savings Account)',
    definition: 'Tỷ lệ tiền gửi không kỳ hạn (lãi suất chỉ 0.1% - 0.5%/năm) trên tổng tiền gửi khách hàng.',
    guideline: 'CASA càng cao thì chi phí huy động vốn của ngân hàng càng rẻ, giúp bảo vệ biên lãi thuần NIM khi lãi suất biến động. Báo cáo tài chính chuẩn NHNN không tách riêng khoản mục tiền gửi không kỳ hạn nên hệ thống chỉ hiển thị số liệu trích xuất từ thuyết minh BCTC, báo cáo thường niên hoặc tài liệu công bố thông tin của ngân hàng.',
    goodRange: 'Nhóm dẫn đầu (TCB, MBB): ≥ 35% - 45%'
  },
  CAR: {
    title: 'CAR (Capital Adequacy Ratio)',
    definition: 'Tỷ lệ an toàn vốn tối thiểu theo chuẩn Basel II, đo lường năng lực vốn tự có bù đắp rủi ro tín dụng và thị trường.',
    guideline: 'Ngân hàng Nhà nước quy định tỷ lệ CAR tối thiểu 8.0% theo Thông tư 41/2016/TT-NHNN. Tỷ lệ càng cao thì bộ đệm vốn tự có càng vững chắc.',
    goodRange: 'Chuẩn Basel II an toàn: ≥ 11.0% - 15.0%'
  },
  CIR: {
    title: 'CIR (Cost-to-Income Ratio)',
    definition: 'Tỷ lệ chi phí hoạt động trên tổng thu nhập hoạt động thuần của ngân hàng.',
    guideline: 'Chỉ số đo lường hiệu quả quản trị chi phí và năng lực số hóa. CIR càng thấp phản ánh bộ máy vận hành càng tinh gọn, tiết kiệm chi phí.',
    goodRange: 'Mức tối ưu ngành: ≤ 32% - 38%'
  },
  ROA: {
    title: 'ROA (Return on Assets)',
    definition: 'Tỷ suất sinh lời trên tổng tài sản bình quân, đo lường hiệu quả sinh lời của toàn bộ danh mục tài sản sinh lãi.',
    guideline: 'Do đặc thù ngân hàng dùng đòn bẩy tài chính cao, tỷ suất ROA trên 1.8% đã được xếp vào nhóm có hiệu quả sinh lời dẫn đầu thị trường.',
    goodRange: 'Nhóm dẫn đầu: ≥ 1.8% - 2.5%'
  },
  LLR: {
    title: 'LLR (Loan Loss Reserve Ratio)',
    definition: 'Tỷ lệ bao phủ nợ xấu, đo lường số dư quỹ dự phòng rủi ro tín dụng so với tổng nợ xấu nội bảng (nhóm 3 đến nhóm 5).',
    guideline: 'LLR > 100% chứng minh ngân hàng đã trích lập quỹ dự phòng vượt quy mô nợ xấu, tạo tấm đệm chống sốc vững trước biến động chu kỳ.',
    goodRange: 'Bộ đệm dự phòng vững mạnh: ≥ 100% - 200% (Giới hạn chuẩn hóa ≤ 500% đối với ngân hàng nợ xấu cực thấp)'
  },
  QUANT_SCORE: {
    title: 'Quant Composite Score (Điểm định lượng)',
    definition: 'Mô hình chấm điểm tổng hợp đa yếu tố (0 - 100) dựa trên 4 trụ cột: Định giá, Chất lượng, Động lượng và Ổn định.',
    guideline: 'Điểm ≥ 70: Vị thế định lượng Rất Tốt; 55-69: Tích Cực; 40-54: Trung Tính; < 40: Cần lưu ý rủi ro.',
    goodRange: 'Điểm khuyến nghị: ≥ 60.0'
  }
}

interface MetricTooltipProps {
  metric: keyof typeof METRIC_EXPLANATIONS | string
  label?: React.ReactNode
  className?: string
  align?: 'left' | 'right' | 'center'
  side?: 'top' | 'bottom'
}

export const MetricTooltip: React.FC<MetricTooltipProps> = ({
  metric,
  label,
  className = '',
  align = 'center',
  side = 'bottom',
}) => {
  const [isOpen, setIsOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const tooltipId = useId()
  const explainer = METRIC_EXPLANATIONS[metric]

  // Đóng tooltip khi click ra ngoài
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false)
      }
    }
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside)
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
    }
  }, [isOpen])

  if (!explainer) {
    return <span className={className}>{label}</span>
  }

  return (
    <div
      ref={containerRef}
      className={`relative inline-flex items-center gap-1 ${className}`}
      onMouseEnter={() => setIsOpen(true)}
      onMouseLeave={() => setIsOpen(false)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
          setIsOpen(false)
        }
      }}
    >
      {label && <span>{label}</span>}
      <button
        type="button"
        aria-label={`Giải thích chỉ số ${typeof label === 'string' ? label : metric}`}
        aria-expanded={isOpen}
        aria-describedby={isOpen ? tooltipId : undefined}
        onFocus={() => setIsOpen(true)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault()
            setIsOpen(false)
          }
        }}
        onClick={(e) => {
          e.preventDefault()
          e.stopPropagation()
          setIsOpen((prev) => !prev)
        }}
        className="text-[var(--text-muted)] hover:text-[var(--accent-tangerine)] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] min-w-[24px] min-h-[24px] inline-flex items-center justify-center rounded-[6px] cursor-pointer"
      >
        <HelpCircle className="w-3.5 h-3.5 inline opacity-85 hover:opacity-100" aria-hidden="true" />
      </button>

      {isOpen && (
        <div
          id={tooltipId}
          role="tooltip"
          className={`absolute z-50 w-72 p-3 bg-white dark:bg-[var(--bg-surface)] border border-slate-200 dark:border-[var(--border-hairline)] rounded-[6px] shadow-2xl text-left pointer-events-auto transition-all duration-150 ${
            side === 'top'
              ? 'bottom-full mb-2 before:content-[\'\'] before:absolute before:inset-x-0 before:-bottom-2 before:h-2'
              : 'top-full mt-2 before:content-[\'\'] before:absolute before:inset-x-0 before:-top-2 before:h-2'
          } ${
            align === 'left' ? 'left-0' : align === 'right' ? 'right-0' : 'left-1/2 -translate-x-1/2'
          }`}
          onClick={(e) => e.stopPropagation()}
        >
          {/* Arrow Pointer */}
          <div
            className={`absolute w-2 h-2 bg-white dark:bg-[var(--bg-surface)] border-slate-200 dark:border-[var(--border-hairline)] rotate-45 pointer-events-none ${
              side === 'top'
                ? '-bottom-1.25 border-b border-r'
                : '-top-1.25 border-t border-l'
            } ${
              align === 'left' ? 'left-4' : align === 'right' ? 'right-4' : 'left-1/2 -translate-x-1/2'
            }`}
          />

          {/* Header */}
          <div className="font-mono text-xs font-bold text-slate-900 dark:text-[var(--text-primary)] border-b border-slate-100 dark:border-[var(--border-hairline)] pb-1.5 mb-1.5">
            {explainer.title}
          </div>

          {/* Definition */}
          <p className="text-[11px] text-slate-600 dark:text-[var(--text-secondary)] leading-relaxed mb-2 font-sans font-normal normal-case">
            {explainer.definition}
          </p>

          {/* Guideline */}
          <div className="flex items-start gap-1.5 text-[10px] text-slate-600 dark:text-[var(--text-secondary)] leading-snug mb-2 font-sans font-normal normal-case bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-1.5 rounded-[6px] border border-slate-100 dark:border-[var(--border-hairline)]">
            <Lightbulb className="w-3 h-3 text-[var(--accent-gold)] shrink-0 mt-0.5" aria-hidden="true" />
            <p>
              <strong className="text-slate-800 dark:text-[var(--text-primary)] font-semibold">Ý nghĩa:</strong> {explainer.guideline}
            </p>
          </div>

          {/* Benchmark Range */}
          <div className="text-[10px] font-mono text-orange-700 dark:text-[var(--accent-tangerine)] flex items-center justify-between pt-1 border-t border-slate-100 dark:border-[var(--border-hairline)]">
            <span>Chuẩn an toàn:</span>
            <span className="font-bold">{explainer.goodRange}</span>
          </div>
        </div>
      )}
    </div>
  )
}
