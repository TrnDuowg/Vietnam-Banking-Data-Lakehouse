import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { AboutFeedbackModal } from '../AboutFeedbackModal'
import { FEEDBACK_FORM_URL, PROJECT_GITHUB_URL, AUTHOR_EMAIL } from '../../config/features'

describe('AboutFeedbackModal Component', () => {
  beforeEach(() => {
    Object.assign(navigator, {
      clipboard: {
        writeText: vi.fn().mockResolvedValue(undefined),
      },
    })
  })

  it('does not render when isOpen is false', () => {
    const onClose = vi.fn()
    render(<AboutFeedbackModal isOpen={false} onClose={onClose} />)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('renders author info, contact email, disclaimer, and Google Form link when open', () => {
    const onClose = vi.fn()
    render(<AboutFeedbackModal isOpen={true} onClose={onClose} />)

    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByText(/Trần Dương/i)).toBeInTheDocument()
    expect(screen.getByText(new RegExp(AUTHOR_EMAIL, 'i'))).toBeInTheDocument()
    expect(screen.getByText(/không phải khuyến nghị đầu tư/i)).toBeInTheDocument()

    const githubLink = screen.getByRole('link', { name: /GitHub/i })
    expect(githubLink).toHaveAttribute('href', PROJECT_GITHUB_URL)
    expect(githubLink).toHaveAttribute('target', '_blank')
    expect(githubLink).toHaveAttribute('rel', expect.stringContaining('noopener'))

    const formLink = screen.getByRole('link', { name: /Mở Google Form góp ý/i })
    expect(formLink).toHaveAttribute('href', FEEDBACK_FORM_URL)
    expect(formLink).toHaveAttribute('target', '_blank')
    expect(formLink).toHaveAttribute('rel', expect.stringContaining('noopener'))
  })

  it('copies author email to clipboard and announces confirmation', async () => {
    const onClose = vi.fn()
    render(<AboutFeedbackModal isOpen={true} onClose={onClose} />)

    const copyBtn = screen.getByRole('button', { name: /Sao chép email liên hệ/i })
    fireEvent.click(copyBtn)

    await waitFor(() => {
      expect(navigator.clipboard.writeText).toHaveBeenCalledWith(AUTHOR_EMAIL)
      expect(screen.getByText(/Đã chép/i)).toBeInTheDocument()
    })
  })

  it('closes when pressing Escape key', () => {
    const onClose = vi.fn()
    render(<AboutFeedbackModal isOpen={true} onClose={onClose} />)

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})
