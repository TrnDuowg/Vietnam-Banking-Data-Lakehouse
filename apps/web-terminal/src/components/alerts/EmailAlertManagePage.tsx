import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Mail,
  PauseCircle,
  PlayCircle,
  Send,
  Settings2,
  Trash2,
} from 'lucide-react'
import {
  ALL_BANK_SYMBOLS,
  AlertApiError,
  confirmEmailAlert,
  fetchManageEmailAlert,
  patchManageEmailAlert,
  sendPreviewEmailAlert,
  unsubscribeEmailAlert,
  type AlertConfirmResponse,
  type AlertFrequency,
  type AlertManageResponse,
  type AlertRulesConfig,
} from '../../api'

export type AlertRouteAction = 'confirm' | 'manage' | 'unsubscribe'

interface EmailAlertManagePageProps {
  action: AlertRouteAction
  token: string | null
  onReturnToDashboard: () => void
  onOpenSubscribe: (tab?: 'subscribe' | 'manage') => void
}

const MAX_SYMBOLS = 10
const MANAGE_TOKEN_STORAGE_KEY = 'da2_alerts_manage_token'

function readStoredManageToken(): string | null {
  try {
    return window.sessionStorage.getItem(MANAGE_TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

function writeStoredManageToken(tok: string): void {
  try {
    window.sessionStorage.setItem(MANAGE_TOKEN_STORAGE_KEY, tok)
  } catch {
    // Ignore restricted storage environments
  }
}

function clearStoredManageToken(): void {
  try {
    window.sessionStorage.removeItem(MANAGE_TOKEN_STORAGE_KEY)
  } catch {
    // Ignore restricted storage environments
  }
}

function isAuthTokenError(err: unknown): boolean {
  return err instanceof AlertApiError && (err.status === 400 || err.status === 401 || err.status === 410)
}

export const EmailAlertManagePage: React.FC<EmailAlertManagePageProps> = ({
  action,
  token,
  onReturnToDashboard,
  onOpenSubscribe,
}) => {
  const [viewMode, setViewMode] = useState<AlertRouteAction>(action)
  const [activeManageToken, setActiveManageToken] = useState<string | null>(() => {
    if (action === 'manage') {
      return token || readStoredManageToken()
    }
    return null
  })
  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [confirmData, setConfirmData] = useState<AlertConfirmResponse | null>(null)
  const [manageData, setManageData] = useState<AlertManageResponse | null>(null)
  const [unsubMsg, setUnsubMsg] = useState<string | null>(null)
  const [confirmUnsubOpen, setConfirmUnsubOpen] = useState(false)
  const [eraseEmailOnUnsub, setEraseEmailOnUnsub] = useState(true)

  const [symbols, setSymbols] = useState<string[]>([])
  const [frequency, setFrequency] = useState<AlertFrequency>('DAILY')
  const [intradayEnabled, setIntradayEnabled] = useState(true)
  const [rules, setRules] = useState<AlertRulesConfig>({
    price_change_pct: 3.0,
    volume_spike_ratio: 2.0,
    watch_negative_news: true,
    watch_npl_news: true,
    watch_ir_filings: true,
  })
  const [priceInput, setPriceInput] = useState('3.0')
  const [volInput, setVolInput] = useState('2.0')
  const [saving, setSaving] = useState(false)
  const [saveNotice, setSaveNotice] = useState<string | null>(null)
  const [previewSending, setPreviewSending] = useState(false)
  const [previewNotice, setPreviewNotice] = useState<string | null>(null)
  const [previewRemaining, setPreviewRemaining] = useState<number>(3)

  // Guard single-use confirm/unsubscribe URL effects so React StrictMode & transitions never replay tokens or stall
  const executedUrlActionRef = useRef<string | null>(null)
  const unsubCompletedRef = useRef<boolean>(false)
  const isMountedRef = useRef<boolean>(true)

  useEffect(() => {
    isMountedRef.current = true
    return () => {
      isMountedRef.current = false
    }
  }, [])

  useEffect(() => {
    setViewMode(action)
    if (action === 'manage') {
      setActiveManageToken(token || readStoredManageToken())
    }
    if (action !== 'unsubscribe') {
      unsubCompletedRef.current = false
    }
  }, [action, token])

  // Effect 1: Single-use URL confirm (StrictMode-safe via isMountedRef)
  useEffect(() => {
    if (viewMode !== 'confirm') return
    const key = `confirm:${token ?? ''}`
    if (executedUrlActionRef.current === key) return
    executedUrlActionRef.current = key

    const runConfirm = async () => {
      setLoading(true)
      setErrorMsg(null)
      if (!token) {
        setErrorMsg('Thiếu mã xác thực trong đường dẫn. Vui lòng mở trực tiếp liên kết từ email của bạn.')
        setLoading(false)
        return
      }
      try {
        const res = await confirmEmailAlert(token)
        if (!isMountedRef.current) return
        setConfirmData(res)
        writeStoredManageToken(res.manage_token)
        setActiveManageToken(res.manage_token)
        setPreviewRemaining(3)
      } catch (err) {
        if (isMountedRef.current) {
          setErrorMsg(err instanceof Error ? err.message : 'Không thể xác thực liên kết lúc này.')
        }
      } finally {
        if (isMountedRef.current) setLoading(false)
      }
    }
    void runConfirm()
  }, [viewMode, token])

  // Effect 2: Load manage configuration using activeManageToken via X-Alert-Token header
  useEffect(() => {
    if (viewMode !== 'manage') return
    let cancelled = false
    const runManage = async () => {
      setLoading(true)
      setErrorMsg(null)
      setSaveNotice(null)
      if (!activeManageToken) {
        setErrorMsg('Thiếu mã xác thực quản lý. Vui lòng mở liên kết từ email hoặc yêu cầu gửi lại liên kết mới.')
        setLoading(false)
        return
      }
      try {
        const res = await fetchManageEmailAlert(activeManageToken)
        if (cancelled) return
        writeStoredManageToken(activeManageToken)
        setManageData(res)
        setSymbols(res.symbols)
        setFrequency(res.frequency)
        setIntradayEnabled(res.intraday_enabled)
        setRules(res.rules)
        setPriceInput(String(res.rules.price_change_pct))
        setVolInput(String(res.rules.volume_spike_ratio))
        setPreviewRemaining(res.preview_remaining_today)
      } catch (err) {
        if (!cancelled) {
          if (isAuthTokenError(err)) {
            clearStoredManageToken()
          }
          setErrorMsg(err instanceof Error ? err.message : 'Không thể tải cấu hình bản tin lúc này.')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void runManage()
    return () => {
      cancelled = true
    }
  }, [viewMode, activeManageToken])

  // Effect 3: Direct URL /alerts/unsubscribe (StrictMode-safe via isMountedRef)
  useEffect(() => {
    if (viewMode !== 'unsubscribe') return
    if (unsubCompletedRef.current) {
      setLoading(false)
      return
    }
    const key = `unsubscribe:${token ?? ''}`
    if (executedUrlActionRef.current === key) return
    executedUrlActionRef.current = key

    const runUnsub = async () => {
      setLoading(true)
      setErrorMsg(null)
      if (!token) {
        setErrorMsg('Thiếu mã xác thực hủy đăng ký trong đường dẫn.')
        setLoading(false)
        return
      }
      try {
        const res = await unsubscribeEmailAlert(token)
        if (!isMountedRef.current) return
        clearStoredManageToken()
        unsubCompletedRef.current = true
        setUnsubMsg(res.message)
      } catch (err) {
        if (isMountedRef.current) {
          setErrorMsg(err instanceof Error ? err.message : 'Không thể hủy đăng ký lúc này.')
        }
      } finally {
        if (isMountedRef.current) setLoading(false)
      }
    }
    void runUnsub()
  }, [viewMode, token])

  const handlePreviewSend = async () => {
    if (!activeManageToken) return
    setPreviewSending(true)
    setPreviewNotice(null)
    setErrorMsg(null)
    try {
      const res = await sendPreviewEmailAlert(activeManageToken)
      setPreviewRemaining(res.preview_remaining_today)
      setPreviewNotice(
        `Đã gửi bản tin xem trước cho ${res.symbols_included.join(', ')}. Còn ${res.preview_remaining_today}/3 lượt gửi thử hôm nay.`
      )
      if (viewMode === 'manage') {
        try {
          const refreshed = await fetchManageEmailAlert(activeManageToken)
          setManageData(refreshed)
        } catch {
          // Keep preview notice visible even if background history refresh fails
        }
      }
    } catch (err) {
      if (isAuthTokenError(err)) {
        clearStoredManageToken()
      }
      setErrorMsg(err instanceof Error ? err.message : 'Không thể gửi bản tin xem trước.')
    } finally {
      setPreviewSending(false)
    }
  }

  const handleSaveManage = async (nextStatus?: 'ACTIVE' | 'PAUSED') => {
    if (!activeManageToken) return
    if (symbols.length === 0) {
      setErrorMsg('Cần giữ ít nhất 1 mã ngân hàng trong danh sách theo dõi.')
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

    setSaving(true)
    setSaveNotice(null)
    setErrorMsg(null)
    try {
      const res = await patchManageEmailAlert({
        token: activeManageToken,
        symbols,
        frequency,
        intraday_enabled: effectiveIntraday,
        status: nextStatus,
        rules: {
          ...rules,
          price_change_pct: parsedPrice,
          volume_spike_ratio: parsedVol,
        },
      })
      setManageData(res)
      setSymbols(res.symbols)
      setFrequency(res.frequency)
      setIntradayEnabled(res.intraday_enabled)
      setRules(res.rules)
      setPriceInput(String(res.rules.price_change_pct))
      setVolInput(String(res.rules.volume_spike_ratio))
      setPreviewRemaining(res.preview_remaining_today)
      setSaveNotice('Đã lưu cấu hình bản tin và cảnh báo thành công.')
    } catch (err) {
      if (isAuthTokenError(err)) {
        clearStoredManageToken()
      }
      setErrorMsg(err instanceof Error ? err.message : 'Không thể lưu thay đổi.')
    } finally {
      setSaving(false)
    }
  }

  const handleUnsubscribeFromManage = async () => {
    if (!activeManageToken) return
    setSaving(true)
    setErrorMsg(null)
    try {
      const res = await unsubscribeEmailAlert(activeManageToken, {
        erase_email: eraseEmailOnUnsub,
      })
      clearStoredManageToken()
      unsubCompletedRef.current = true
      setConfirmUnsubOpen(false)
      setUnsubMsg(res.message)
      setViewMode('unsubscribe')
    } catch (err) {
      if (isAuthTokenError(err)) {
        clearStoredManageToken()
      }
      setErrorMsg(err instanceof Error ? err.message : 'Không thể hủy đăng ký.')
    } finally {
      setSaving(false)
    }
  }

  const handleReturnDashboard = () => {
    clearStoredManageToken()
    onReturnToDashboard()
  }

  const handleOpenManageFromConfirm = () => {
    try {
      window.history.replaceState(null, '', '/alerts/manage')
    } catch {
      // Safe fallback in non-browser environments
    }
    setViewMode('manage')
  }

  const toggleSymbol = (sym: string) => {
    setErrorMsg(null)
    setSymbols((prev) => {
      if (prev.includes(sym)) return prev.filter((s) => s !== sym)
      if (prev.length >= MAX_SYMBOLS) {
        setErrorMsg(`Bạn chỉ có thể theo dõi tối đa ${MAX_SYMBOLS} mã ngân hàng cho mỗi email.`)
        return prev
      }
      return [...prev, sym]
    })
  }

  return (
    <div className="max-w-3xl mx-auto space-y-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={handleReturnDashboard}
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Quay lại bảng điều khiển</span>
        </button>
      </div>

      <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] overflow-hidden">
        <div className="px-4 py-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] flex items-center gap-2">
          <Mail className="w-4 h-4 text-[var(--accent-tangerine)]" aria-hidden="true" />
          <h1 className="text-sm font-bold text-[var(--text-primary)]">
            {viewMode === 'confirm'
              ? 'Xác nhận đăng ký bản tin Email'
              : viewMode === 'unsubscribe'
              ? 'Hủy nhận bản tin Email'
              : 'Quản lý bản tin & cảnh báo Email'}
          </h1>
        </div>

        <div className="p-4 space-y-4">
          {loading ? (
            <div className="py-8 text-center text-[var(--text-secondary)] font-mono">
              Đang kiểm tra liên kết xác thực...
            </div>
          ) : errorMsg && !confirmData && !manageData && !unsubMsg ? (
            <div className="p-4 rounded-[8px] bg-rose-500/10 border border-rose-500/35 space-y-2">
              <div className="flex items-center gap-2 font-bold text-rose-600 dark:text-[var(--bear-coral)]">
                <AlertTriangle className="w-4 h-4" aria-hidden="true" />
                <span>Không thể xác thực liên kết</span>
              </div>
              <p className="text-[var(--text-secondary)]">{errorMsg}</p>
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => onOpenSubscribe(viewMode === 'manage' ? 'manage' : 'subscribe')}
                  className="px-3 py-1.5 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold cursor-pointer"
                >
                  {viewMode === 'manage' ? 'Gửi lại liên kết quản lý mới' : 'Đăng ký lại để nhận liên kết mới'}
                </button>
                <button
                  type="button"
                  onClick={handleReturnDashboard}
                  className="px-3 py-1.5 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)] cursor-pointer"
                >
                  Quay lại bảng điều khiển
                </button>
              </div>
            </div>
          ) : viewMode === 'confirm' && confirmData ? (
            <div className="space-y-4">
              <div className="p-3 rounded-[8px] bg-emerald-500/10 border border-emerald-500/35 space-y-1.5">
                <div className="flex items-center gap-2 font-bold text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
                  <span>Đã kích hoạt nhận bản tin cho {confirmData.email_masked}</span>
                </div>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {confirmData.symbols.map((sym) => (
                    <span
                      key={sym}
                      className="px-2 py-0.5 rounded-[6px] font-mono-tabular font-bold bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-primary)]"
                    >
                      {sym}
                    </span>
                  ))}
                </div>
              </div>

              {previewNotice && (
                <div className="p-2.5 rounded-[8px] bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300">
                  {previewNotice}
                </div>
              )}
              {errorMsg && (
                <div role="alert" className="p-2.5 rounded-[8px] bg-rose-500/10 border border-rose-500/30 text-rose-600 dark:text-[var(--bear-coral)]">
                  {errorMsg}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={previewSending || previewRemaining <= 0}
                  onClick={handlePreviewSend}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold hover:brightness-110 disabled:opacity-60 cursor-pointer"
                >
                  <Send className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{previewSending ? 'Đang tổng hợp & gửi...' : 'Gửi bản tin xem trước ngay'}</span>
                </button>
                <button
                  type="button"
                  onClick={handleOpenManageFromConfirm}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)] font-semibold cursor-pointer"
                >
                  <Settings2 className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Quản lý cài đặt</span>
                </button>
              </div>
              <p className="text-[11px] text-[var(--text-muted)] font-mono-tabular">
                Còn {previewRemaining}/3 lượt gửi thử hôm nay.
              </p>
            </div>
          ) : viewMode === 'unsubscribe' && unsubMsg ? (
            <div className="space-y-3">
              <div className="p-3 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                <p className="font-semibold text-[var(--text-primary)]">{unsubMsg}</p>
                <p className="text-[11px] text-[var(--text-secondary)] mt-1">
                  Hệ thống đã dừng mọi lịch gửi bản tin định kỳ và cảnh báo trong phiên cho địa chỉ email này.
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => onOpenSubscribe('subscribe')}
                  className="px-3 py-1.5 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold cursor-pointer"
                >
                  Đăng ký lại
                </button>
                <button
                  type="button"
                  onClick={handleReturnDashboard}
                  className="px-3 py-1.5 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)] cursor-pointer"
                >
                  Quay lại bảng điều khiển
                </button>
              </div>
            </div>
          ) : viewMode === 'manage' && manageData ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                <div>
                  <div className="font-mono font-bold text-[var(--text-primary)]">
                    {manageData.email_masked}
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    Trạng thái:{' '}
                    <strong className={manageData.status === 'ACTIVE' ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600'}>
                      {manageData.status === 'ACTIVE' ? 'Đang hoạt động' : 'Đang tạm dừng'}
                    </strong>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={previewSending || previewRemaining <= 0 || manageData.status !== 'ACTIVE'}
                    onClick={handlePreviewSend}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold disabled:opacity-60 cursor-pointer"
                  >
                    <Send className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Gửi bản tin xem trước ngay ({previewRemaining}/3)</span>
                  </button>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => handleSaveManage(manageData.status === 'ACTIVE' ? 'PAUSED' : 'ACTIVE')}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-primary)] cursor-pointer"
                  >
                    {manageData.status === 'ACTIVE' ? (
                      <>
                        <PauseCircle className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Tạm dừng</span>
                      </>
                    ) : (
                      <>
                        <PlayCircle className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Tiếp tục</span>
                      </>
                    )}
                  </button>
                </div>
              </div>

              {saveNotice && (
                <div className="p-2.5 rounded-[8px] bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300">
                  {saveNotice}
                </div>
              )}
              {previewNotice && (
                <div className="p-2.5 rounded-[8px] bg-emerald-500/10 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300">
                  {previewNotice}
                </div>
              )}
              {errorMsg && (
                <div role="alert" className="p-2.5 rounded-[8px] bg-rose-500/10 border border-rose-500/30 text-rose-600 dark:text-[var(--bear-coral)]">
                  {errorMsg}
                </div>
              )}

              <div className="space-y-1.5">
                <span className="font-bold text-[var(--text-primary)]">
                  Danh sách mã đang theo dõi ({symbols.length}/{MAX_SYMBOLS})
                </span>
                <div className="grid grid-cols-6 sm:grid-cols-9 gap-1.5">
                  {ALL_BANK_SYMBOLS.map((sym) => {
                    const active = symbols.includes(sym)
                    return (
                      <button
                        key={sym}
                        type="button"
                        aria-pressed={active}
                        onClick={() => toggleSymbol(sym)}
                        className={`py-1 rounded-[6px] font-mono-tabular text-[11px] font-semibold border cursor-pointer ${
                          active
                            ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent'
                            : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] border-[var(--border-hairline)]'
                        }`}
                      >
                        {sym}
                      </button>
                    )
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <label className="space-y-1">
                  <span className="text-[11px] text-[var(--text-secondary)] block">Tần suất bản tin</span>
                  <select
                    value={frequency}
                    onChange={(e) => {
                      const nextFreq = e.target.value as AlertFrequency
                      setFrequency(nextFreq)
                      if (nextFreq === 'ALERTS_ONLY') setIntradayEnabled(true)
                    }}
                    className="w-full px-2 py-1.5 rounded-[6px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)]"
                  >
                    <option value="DAILY">Sáng 07:30 (T2 đến T6)</option>
                    <option value="WEEKLY">Tuần (Thứ 2, 07:30)</option>
                    <option value="ALERTS_ONLY">Chỉ cảnh báo biến động</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-[var(--text-secondary)] block">Biến động giá từ (%)</span>
                  <input
                    type="number"
                    min={0.5}
                    max={15}
                    step={0.5}
                    value={priceInput}
                    onChange={(e) => setPriceInput(e.target.value)}
                    className="w-full px-2 py-1.5 rounded-[6px] font-mono-tabular bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)]"
                  />
                </label>
                <label
                  className="space-y-1"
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
                    className="w-full px-2 py-1.5 rounded-[6px] font-mono-tabular bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)]"
                  />
                </label>
              </div>

              <div className="space-y-1.5 text-[11px] text-[var(--text-secondary)]">
                <label className="flex items-center gap-2 font-medium text-[var(--text-primary)] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={frequency === 'ALERTS_ONLY' ? true : intradayEnabled}
                    disabled={frequency === 'ALERTS_ONLY'}
                    onChange={(e) => setIntradayEnabled(e.target.checked)}
                    className="accent-[var(--accent-tangerine)]"
                  />
                  <span>Bật cảnh báo biến động trong phiên (09:30 đến 14:45)</span>
                </label>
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

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-hairline)]">
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => handleSaveManage()}
                  className="px-4 py-1.5 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold cursor-pointer"
                >
                  {saving ? 'Đang lưu...' : 'Lưu thay đổi'}
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => setConfirmUnsubOpen(true)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-[8px] text-rose-600 dark:text-[var(--bear-coral)] border border-rose-500/35 hover:bg-rose-500/10 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Hủy đăng ký nhận tin</span>
                </button>
              </div>

              {confirmUnsubOpen && (
                <div className="p-3 rounded-[8px] bg-rose-500/10 border border-rose-500/35 space-y-2.5">
                  <p className="font-bold text-rose-600 dark:text-[var(--bear-coral)]">
                    Xác nhận dừng nhận bản tin &amp; cảnh báo Email
                  </p>
                  <label className="flex items-start gap-2 cursor-pointer text-[var(--text-primary)]">
                    <input
                      type="checkbox"
                      checked={eraseEmailOnUnsub}
                      onChange={(e) => setEraseEmailOnUnsub(e.target.checked)}
                      className="mt-0.5 accent-rose-600"
                    />
                    <span>
                      <span className="font-semibold block">Xóa hẳn địa chỉ email khỏi hệ thống</span>
                      <span className="text-[11px] text-[var(--text-secondary)]">
                        Xóa toàn bộ địa chỉ email mã hóa, danh sách mã theo dõi và ngưỡng cảnh báo của bạn.
                      </span>
                    </span>
                  </label>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={saving}
                      onClick={handleUnsubscribeFromManage}
                      className="px-3 py-1.5 rounded-[8px] bg-rose-600 text-white font-semibold hover:bg-rose-700 disabled:opacity-60 cursor-pointer"
                    >
                      {saving ? 'Đang xử lý...' : 'Xác nhận hủy đăng ký'}
                    </button>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => setConfirmUnsubOpen(false)}
                      className="px-3 py-1.5 rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-primary)] cursor-pointer"
                    >
                      Giữ lại đăng ký
                    </button>
                  </div>
                </div>
              )}

              {manageData.delivery_history.length > 0 && (
                <div className="space-y-1.5 pt-2 border-t border-[var(--border-hairline)]">
                  <span className="font-bold text-[var(--text-primary)]">
                    Lịch sử gửi gần nhất (tối đa 10 thư)
                  </span>
                  <div className="overflow-x-auto border border-[var(--border-hairline)] rounded-[8px]">
                    <table className="w-full text-left border-collapse text-[11px]">
                      <thead className="bg-[var(--bg-surface-subtle)] text-[var(--text-muted)]">
                        <tr>
                          <th className="px-2.5 py-1.5 font-semibold">Loại</th>
                          <th className="px-2.5 py-1.5 font-semibold">Tiêu đề</th>
                          <th className="px-2.5 py-1.5 font-semibold text-center">Trạng thái</th>
                          <th className="px-2.5 py-1.5 font-semibold text-right">Thời gian</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-hairline)]">
                        {manageData.delivery_history.map((item) => (
                          <tr key={item.id}>
                            <td className="px-2.5 py-1.5 font-mono uppercase text-[var(--text-secondary)]">
                              {item.job_type}
                            </td>
                            <td className="px-2.5 py-1.5 text-[var(--text-primary)]">{item.subject}</td>
                            <td className="px-2.5 py-1.5 text-center font-mono">
                              <span
                                className={
                                  item.status === 'SENT'
                                    ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                                    : item.status === 'DEAD_LETTER'
                                    ? 'text-rose-600 dark:text-[var(--bear-coral)] font-semibold'
                                    : 'text-amber-600'
                                }
                              >
                                {item.status}
                              </span>
                            </td>
                            <td className="px-2.5 py-1.5 text-right font-mono-tabular text-[var(--text-secondary)]">
                              {(item.sent_at || item.created_at).slice(0, 16).replace('T', ' ')}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  )
}
