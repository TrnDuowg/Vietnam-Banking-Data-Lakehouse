import React, { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, ChevronDown, ChevronUp, Mail, Settings2, ShieldCheck, X } from 'lucide-react'
import {
  ALL_BANK_SYMBOLS,
  requestManageLink,
  subscribeEmailAlerts,
  type AlertFrequency,
  type AlertRulesConfig,
} from '../../api'
import { useWatchlistStore } from '../../context/useWatchlistStore'

interface EmailAlertSubscribeModalProps {
  isOpen: boolean
  initialSymbols?: string[]
  initialTab?: 'subscribe' | 'manage'
  onClose: () => void
}

const BIG4_PRESET = ['VCB', 'BID', 'CTG']
const MAX_SYMBOLS = 10

const DEFAULT_RULES: AlertRulesConfig = {
  price_change_pct: 3.0,
  volume_spike_ratio: 2.0,
  watch_negative_news: true,
  watch_npl_news: true,
  watch_ir_filings: true,
}

function buildInitialSymbols(initialSymbols: string[] | undefined, watchlist: string[]): string[] {
  const seed = initialSymbols && initialSymbols.length > 0 ? initialSymbols : watchlist
  const clean = Array.from(
    new Set(seed.filter((s) => (ALL_BANK_SYMBOLS as readonly string[]).includes(s)))
  ).slice(0, MAX_SYMBOLS)
  return clean.length > 0 ? clean : ['VCB', 'TCB']
}

interface InnerModalProps {
  initialSymbols?: string[]
  initialTab: 'subscribe' | 'manage'
  onClose: () => void
}

