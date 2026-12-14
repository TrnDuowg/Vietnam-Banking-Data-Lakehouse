import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { PipelineOpsPage } from '../pages/PipelineOpsPage'
import { DataPipelineFlow } from '../components/DataPipelineFlow'
import { DataCatalogPage } from '../pages/DataCatalogPage'
import { useAuthStore } from '../stores/authStore'
import { opsApi } from '../api/opsApi'
import type { UserInfo, UserRole } from '../api/types'

vi.mock('../api/opsApi', () => ({
  opsApi: {
    getPipelineTelemetry: vi.fn(),
    getSlaFreshness: vi.fn(),
    getDocuments: vi.fn(),
    getQuarantineRecords: vi.fn(),
    triggerPipelineRun: vi.fn(),
    cancelPipelineRun: vi.fn(),
    testAlert: vi.fn(),
    getAuditStats: vi.fn(),
    getCatalogOverview: vi.fn(),
    getCatalogDictionary: vi.fn(),
    getExecutionStatus: vi.fn(),
    listPipelineRuns: vi.fn(),
    listAirflowDags: vi.fn(),
    getPipelineRun: vi.fn(),
    getPipelineRunLogs: vi.fn(),
  },
}))

function makeQueryWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

function setAuthRoles(roles: UserRole[]) {
  const user: UserInfo = {
    user_id: 'usr-test',
    username: roles.includes('ROLE_ADMIN') ? 'admin' : 'de_user',
    full_name: 'Test Operator',
    email: 'test@lakehouse.local',
    roles,
    is_active: true,
  }
  useAuthStore.setState({
    token: 'test-token',
    user,
    isAuthenticated: true,
    isLoading: false,
  })
}

const mockTelemetry = {
  status: 'HEALTHY',
  writer_busy: false,
  active_run_id: null,
  queue_depth: 0,
  total_records_bronze: 150000,
  total_records_silver: 145000,
  total_records_gold: 140000,
  total_quarantine_records: 189,
  quarantine_counts: {
    market: 123,
    news: 45,
    financial: 6,
    filings: 7,
    macro: 8,
  },
  jobs: [
    {
      job_id: 'job_forensic_audit',
      name: 'Kiểm toán Pháp y (Forensic Audit)',
      layer: 'GOVERNANCE',
      status: 'SUCCESS',
      records_processed: 1000,
      success_rate_pct: 100,
      last_run: '2026-12-01 12:00:00',
      last_run_id: 'run_01',
    },
  ],
  dq_gates: [
    {
      gate_id: 'GATE_1',
      name: 'OHLCV Sanity',
      description: 'Checks OHLCV bounds',
      passed_count: 10000,
      quarantined_count: 123,
      pass_rate_pct: 98.78,
    },
  ],
}

const mockOverview41 = {
  total_tables: 41,
  total_schemas: 5,
  total_rows: 520000,
  database_path: 'storage/data/banking_lakehouse.duckdb',
  schemas: [
    {
      schema_name: 'gold',
      description: 'Analytical star schema',
      table_count: 20,
      tables: [
        {
          schema_name: 'gold',
          table_name: 'fact_market_bars',
          description: 'Daily banking market bars',
          row_count: 92400,
          column_count: 14,
        },
      ],
    },
    {
      schema_name: 'silver',
      description: 'Curated zone',
      table_count: 21,
      tables: [],
    },
  ],
}

