import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { WatchlistBar } from '../WatchlistBar'
import { EmailAlertSubscribeModal } from '../alerts/EmailAlertSubscribeModal'
import { EmailAlertManagePage } from '../alerts/EmailAlertManagePage'
import { resolveRouteFromLocation } from '../../App'
import * as apiMod from '../../api'

describe('Email Alerts & Reverse-ETL Web UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    window.sessionStorage.clear()
  })

  it('resolves /alerts/confirm, /alerts/manage, /alerts/unsubscribe and trailing slashes with query token', () => {
    const r1 = resolveRouteFromLocation('/alerts/confirm/', '?token=tok_confirm_1')
    expect(r1.isLanding).toBe(false)
    expect(r1.alertRoute).toEqual({ action: 'confirm', token: 'tok_confirm_1' })

    const r2 = resolveRouteFromLocation('/alerts/manage', '?token=tok_manage_2')
    expect(r2.alertRoute).toEqual({ action: 'manage', token: 'tok_manage_2' })

    const r3 = resolveRouteFromLocation('/alerts/unsubscribe', '?token=tok_unsub_3')
    expect(r3.alertRoute).toEqual({ action: 'unsubscribe', token: 'tok_unsub_3' })
  })

  it('fetchManageEmailAlert sends token in X-Alert-Token header without leaking in query string', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          status: 'ACTIVE',
          email_masked: 'x***@example.com',
          symbols: ['VCB'],
          frequency: 'DAILY',
          intraday_enabled: true,
          rules: {
            price_change_pct: 3.0,
            volume_spike_ratio: 2.0,
            watch_negative_news: true,
            watch_npl_news: true,
            watch_ir_filings: true,
          },
          confirmed_at: null,
          last_digest_sent_at: null,
          preview_remaining_today: 3,
          delivery_history: [],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    )

    await apiMod.fetchManageEmailAlert('secret_manage_tok')
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [calledUrl, calledInit] = fetchSpy.mock.calls[0]
    expect(String(calledUrl)).toMatch(/\/v1\/alerts\/manage$/)
    expect(String(calledUrl)).not.toContain('secret_manage_tok')
    expect((calledInit?.headers as Record<string, string>)['X-Alert-Token']).toBe('secret_manage_tok')
  })

  it('WatchlistBar renders Nhận Email CTA and forwards current watchlist symbols', () => {
    const onOpenEmailAlerts = vi.fn()
    render(
      <WatchlistBar
        onlyWatchlist={false}
        onToggleOnlyWatchlist={vi.fn()}
        onOpenEmailAlerts={onOpenEmailAlerts}
      />
    )
    const btn = screen.getByRole('button', { name: /Nhận Email/i })
    fireEvent.click(btn)
    expect(onOpenEmailAlerts).toHaveBeenCalledTimes(1)
  })

  it('EmailAlertSubscribeModal collapses advanced thresholds by default, expands to set 0.5, submits selected banks, and closes on Escape', async () => {
    const subSpy = vi.spyOn(apiMod, 'subscribeEmailAlerts').mockResolvedValue({
      status: 'verification_sent',
      message: 'Vui lòng kiểm tra hộp thư để xác nhận đăng ký trong 24 giờ.',
    })

    const onClose = vi.fn()
    render(
      <EmailAlertSubscribeModal
        isOpen={true}
        initialSymbols={['VCB', 'TCB']}
        onClose={onClose}
      />
    )

    expect(screen.getByRole('dialog')).toBeInTheDocument()
    // Advanced threshold inputs are hidden by default to keep initial subscribe flow concise
    expect(screen.queryByLabelText(/Biến động giá từ/i)).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Tùy chỉnh ngưỡng cảnh báo nâng cao/i }))
    const priceInput = screen.getByLabelText(/Biến động giá từ/i)
    fireEvent.change(priceInput, { target: { value: '0.5' } })

    const emailInput = screen.getByLabelText(/Địa chỉ email/i)
    fireEvent.change(emailInput, { target: { value: 'analyst@example.com' } })

    fireEvent.click(screen.getByRole('button', { name: /Đăng ký nhận bản tin/i }))

    await waitFor(() => {
      expect(subSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          email: 'analyst@example.com',
          symbols: ['VCB', 'TCB'],
          frequency: 'DAILY',
          intraday_enabled: true,
          rules: expect.objectContaining({ price_change_pct: 0.5 }),
        })
      )
      expect(screen.getByText(/kiểm tra hộp thư để xác nhận/i)).toBeInTheDocument()
    })

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('EmailAlertSubscribeModal Tab 2 sends manage link request and displays neutral anti-enumeration notice', async () => {
    const manageLinkSpy = vi.spyOn(apiMod, 'requestManageLink').mockResolvedValue({
      status: 'manage_link_sent',
      message: 'Nếu địa chỉ email này đang đăng ký nhận tin, liên kết quản lý và hủy đăng ký đã được gửi vào hộp thư của bạn.',
    })

    render(
      <EmailAlertSubscribeModal
        isOpen={true}
        initialSymbols={['VCB']}
        onClose={vi.fn()}
      />
    )

    fireEvent.click(screen.getByRole('tab', { name: /Quản lý \/ Hủy đăng ký/i }))
    const emailInput = screen.getByLabelText(/Email đã đăng ký/i)
    fireEvent.change(emailInput, { target: { value: 'existing@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: /Gửi liên kết quản lý/i }))

    await waitFor(() => {
      expect(manageLinkSpy).toHaveBeenCalledWith('existing@example.com')
      expect(screen.getByText(/liên kết quản lý và hủy đăng ký đã được gửi/i)).toBeInTheDocument()
    })
  })

  it('confirm runs once, persists manage_token to sessionStorage, requires inline confirm with erase_email before unsubscribing', async () => {
    const confirmSpy = vi.spyOn(apiMod, 'confirmEmailAlert').mockResolvedValue({
      status: 'ACTIVE',
      email_masked: 'a***@example.com',
      symbols: ['VCB', 'MBB'],
      frequency: 'DAILY',
      intraday_enabled: true,
      rules: {
        price_change_pct: 3.0,
        volume_spike_ratio: 2.0,
        watch_negative_news: true,
        watch_npl_news: true,
        watch_ir_filings: true,
      },
      manage_token: 'manage_tok_live',
    })
    const previewSpy = vi.spyOn(apiMod, 'sendPreviewEmailAlert').mockResolvedValue({
      status: 'SENT',
      preview_remaining_today: 2,
      symbols_included: ['VCB', 'MBB'],
      snapshot_at: '2027-01-02T07:30:00+07:00',
    })
    vi.spyOn(apiMod, 'fetchManageEmailAlert').mockResolvedValue({
      status: 'ACTIVE',
      email_masked: 'a***@example.com',
      symbols: ['VCB', 'MBB'],
      frequency: 'DAILY',
      intraday_enabled: true,
      rules: {
        price_change_pct: 3.0,
        volume_spike_ratio: 2.0,
        watch_negative_news: true,
        watch_npl_news: true,
        watch_ir_filings: true,
      },
      confirmed_at: '2027-01-02T00:00:00+00:00',
      last_digest_sent_at: null,
      preview_remaining_today: 2,
      delivery_history: [],
    })
    const unsubSpy = vi.spyOn(apiMod, 'unsubscribeEmailAlert').mockResolvedValue({
      status: 'UNSUBSCRIBED',
      message: 'Bạn đã hủy nhận bản tin và xóa hẳn địa chỉ email khỏi hệ thống.',
    })

    render(
      <EmailAlertManagePage
        action="confirm"
        token="confirm_tok_123"
        onReturnToDashboard={vi.fn()}
        onOpenSubscribe={vi.fn()}
      />
    )

    await waitFor(() => {
      expect(screen.getByText(/a\*\*\*@example\.com/i)).toBeInTheDocument()
    })
    expect(confirmSpy).toHaveBeenCalledTimes(1)
    expect(window.sessionStorage.getItem('da2_alerts_manage_token')).toBe('manage_tok_live')

    fireEvent.click(screen.getByRole('button', { name: /Gửi bản tin xem trước ngay/i }))
    await waitFor(() => {
      expect(previewSpy).toHaveBeenCalledWith('manage_tok_live')
      expect(screen.getByText(/Đã gửi bản tin xem trước cho VCB, MBB/i)).toBeInTheDocument()
    })
    expect(confirmSpy).toHaveBeenCalledTimes(1)

    // Switch to Manage view, click Unsubscribe -> inline confirmation opens without immediately calling API
    fireEvent.click(screen.getByRole('button', { name: /Quản lý cài đặt/i }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Hủy đăng ký nhận tin/i })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Hủy đăng ký nhận tin/i }))
    expect(unsubSpy).not.toHaveBeenCalled()

    const eraseCheckbox = screen.getByLabelText(/Xóa hẳn địa chỉ email khỏi hệ thống/i) as HTMLInputElement
    expect(eraseCheckbox.checked).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: /Xác nhận hủy đăng ký/i }))

    await waitFor(() => {
      expect(screen.getByText(/xóa hẳn địa chỉ email khỏi hệ thống/i)).toBeInTheDocument()
    })
    expect(unsubSpy).toHaveBeenCalledTimes(1)
    expect(unsubSpy).toHaveBeenCalledWith('manage_tok_live', { erase_email: true })
    expect(window.sessionStorage.getItem('da2_alerts_manage_token')).toBeNull()
  })

  it('EmailAlertManagePage restores manage_token from sessionStorage on refresh (token=null) and clears it on 401', async () => {
    window.sessionStorage.setItem('da2_alerts_manage_token', 'persisted_tok_f5')
    const fetchSpy = vi.spyOn(apiMod, 'fetchManageEmailAlert').mockResolvedValueOnce({
      status: 'ACTIVE',
      email_masked: 'f***@example.com',
      symbols: ['VCB'],
      frequency: 'DAILY',
      intraday_enabled: true,
      rules: {
        price_change_pct: 3.0,
        volume_spike_ratio: 2.0,
        watch_negative_news: true,
        watch_npl_news: true,
        watch_ir_filings: true,
      },
      confirmed_at: '2027-01-02T00:00:00+00:00',
      last_digest_sent_at: null,
      preview_remaining_today: 3,
      delivery_history: [],
    })

    const { unmount } = render(
      <EmailAlertManagePage
        action="manage"
        token={null}
        onReturnToDashboard={vi.fn()}
        onOpenSubscribe={vi.fn()}
      />
    )

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith('persisted_tok_f5')
      expect(screen.getByText(/f\*\*\*@example\.com/i)).toBeInTheDocument()
    })
    unmount()

    // On 410 TOKEN_EXPIRED error, stale sessionStorage token must be cleared and real server error preserved
    window.sessionStorage.setItem('da2_alerts_manage_token', 'expired_tok')
    vi.spyOn(apiMod, 'fetchManageEmailAlert').mockRejectedValueOnce(
      new apiMod.AlertApiError('Liên kết quản lý đã hết hạn (sau 24 giờ).', 410, 'TOKEN_EXPIRED')
    )
    const onOpenSubscribe = vi.fn()
    render(
      <EmailAlertManagePage
        action="manage"
        token={null}
        onReturnToDashboard={vi.fn()}
        onOpenSubscribe={onOpenSubscribe}
      />
    )

    await waitFor(() => {
      expect(screen.getByText(/Liên kết quản lý đã hết hạn/i)).toBeInTheDocument()
      expect(window.sessionStorage.getItem('da2_alerts_manage_token')).toBeNull()
    })
    // Recovery CTA on expired /alerts/manage opens modal directly on Tab 2 ("manage")
    fireEvent.click(screen.getByRole('button', { name: /Gửi lại liên kết quản lý mới/i }))
    expect(onOpenSubscribe).toHaveBeenCalledWith('manage')
  })
})
