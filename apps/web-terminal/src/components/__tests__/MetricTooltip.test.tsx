import { describe, it, expect } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MetricTooltip, METRIC_EXPLANATIONS } from '../MetricTooltip'

describe('MetricTooltip Component', () => {
  it('renders metric label and info icon', () => {
    render(<MetricTooltip metric="PB" label="P/B" />)
    expect(screen.getByText('P/B')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /giải thích chỉ số p\/b/i })).toBeInTheDocument()
  })

  it('reveals explanation when info button is hovered or clicked', () => {
    render(<MetricTooltip metric="ROE" label="ROE" />)
    const btn = screen.getByRole('button', { name: /giải thích chỉ số roe/i })

    fireEvent.mouseEnter(btn)
    const explanation = screen.getByText(METRIC_EXPLANATIONS.ROE.definition)
    expect(explanation).toBeInTheDocument()
    expect(screen.getAllByText(/chuẩn an toàn/i).length).toBeGreaterThanOrEqual(1)
  })
})
