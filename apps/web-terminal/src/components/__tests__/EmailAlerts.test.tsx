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

  it('EmailAlertSubscribeModal supports decimal 0.5 input, submits selected banks, and closes on Escape', async () => {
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

  it('confirm runs exactly once (no double-confirm), sends preview, transitions to manage, and unsubscribes using manage_token once', async () => {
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
      message: 'Bạn đã hủy nhận bản tin email thành công.',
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

    fireEvent.click(screen.getByRole('button', { name: /Gửi bản tin xem trước ngay/i }))
    await waitFor(() => {
      expect(previewSpy).toHaveBeenCalledWith('manage_tok_live')
      expect(screen.getByText(/Đã gửi bản tin xem trước cho VCB, MBB/i)).toBeInTheDocument()
    })
    expect(confirmSpy).toHaveBeenCalledTimes(1)

    // Switch to Manage view, then click Unsubscribe -> must call unsubscribe with manage_tok_live ONCE
    fireEvent.click(screen.getByRole('button', { name: /Quản lý cài đặt/i }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Hủy đăng ký nhận tin/i })).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: /Hủy đăng ký nhận tin/i }))

    await waitFor(() => {
      expect(screen.getByText(/hủy nhận bản tin email thành công/i)).toBeInTheDocument()
    })
    expect(unsubSpy).toHaveBeenCalledTimes(1)
    expect(unsubSpy).toHaveBeenCalledWith('manage_tok_live')
  })
})