const EmailAlertModalContent: React.FC<InnerModalProps> = ({
  initialSymbols,
  initialTab,
  onClose,
}) => {
  const { watchlist } = useWatchlistStore()
  const [activeTab, setActiveTab] = useState<'subscribe' | 'manage'>(initialTab)
  const [selectedSymbols, setSelectedSymbols] = useState<string[]>(() =>
    buildInitialSymbols(initialSymbols, watchlist)
  )
  const [frequency, setFrequency] = useState<AlertFrequency>('DAILY')
  const [intradayEnabled, setIntradayEnabled] = useState(true)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [rules, setRules] = useState<AlertRulesConfig>(DEFAULT_RULES)
  const [priceInput, setPriceInput] = useState('3.0')
  const [volInput, setVolInput] = useState('2.0')
  const [email, setEmail] = useState('')
  const [manageEmail, setManageEmail] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)
  const [successTitle, setSuccessTitle] = useState<string>('')

  const handleClose = useCallback(() => {
    setErrorMsg(null)
    setSuccessMsg(null)
    onClose()
  }, [onClose])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        handleClose()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [handleClose])

  const switchTab = (nextTab: 'subscribe' | 'manage') => {
    if (submitting) return
    setActiveTab(nextTab)
    setErrorMsg(null)
    setSuccessMsg(null)
  }

  const toggleSymbol = (sym: string) => {
    setErrorMsg(null)
    setSelectedSymbols((prev) => {
      if (prev.includes(sym)) {
        return prev.filter((item) => item !== sym)
      }
      if (prev.length >= MAX_SYMBOLS) {
        setErrorMsg(`Bạn chỉ có thể chọn tối đa ${MAX_SYMBOLS} mã ngân hàng cho mỗi email.`)
        return prev
      }
      return [...prev, sym]
    })
  }

  const handleFrequencyChange = (nextFreq: AlertFrequency) => {
    setFrequency(nextFreq)
    if (nextFreq === 'ALERTS_ONLY') {
      setIntradayEnabled(true)
      setShowAdvanced(true)
    }
  }

  const handleSubscribeSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setSuccessMsg(null)

    if (selectedSymbols.length === 0) {
      setErrorMsg('Vui lòng chọn ít nhất 1 mã ngân hàng để theo dõi.')
      return
    }
    const cleanEmail = email.trim()
    if (!cleanEmail || !cleanEmail.includes('@')) {
      setErrorMsg('Vui lòng nhập địa chỉ email hợp lệ.')
      return
    }
    const parsedPrice = Number.parseFloat(priceInput)
    const parsedVol = Number.parseFloat(volInput)
    if (!Number.isFinite(parsedPrice) || parsedPrice < 0.5 || parsedPrice > 15) {
      setErrorMsg('Ngưỡng biến động giá phải nằm trong khoảng 0.5% đến 15%.')
      return
    }
    if (!Number.isFinite(parsedVol) || parsedVol < 1.2 || parsedVol > 20) {
      setErrorMsg('Ngưỡng thanh khoản phải nằm trong khoảng 1.2x đến 20x trung bình 20 phiên.')
      return
    }

    const effectiveIntraday = frequency === 'ALERTS_ONLY' ? true : intradayEnabled

    setSubmitting(true)
    try {
      const res = await subscribeEmailAlerts({
        email: cleanEmail,
        symbols: selectedSymbols,
        frequency,
        intraday_enabled: effectiveIntraday,
        rules: {
          ...rules,
          price_change_pct: parsedPrice,
          volume_spike_ratio: parsedVol,
        },
      })
      setSuccessTitle('Đã gửi liên kết xác nhận đến hộp thư của bạn')
      setSuccessMsg(res.message)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Không thể gửi yêu cầu đăng ký lúc này.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleManageLinkSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setSuccessMsg(null)

    const cleanEmail = manageEmail.trim()
    if (!cleanEmail || !cleanEmail.includes('@')) {
      setErrorMsg('Vui lòng nhập địa chỉ email hợp lệ.')
      return
    }

    setSubmitting(true)
    try {
      const res = await requestManageLink(cleanEmail)
      setSuccessTitle('Đã xử lý yêu cầu liên kết quản lý')
      setSuccessMsg(res.message)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Không thể gửi liên kết quản lý lúc này.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 backdrop-blur-[2px] p-4"
      onClick={handleClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Đăng ký hoặc quản lý bản tin ngân hàng qua Email"
        className="kestro-modal-enter w-full max-w-2xl rounded-[12px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
          <div className="flex items-center gap-2">
            <Mail className="w-4 h-4 text-[var(--accent-tangerine)]" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-bold text-[var(--text-primary)]">
                Bản tin &amp; cảnh báo biến động qua Email
              </h2>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Tổng hợp giá, thanh khoản, tin tức đã lọc nhiễu và công bố thông tin cho các mã bạn chọn.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Đóng hộp thoại bản tin Email"
            className="p-1 rounded-[6px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div
          role="tablist"
          aria-label="Chế độ bản tin Email"
          className="grid grid-cols-2 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]/60 text-xs"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'subscribe'}
            onClick={() => switchTab('subscribe')}
            className={`py-2.5 px-3 font-semibold inline-flex items-center justify-center gap-1.5 border-b-2 transition cursor-pointer ${
              activeTab === 'subscribe'
                ? 'border-[var(--accent-tangerine)] text-[var(--accent-tangerine)] bg-[var(--bg-surface)]'
                : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <Mail className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Đăng ký mới</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'manage'}
            onClick={() => switchTab('manage')}
            className={`py-2.5 px-3 font-semibold inline-flex items-center justify-center gap-1.5 border-b-2 transition cursor-pointer ${
              activeTab === 'manage'
                ? 'border-[var(--accent-tangerine)] text-[var(--accent-tangerine)] bg-[var(--bg-surface)]'
                : 'border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <Settings2 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Quản lý / Hủy đăng ký</span>
          </button>
        </div>

        <div className="p-4 max-h-[78vh] overflow-y-auto text-xs">
          {successMsg ? (
            <div className="p-4 rounded-[8px] bg-emerald-500/10 border border-emerald-500/35 text-[var(--text-primary)] space-y-2">
              <div className="flex items-center gap-2 font-bold text-emerald-600 dark:text-emerald-400">
                <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                <span>{successTitle}</span>
              </div>
              <p className="text-[12px] text-[var(--text-secondary)] leading-relaxed">{successMsg}</p>
              <p className="text-[11px] text-[var(--text-muted)]">
                Nếu chưa thấy thư trong hộp thư chính, hãy kiểm tra thêm mục Quảng cáo hoặc Thư rác.
              </p>
              <div className="pt-2">
                <button
                  type="button"
                  onClick={handleClose}
                  className="px-3 py-1.5 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold cursor-pointer"
                >
                  Đóng cửa sổ
                </button>
              </div>
            </div>
          ) : activeTab === 'subscribe' ? (
            <form onSubmit={handleSubscribeSubmit} className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-[var(--text-primary)]">
                      1. Chọn ngân hàng theo dõi{' '}
                      <span className="font-mono-tabular text-[var(--accent-tangerine)]">
                        ({selectedSymbols.length}/{MAX_SYMBOLS})
                      </span>
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        const wl = watchlist.slice(0, MAX_SYMBOLS)
                        if (wl.length > 0) setSelectedSymbols(wl)
                      }}
                      className="px-2 py-0.5 rounded-[6px] text-[11px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      Dùng Watchlist
                    </button>
                    <button
                      type="button"
                      onClick={() => setSelectedSymbols(BIG4_PRESET)}
                      className="px-2 py-0.5 rounded-[6px] text-[11px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      Nhóm Big4
                    </button>
                    <button
                      type="button"
                      onClick={() => setSelectedSymbols([])}
                      className="px-2 py-0.5 rounded-[6px] text-[11px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      Xóa chọn
                    </button>
                  </div>

                  <div className="grid grid-cols-5 gap-1.5 pt-1">
                    {ALL_BANK_SYMBOLS.map((sym) => {
                      const active = selectedSymbols.includes(sym)
                      return (
                        <button
                          key={sym}
                          type="button"
                          aria-pressed={active}
                          onClick={() => toggleSymbol(sym)}
                          className={`py-1 rounded-[6px] font-mono-tabular text-[11px] font-semibold border transition cursor-pointer ${
                            active
                              ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent'
                              : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)]'
                          }`}
                        >
                          {sym}
                        </button>
                      )
                    })}
                  </div>
                  <p className="text-[11px] text-[var(--text-muted)]">
                    Sau khi đăng ký, danh sách mã nhận email được chỉnh riêng trong trang quản lý và không tự thay đổi theo Watchlist trên trình duyệt.
                  </p>
                </div>

                <div className="space-y-3">
                  <div className="space-y-1.5">
                    <span className="font-bold text-[var(--text-primary)] block">
                      2. Lịch gửi bản tin định kỳ
                    </span>
                    {(
                      [
                        ['DAILY', 'Bản tin sáng 07:30 (T2 đến T6)', 'Gửi trước giờ mở cửa sau khi hệ thống chốt dữ liệu đêm.'],
                        ['WEEKLY', 'Bản tin tuần (Thứ 2 lúc 07:30)', 'Tổng hợp biến động 5 phiên, tin tức nổi bật và hồ sơ mới.'],
                        ['ALERTS_ONLY', 'Chỉ báo khi có biến động', 'Không gửi bản tin sáng, chỉ gửi khi vượt ngưỡng bạn đặt.'],
                      ] as const
                    ).map(([value, label, desc]) => (
                      <label
                        key={value}
                        className={`flex items-start gap-2 p-2 rounded-[8px] border cursor-pointer transition ${
                          frequency === value
                            ? 'border-[var(--accent-tangerine)] bg-[var(--accent-tangerine-soft)]'
                            : 'border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]'
                        }`}
                      >
                        <input
                          type="radio"
                          name="alert_frequency"
                          value={value}
                          checked={frequency === value}
                          onChange={() => handleFrequencyChange(value)}
                          className="mt-0.5 accent-[var(--accent-tangerine)]"
                        />
                        <span>
                          <span className="font-semibold text-[var(--text-primary)] block">{label}</span>
                          <span className="text-[11px] text-[var(--text-secondary)]">{desc}</span>
                        </span>
                      </label>
                    ))}
                  </div>

                  <div className="rounded-[8px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] overflow-hidden">
                    <button
                      type="button"
                      aria-expanded={showAdvanced}
                      onClick={() => setShowAdvanced((v) => !v)}
                      className="w-full px-2.5 py-2 flex items-center justify-between text-left font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                    >
                      <span>Tùy chỉnh ngưỡng cảnh báo nâng cao</span>
                      {showAdvanced ? (
                        <ChevronUp className="w-3.5 h-3.5 text-[var(--text-secondary)]" aria-hidden="true" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5 text-[var(--text-secondary)]" aria-hidden="true" />
                      )}
                    </button>

                    {showAdvanced ? (
                      <div className="p-2.5 pt-1 border-t border-[var(--border-hairline)] space-y-2">
                        <label className="flex items-center gap-2 font-semibold text-[var(--text-primary)] cursor-pointer">
                          <input
                            type="checkbox"
                            checked={frequency === 'ALERTS_ONLY' ? true : intradayEnabled}
                            disabled={frequency === 'ALERTS_ONLY'}
                            onChange={(e) => setIntradayEnabled(e.target.checked)}
                            className="accent-[var(--accent-tangerine)]"
                          />
                          <span>Báo ngay trong phiên nếu biến động mạnh (09:30 đến 14:45)</span>
                        </label>

                        <div className="grid grid-cols-2 gap-2 pt-1">
                          <label className="block space-y-1">
                            <span className="text-[11px] text-[var(--text-secondary)] block">
                              Biến động giá từ (%)
                            </span>
                            <input
                              type="number"
                              min={0.5}
                              max={15}
                              step={0.5}
                              value={priceInput}
                              onChange={(e) => setPriceInput(e.target.value)}
                              className="w-full px-2 py-1 rounded-[6px] font-mono-tabular bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-primary)]"
                            />
                          </label>

                          <label
                            className="block space-y-1"
                            title="So với khối lượng giao dịch trung bình 20 phiên (MA20), có chuẩn hóa theo thời gian trong phiên"
                          >
                            <span className="text-[11px] text-[var(--text-secondary)] block">
                              Thanh khoản gấp (x TB 20 phiên)
                            </span>
                            <input
                              type="number"
                              min={1.2}
                              max={20}
                              step={0.2}
                              value={volInput}
                              onChange={(e) => setVolInput(e.target.value)}
                              className="w-full px-2 py-1 rounded-[6px] font-mono-tabular bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-primary)]"
                            />
                          </label>
                        </div>

                        <div className="space-y-1 pt-1 text-[11px] text-[var(--text-secondary)]">
                          <label className="flex items-center gap-2 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={rules.watch_negative_news}
                              onChange={(e) => setRules((r) => ({ ...r, watch_negative_news: e.target.checked }))}
                              className="accent-[var(--accent-tangerine)]"
                            />
                            <span>Tin tiêu cực đáng chú ý về mã đang theo dõi</span>
                          </label>
                          <label className="flex items-center gap-2 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={rules.watch_npl_news}
                              onChange={(e) => setRules((r) => ({ ...r, watch_npl_news: e.target.checked }))}
                              className="accent-[var(--accent-tangerine)]"
                            />
                            <span>Tin nợ xấu và chất lượng tài sản</span>
                          </label>
                          <label className="flex items-center gap-2 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={rules.watch_ir_filings}
                              onChange={(e) => setRules((r) => ({ ...r, watch_ir_filings: e.target.checked }))}
                              className="accent-[var(--accent-tangerine)]"
                            />
                            <span>Hồ sơ công bố thông tin IR, ĐHĐCĐ và cổ tức mới</span>
                          </label>
                        </div>
                      </div>
                    ) : (
                      <p className="px-2.5 pb-2 text-[11px] text-[var(--text-muted)]">
                        Mặc định báo khi giá đổi từ ±3%, thanh khoản từ 2x TB 20 phiên, có tin tiêu cực hoặc hồ sơ IR mới.
                      </p>
                    )}
                  </div>
                </div>
              </div>

              <div className="pt-3 border-t border-[var(--border-hairline)] space-y-2">
                <label htmlFor="alerts-email-input" className="block font-bold text-[var(--text-primary)]">
                  3. Địa chỉ email nhận tin
                </label>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    id="alerts-email-input"
                    type="email"
                    required
                    placeholder="tenban@gmail.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="flex-1 px-3 py-2 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent-tangerine)]"
                  />
                  <button
                    type="submit"
                    disabled={submitting}
                    className="px-4 py-2 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold hover:brightness-110 disabled:opacity-60 transition cursor-pointer whitespace-nowrap"
                  >
                    {submitting ? 'Đang gửi xác nhận...' : 'Đăng ký nhận bản tin'}
                  </button>
                </div>

                {errorMsg && (
                  <p role="alert" className="text-[11px] font-medium text-rose-600 dark:text-[var(--bear-coral)]">
                    {errorMsg}
                  </p>
                )}

                <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
                  <ShieldCheck className="w-3.5 h-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                  <span>
                    Email được mã hóa trong kho lưu trữ, xác nhận qua hộp thư trước khi kích hoạt và có thể hủy hoặc xóa hẳn bất cứ lúc nào.
                  </span>
                </div>
              </div>
            </form>
          ) : (
            <form onSubmit={handleManageLinkSubmit} className="space-y-4">
              <div className="p-3 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] space-y-1.5">
                <p className="font-semibold text-[var(--text-primary)]">
                  Mở trang quản lý hoặc hủy đăng ký bằng liên kết gửi qua email
                </p>
                <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed">
                  Nhập địa chỉ email bạn đã đăng ký. Hệ thống sẽ gửi liên kết có hiệu lực trong 24 giờ để bạn thêm bớt mã theo dõi, đổi ngưỡng cảnh báo, tạm dừng hoặc hủy và xóa hẳn email khỏi hệ thống.
                </p>
              </div>

              <div className="space-y-2">
                <label htmlFor="alerts-manage-email-input" className="block font-bold text-[var(--text-primary)]">
                  Email đã đăng ký
                </label>
                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    id="alerts-manage-email-input"
                    type="email"
                    required
                    placeholder="tenban@gmail.com"
                    value={manageEmail}
                    onChange={(e) => setManageEmail(e.target.value)}
                    className="flex-1 px-3 py-2 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent-tangerine)]"
                  />
                  <button
                    type="submit"
                    disabled={submitting}
                    className="px-4 py-2 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold hover:brightness-110 disabled:opacity-60 transition cursor-pointer whitespace-nowrap"
                  >
                    {submitting ? 'Đang gửi liên kết...' : 'Gửi liên kết quản lý'}
                  </button>
                </div>

                {errorMsg && (
                  <p role="alert" className="text-[11px] font-medium text-rose-600 dark:text-[var(--bear-coral)]">
                    {errorMsg}
                  </p>
                )}

                <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
                  <ShieldCheck className="w-3.5 h-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                  <span>
                    Để bảo vệ quyền riêng tư, hệ thống luôn hiển thị cùng một thông báo xác nhận và không tiết lộ email nào đã tồn tại trong cơ sở dữ liệu.
                  </span>
                </div>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}

export const EmailAlertSubscribeModal: React.FC<EmailAlertSubscribeModalProps> = ({
  isOpen,
  initialSymbols,
  initialTab = 'subscribe',
  onClose,
}) => {
  if (!isOpen) return null
  return (
    <EmailAlertModalContent
      initialSymbols={initialSymbols}
      initialTab={initialTab}
      onClose={onClose}
    />
  )
}
