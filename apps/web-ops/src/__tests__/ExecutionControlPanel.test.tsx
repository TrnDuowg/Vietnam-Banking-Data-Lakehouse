import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ExecutionControlPanel } from '../components/pipeline-control/ExecutionControlPanel'
import { opsApi } from '../api/opsApi'

vi.mock('../api/opsApi', () => ({
  opsApi: {
    getExecutionStatus: vi.fn(),
    listPipelineRuns: vi.fn(),
    listAirflowDags: vi.fn(),
    listAirflowDagRuns: vi.fn(),
    getAirflowTaskInstances: vi.fn(),
    getAirflowTaskLog: vi.fn(),
    triggerPipelineRun: vi.fn(),
    triggerAirflowDag: vi.fn(),
    cancelPipelineRun: vi.fn(),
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

const mockExecStatus = {
  writer_busy: false,
  active_run_id: null,
  queue_depth: 0,
  airflow_status: {
    configured: true,
    base_url: 'http://localhost:8080/api/v1',
    online: false,
    status: 'OFFLINE',
    detail: 'Connection refused to Airflow webserver on :8080',
  },
  jobs: [
    {
      job_id: 'job_forensic_audit',
      name: 'Kiểm toán Pháp y Toàn diện (Forensic Audit)',
      layer: 'GOVERNANCE',
      script_rel_path: 'apps/data_pipelines/cli_05_run_forensic_audit.py',
      requires_duckdb_write: false,
      airflow_dag_id: 'dag_04_quant_analytics_and_p2',
      last_run_id: null,
      last_status: null,
      last_run_at: null,
    },
    {
      job_id: 'job_silver_curation',
      name: 'Chuẩn hóa Silver & Đếm Quarantine',
      layer: 'SILVER',
      script_rel_path: 'apps/data_pipelines/cli_02_run_silver_curation.py',
      requires_duckdb_write: true,
      airflow_dag_id: 'dag_01_daily_eod_pipeline',
      last_run_id: 'run_prev_01',
      last_status: 'SUCCESS',
      last_run_at: '2026-12-01T10:00:00Z',
    },
  ],
}

describe('ExecutionControlPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(opsApi.getExecutionStatus).mockResolvedValue(mockExecStatus as never)
    vi.mocked(opsApi.listPipelineRuns).mockResolvedValue({
      items: [
        {
          run_id: 'run_prev_01',
          job_id: 'job_silver_curation',
          execution_mode: 'LOCAL_CLI',
          target_ref: 'cli_02_run_silver_curation.py',
          external_run_id: null,
          status: 'SUCCESS',
          triggered_by: 'admin',
          created_at: '2026-12-01T09:59:00Z',
          started_at: '2026-12-01T09:59:01Z',
          finished_at: '2026-12-01T10:00:00Z',
          duration_sec: 59.0,
          exit_code: 0,
          log_file_path: 'ops_pipeline_logs/run_prev_01.log',
          error_summary: null,
        },
      ],
      total: 1,
      limit: 25,
      offset: 0,
    } as never)
    vi.mocked(opsApi.listAirflowDags).mockResolvedValue({
      airflow_status: mockExecStatus.airflow_status,
      dags: [],
    } as never)
    vi.mocked(opsApi.triggerPipelineRun).mockResolvedValue({
      run_id: 'run_audit_live_99',
      job_id: 'job_forensic_audit',
      execution_mode: 'LOCAL_CLI',
      target_ref: 'apps/data_pipelines/cli_05_run_forensic_audit.py',
      external_run_id: null,
      status: 'QUEUED',
      triggered_by: 'admin',
      created_at: '2026-12-01T16:30:00Z',
      started_at: null,
      finished_at: null,
      duration_sec: null,
      exit_code: null,
      log_file_path: 'ops_pipeline_logs/run_audit_live_99.log',
      error_summary: null,
    } as never)
    vi.mocked(opsApi.getPipelineRun).mockResolvedValue({
      run_id: 'run_audit_live_99',
      job_id: 'job_forensic_audit',
      execution_mode: 'LOCAL_CLI',
      target_ref: 'apps/data_pipelines/cli_05_run_forensic_audit.py',
      external_run_id: null,
      status: 'SUCCESS',
      triggered_by: 'admin',
      created_at: '2026-12-01T16:30:00Z',
      started_at: '2026-12-01T16:30:01Z',
      finished_at: '2026-12-01T16:30:04Z',
      duration_sec: 3.0,
      exit_code: 0,
      log_file_path: 'ops_pipeline_logs/run_audit_live_99.log',
      error_summary: null,
    } as never)
    vi.mocked(opsApi.getPipelineRunLogs).mockResolvedValue({
      run_id: 'run_audit_live_99',
      status: 'SUCCESS',
      log_file_path: 'ops_pipeline_logs/run_audit_live_99.log',
      tail_lines: 300,
      total_lines: 2,
      truncated: false,
      content: '[FORENSIC AUDIT] ZERO LOOKAHEAD LEAKAGE DETECTED\nEXIT_CODE=0',
    } as never)
  })

  afterEach(() => {
    cleanup()
  })

  it('renders Local CLI jobs alongside graceful AIRFLOW OFFLINE banner without blocking Local CLI', async () => {
    const Wrapper = makeQueryWrapper()
    render(<ExecutionControlPanel canOperate={true} />, { wrapper: Wrapper })

    await waitFor(() => {
      expect(screen.getByText('Kiểm toán Pháp y Toàn diện (Forensic Audit)')).toBeInTheDocument()
    })

    expect(screen.getByText('OFFLINE')).toBeInTheDocument()
    expect(screen.getByText(/Airflow Docker đang Offline — Mục A \(Local CLI\) vẫn chạy bình thường/i)).toBeInTheDocument()

    const runButtons = screen.getAllByRole('button', { name: /Chạy Local CLI/i })
    expect(runButtons).toHaveLength(2)
    expect(runButtons[0]).toBeEnabled()
  })

  it('triggers triggerPipelineRun and opens RunLogDrawer with real fetched logs when canOperate=true', async () => {
    const Wrapper = makeQueryWrapper()
    render(<ExecutionControlPanel canOperate={true} />, { wrapper: Wrapper })

    const runButtons = await screen.findAllByRole('button', { name: /Chạy Local CLI/i })
    fireEvent.click(runButtons[0])

    await waitFor(() => {
      expect(opsApi.triggerPipelineRun).toHaveBeenCalledWith({
        job_id: 'job_forensic_audit',
        execution_mode: 'LOCAL_CLI',
      })
    })

    await waitFor(() => {
      expect(screen.getByRole('dialog', { name: 'Nhật ký thực thi Pipeline' })).toBeInTheDocument()
      expect(screen.getByText(/ZERO LOOKAHEAD LEAKAGE DETECTED/i)).toBeInTheDocument()
    })
  })

  it('disables Local CLI mutation buttons and displays read-only badge when canOperate=false', async () => {
    const Wrapper = makeQueryWrapper()
    render(<ExecutionControlPanel canOperate={false} />, { wrapper: Wrapper })

    await waitFor(() => {
      expect(screen.getByText(/Chỉ xem \(Cần Admin \/ Data Engineer\)/i)).toBeInTheDocument()
    })

    const runButtons = await screen.findAllByRole('button', { name: /Chạy Local CLI/i })
    for (const btn of runButtons) {
      expect(btn).toBeDisabled()
    }
    expect(opsApi.triggerPipelineRun).not.toHaveBeenCalled()
  })
})
