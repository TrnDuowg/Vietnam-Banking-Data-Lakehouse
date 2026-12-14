import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ChevronLeft,
  ChevronRight,
  Database,
  Download,
  Filter,
  Layers,
  RefreshCw,
  Search,
  Table,
} from 'lucide-react'
import { opsApi } from '../api/opsApi'

export const MdmPage: React.FC = () => {
  const [selectedTable, setSelectedTable] = useState<string>('banks')
  const [searchTerm, setSearchTerm] = useState('')
  const [exchangeFilter, setExchangeFilter] = useState<'ALL' | 'HOSE' | 'HNX' | 'UPCOM'>('ALL')
  const [page, setPage] = useState(0)
  const pageSize = 50

  // 1. Fetch 9 MDM Tables list
  const {
    data: tablesResp,
    isLoading: isLoadingTables,
    refetch: refetchTables,
  } = useQuery({
    queryKey: ['ops', 'mdm', 'tables'],
    queryFn: opsApi.getMdmTables,
  })

  // Set default selected table once list is loaded
  const tables = tablesResp?.tables || []
  const activeTableMeta = tables.find((t) => t.table_name === selectedTable) || tables[0]

  // 2. Fetch Active Table Data with server pagination & search
  const {
    data: tableData,
    isLoading: isLoadingData,
    isFetching: isFetchingData,
    refetch: refetchData,
  } = useQuery({
    queryKey: ['ops', 'mdm', 'data', selectedTable, page, searchTerm],
    queryFn: () =>
      opsApi.getMdmTableData(selectedTable, {
        limit: pageSize,
        offset: page * pageSize,
        search: searchTerm.trim() || undefined,
      }),
    enabled: Boolean(selectedTable),
  })

  // Filter rows locally if exchange filter is selected on banks table
  const rawRows = tableData?.rows || []
  const displayedRows =
    selectedTable === 'banks' && exchangeFilter !== 'ALL'
      ? rawRows.filter((r) => String(r.exchange || '').toUpperCase() === exchangeFilter)
      : rawRows

  const columns = tableData?.columns || []
  const totalRecords = tableData?.total || 0
  const totalPages = Math.ceil(totalRecords / pageSize) || 1

  // Switch Table Tab
  const handleSelectTable = (tblName: string) => {
    setSelectedTable(tblName)
    setPage(0)
    setSearchTerm('')
    setExchangeFilter('ALL')
  }

  // Export CSV with UTF-8 BOM (\uFEFF)
  const handleExportCsv = () => {
    if (!columns.length || !displayedRows.length) return

    const escapeCsvValue = (val: any) => {
      if (val === null || val === undefined) return '""'
      let raw = String(val)
      if (/^[=+\-@\t\r]/.test(raw)) {
        raw = `'${raw}`
      }
      const str = raw.replace(/"/g, '""')
      return `"${str}"`
    }

    const headerRow = columns.map(escapeCsvValue).join(',')
    const dataRows = displayedRows.map((row) =>
      columns.map((col) => escapeCsvValue(row[col])).join(',')
    )
    const csvContent = '\uFEFF' + [headerRow, ...dataRows].join('\r\n')

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', `MDM_${selectedTable}_${new Date().toISOString().slice(0, 10)}.csv`)
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-4">
      {/* SECTION HEADER */}
      <div className="ops-card flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4">
        <div>
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
              <Database className="w-4 h-4" />
            </div>
            <h2 className="text-base font-bold text-[var(--text-primary)] tracking-tight">
              MASTER DATA MANAGEMENT CONSOLE (MDM HUB)
            </h2>
            <span className="px-2 py-0.5 text-[10px] font-mono bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 rounded-md font-semibold">
              01_REFERENCE_MDM (9 BẢNG)
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Quản trị 9 bảng danh mục chuẩn hóa: Ngân hàng, lịch giao dịch HOSE/HNX, hệ thống tài khoản NHNN &amp; biến thể chỉ tiêu
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handleExportCsv}
            disabled={!displayedRows.length}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 text-xs font-medium text-emerald-400 rounded-lg transition-all disabled:opacity-40"
            title="Tải tệp CSV UTF-8 có BOM hiển thị chuẩn tiếng Việt trong Excel"
          >
            <Download className="w-3.5 h-3.5 text-emerald-400" />
            <span>XUẤT CSV (UTF-8-SIG)</span>
          </button>
          <button
            onClick={() => {
              refetchTables()
              refetchData()
            }}
            className="ops-btn p-1.5 bg-[var(--bg-elevated)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-[var(--text-secondary)] cursor-pointer"
            title="Làm mới dữ liệu"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isFetchingData ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* 2:1 ASYMMETRIC WORKSPACE (9 TABLES SIDEBAR + DATA GRID) */}
      <div className="grid grid-cols-12 gap-4 items-start">
        {/* LEFT COLUMN: 9 TABLES SIDEBAR (3/12 COLS) */}
        <div className="ops-card col-span-12 lg:col-span-3 p-3 space-y-2">
          <div className="text-[11px] font-semibold text-[var(--text-muted)] uppercase tracking-wider px-2 py-1 flex items-center justify-between">
            <span>DANH MỤC 9 BẢNG</span>
            <span className="font-mono text-[10px] text-[var(--text-muted)]">DUCKDB MDM</span>
          </div>

          <div className="space-y-1">
            {isLoadingTables ? (
              <div className="p-4 text-center text-xs text-[var(--text-muted)]">Đang nạp 9 bảng...</div>
            ) : (
              tables.map((t) => {
                const isSelected = selectedTable === t.table_name
                return (
                  <button
                    key={t.table_name}
                    onClick={() => handleSelectTable(t.table_name)}
                    className={`w-full flex items-center justify-between p-2.5 rounded-lg text-xs transition-all text-left ${
                      isSelected
                        ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-500/30 font-semibold shadow-xs'
                        : 'text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-surface-subtle)] border border-transparent'
                    }`}
                  >
                    <div className="flex items-center gap-2 truncate">
                      <Table className={`w-3.5 h-3.5 shrink-0 ${isSelected ? 'text-emerald-700 dark:text-emerald-400' : 'text-[var(--text-muted)]'}`} />
                      <span className="truncate">{t.table_name}</span>
                    </div>
                    <span className="text-[11px] font-mono tabular-nums px-1.5 py-0.5 rounded bg-[var(--bg-canvas)] border border-[var(--border-hairline)] text-[var(--text-secondary)] shrink-0">
                      {t.row_count.toLocaleString()}
                    </span>
                  </button>
                )
              })
            )}
          </div>
        </div>

        {/* RIGHT COLUMN: DATA GRID (9/12 COLS) */}
        <div className="col-span-12 lg:col-span-9 space-y-3">
          {/* ACTIVE TABLE INFO BAR */}
          {activeTableMeta && (
            <div className="ops-card px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs text-[var(--text-secondary)]">
              <div className="flex items-center gap-2.5">
                <span className="text-emerald-400 font-bold flex items-center gap-1.5 font-mono">
                  <Layers className="w-4 h-4" />
                  <span>mdm.{activeTableMeta.table_name}</span>
                </span>
                <span className="text-slate-700">|</span>
                <span className="text-[var(--text-muted)] text-[11px]">{activeTableMeta.description}</span>
              </div>

              <div className="flex items-center gap-4 text-xs font-mono">
                <span>
                  Tổng số dòng: <strong className="text-[var(--text-primary)] tabular-nums">{totalRecords.toLocaleString()}</strong>
                </span>
                <span className="text-slate-700">|</span>
                <span>
                  Số cột: <strong className="text-[var(--text-primary)] tabular-nums">{columns.length}</strong>
                </span>
              </div>
            </div>
          )}

          {/* FILTER & SEARCH TOOLBAR */}
          <div className="flex flex-col sm:flex-row items-center justify-between gap-3">
            <div className="flex items-center gap-2 w-full sm:w-auto">
              <div className="relative w-full sm:w-72">
                <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={searchTerm}
                  onChange={(e) => {
                    setSearchTerm(e.target.value)
                    setPage(0)
                  }}
                  placeholder={`Tìm trong ${selectedTable}...`}
                  className="w-full pl-9 pr-3 py-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] focus:border-[var(--border-focus)] rounded-lg text-xs text-[var(--text-primary)] outline-hidden transition-colors"
                />
              </div>

              {selectedTable === 'banks' && (
                <div className="flex items-center gap-1 bg-[var(--bg-surface)] border border-[var(--border-subtle)] p-1 rounded-lg text-xs">
                  <Filter className="w-3.5 h-3.5 text-[var(--text-muted)] ml-1.5" />
                  {(['ALL', 'HOSE', 'HNX', 'UPCOM'] as const).map((ex) => (
                    <button
                      key={ex}
                      onClick={() => setExchangeFilter(ex)}
                      className={`px-2.5 py-0.5 rounded-md transition-colors text-[11px] font-mono ${
                        exchangeFilter === ex
                          ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 font-semibold border border-emerald-500/25'
                          : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      {ex}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* PAGINATION CONTROLS */}
            <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
              <span>
                Trang <strong className="text-[var(--text-primary)] font-mono tabular-nums">{page + 1}</strong> / {totalPages}
              </span>
              <div className="flex items-center gap-1">
                <button
                  disabled={page <= 0 || isFetchingData}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  className="ops-btn p-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] hover:bg-[var(--bg-surface-subtle)] disabled:opacity-30 text-[var(--text-secondary)] cursor-pointer"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                </button>
                <button
                  disabled={page >= totalPages - 1 || isFetchingData}
                  onClick={() => setPage((p) => p + 1)}
                  className="ops-btn p-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] hover:bg-[var(--bg-surface-subtle)] disabled:opacity-30 text-[var(--text-secondary)] cursor-pointer"
                >
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>

          {/* DATA TABLE (3-ALIGNMENT LAW & STICKY HEADER) */}
          <div className="ops-card overflow-hidden">
            {isLoadingData ? (
              <div className="p-12 text-center text-xs text-[var(--text-muted)]">
                <div className="w-7 h-7 border-2 border-[var(--border-subtle)] border-t-emerald-500 rounded-full animate-spin mx-auto mb-2" />
                <span>Đang truy vấn Master Data từ DuckDB Lakehouse...</span>
              </div>
            ) : displayedRows.length === 0 ? (
              <div className="p-12 text-center text-xs text-[var(--text-muted)]">
                Không tìm thấy dữ liệu nào khớp với điều kiện tìm kiếm.
              </div>
            ) : (
              <div className="overflow-x-auto max-h-[560px] overflow-y-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="sticky top-0 bg-[var(--bg-surface-subtle)] z-10 border-b border-[var(--border-subtle)]">
                    <tr className="text-[var(--text-muted)] text-[11px]">
                      <th className="p-2.5 w-12 text-center text-[var(--text-muted)] font-mono">#</th>
                      {columns.map((col) => (
                        <th key={col} className="p-2.5 uppercase font-semibold whitespace-nowrap text-[var(--text-secondary)]">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-hairline)]">
                    {displayedRows.map((row, idx) => {
                      const rowNumber = page * pageSize + idx + 1
                      return (
                        <tr key={idx} className="ops-table-row">
                          <td className="p-2.5 text-center text-[var(--text-muted)] font-mono tabular-nums">
                            {rowNumber}
                          </td>
                          {columns.map((col) => {
                            const val = row[col]
                            const isNumeric = typeof val === 'number'
                            const isNull = val === null || val === undefined
                            const isCode = col.toLowerCase().includes('symbol') || col.toLowerCase().includes('code') || col.toLowerCase() === 'ticker'

                            return (
                              <td
                                key={col}
                                className={`p-2.5 whitespace-nowrap ${
                                  isNumeric
                                    ? 'text-right tabular-nums text-[var(--text-primary)] font-mono'
                                    : isCode
                                    ? 'font-bold text-emerald-700 dark:text-emerald-400 font-mono'
                                    : 'text-[var(--text-primary)]'
                                }`}
                              >
                                {isNull ? (
                                  <span className="text-[var(--text-muted)] italic">null</span>
                                ) : typeof val === 'boolean' ? (
                                  val ? (
                                    <span className="px-1.5 py-0.2 rounded text-[10px] bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-500/25 font-mono">TRUE</span>
                                  ) : (
                                    <span className="px-1.5 py-0.2 rounded text-[10px] bg-[var(--bg-elevated)] text-[var(--text-muted)] border border-[var(--border-hairline)] font-mono">FALSE</span>
                                  )
                                ) : isNumeric ? (
                                  val.toLocaleString()
                                ) : (
                                  String(val)
                                )}
                              </td>
                            )
                          })}
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