describe('PipelineOpsPage, DataPipelineFlow & DataCatalogPage (SPEC_23)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    setAuthRoles(['ROLE_ADMIN'])
    vi.mocked(opsApi.getPipelineTelemetry).mockResolvedValue(mockTelemetry as never)
    vi.mocked(opsApi.getSlaFreshness).mockResolvedValue({
      overall_status: 'PASS',
      expected_eod_date: '2026-12-01',
      storage: {
        free_disk_gb: 120,
        total_disk_gb: 500,
        gold_parquet_files: 32,
        gold_parquet_mb: 88,
      },
      tables: [],
    } as never)
    vi.mocked(opsApi.getQuarantineRecords).mockResolvedValue({
      type: 'market',
      total: 123,
      limit: 50,
      offset: 0,
      items: [],
    } as never)
    vi.mocked(opsApi.getCatalogOverview).mockResolvedValue(mockOverview41 as never)
    vi.mocked(opsApi.getAuditStats).mockResolvedValue({
      total_logs: 10,
      average_latency_ms: 12.4,
      errors_401: 0,
      errors_403: 0,
      errors_429: 0,
      errors_5xx: 0,
      queue_pending: 0,
      dropped_logs: 0,
      top_offenders: [],
    } as never)
  })

  afterEach(() => {
    cleanup()
  })

  it('renders 4 sub-tabs, all 5 Quarantine partitions with live counts, and forwards type + error_code filters', async () => {
    const Wrapper = makeQueryWrapper()
    render(<PipelineOpsPage />, { wrapper: Wrapper })

    expect(screen.getByRole('button', { name: 'Tổng quan & Lưu lượng' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Điều khiển Thực thi' })).toBeInTheDocument()
    const dlqTabBtn = screen.getByRole('button', { name: 'Vùng Cách ly DLQ' })
    expect(dlqTabBtn).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Kho Hồ sơ PDF' })).toBeInTheDocument()

    fireEvent.click(dlqTabBtn)

    await waitFor(() => {
      expect(screen.getByText('Thị trường (Market)')).toBeInTheDocument()
      expect(screen.getByText('123')).toBeInTheDocument()
      expect(screen.getByText('Tin tức (News)')).toBeInTheDocument()
      expect(screen.getByText('45')).toBeInTheDocument()
      expect(screen.getByText('BCTC (Financial)')).toBeInTheDocument()
      expect(screen.getByText('6')).toBeInTheDocument()
      expect(screen.getByText('Hồ sơ PDF (Filings)')).toBeInTheDocument()
      expect(screen.getByText('7')).toBeInTheDocument()
      expect(screen.getByText('Vĩ mô (Macro)')).toBeInTheDocument()
      expect(screen.getByText('8')).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Vĩ mô \(Macro\)/i }))
    const filterInput = screen.getByLabelText('Lọc bản ghi Quarantine theo mã lỗi')
    fireEvent.change(filterInput, { target: { value: 'ERR_MACRO_STALE' } })

    await waitFor(() => {
      expect(opsApi.getQuarantineRecords).toHaveBeenLastCalledWith({
        type: 'macro',
        error_code: 'ERR_MACRO_STALE',
        limit: 50,
        offset: 0,
      })
    })
  })

  it('guards opsApi.getAuditStats in DataPipelineFlow by RBAC (skips for DE/Viewer, calls for Admin)', async () => {
    setAuthRoles(['ROLE_DATA_ENGINEER'])
    const WrapperDE = makeQueryWrapper()
    render(<DataPipelineFlow />, { wrapper: WrapperDE })

    await waitFor(() => {
      expect(opsApi.getPipelineTelemetry).toHaveBeenCalled()
    })
    expect(opsApi.getAuditStats).not.toHaveBeenCalled()

    cleanup()
    vi.clearAllMocks()

    setAuthRoles(['ROLE_VIEWER'])
    const WrapperViewer = makeQueryWrapper()
    render(<DataPipelineFlow />, { wrapper: WrapperViewer })

    await waitFor(() => {
      expect(opsApi.getPipelineTelemetry).toHaveBeenCalled()
    })
    expect(opsApi.getAuditStats).not.toHaveBeenCalled()

    cleanup()
    vi.clearAllMocks()

    setAuthRoles(['ROLE_ADMIN'])
    const WrapperAdmin = makeQueryWrapper()
    render(<DataPipelineFlow />, { wrapper: WrapperAdmin })

    await waitFor(() => {
      expect(opsApi.getAuditStats).toHaveBeenCalledTimes(1)
    })
  })

  it('displays dynamic table count from opsApi.getCatalogOverview in DataCatalogPage', async () => {
    const Wrapper = makeQueryWrapper()
    render(<DataCatalogPage />, { wrapper: Wrapper })

    await waitFor(() => {
      expect(screen.getByText('41 BẢNG / 5 SCHEMAS')).toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: 'TỪ ĐIỂN 41 BẢNG' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'TẤT CẢ SCHEMAS (41)' })).toBeInTheDocument()
    expect(screen.queryByText(/36 BẢNG/i)).not.toBeInTheDocument()
  })
})
