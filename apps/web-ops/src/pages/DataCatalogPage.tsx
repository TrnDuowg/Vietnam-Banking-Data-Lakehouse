import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Database,
  ExternalLink,
  GitBranch,
  Info,
  Layers,
  RefreshCw,
  Search,
  Sigma,
  Table,
  XCircle,
} from 'lucide-react'
import { opsApi } from '../api/opsApi'
import { DataCatalogLineageDAG } from '../components/DataCatalogLineageDAG'
import type { CatalogTableItem, CatalogDictionaryColumn } from '../api/types'

export const DataCatalogPage: React.FC = () => {
  const [activeView, setActiveView] = useState<'catalog' | 'lineage'>('catalog')
  const [selectedSchema, setSelectedSchema] = useState<string>('ALL')
  const [searchTerm, setSearchTerm] = useState('')
  const [selectedTable, setSelectedTable] = useState<CatalogTableItem | null>(null)

  // 1. Fetch Catalog Overview (5 Schemas) - StaleTime 5m prevents DuckDB connection spikes
  const {
    data: overview,
    isLoading: isLoadingOverview,
    refetch: refetchOverview,
  } = useQuery({
    queryKey: ['ops', 'catalog', 'overview'],
    queryFn: opsApi.getCatalogOverview,
    staleTime: 5 * 60 * 1000,
    gcTime: 10 * 60 * 1000,
  })

  // 2. Fetch Table Dictionary Details - StaleTime 5m prevents DuckDB connection spikes
  const { data: dictionary, isLoading: isLoadingDictionary } = useQuery({
    queryKey: ['ops', 'catalog', 'dictionary', selectedTable?.table_name],
    queryFn: () => opsApi.getCatalogDictionary(selectedTable!.table_name),
    enabled: Boolean(selectedTable),
    staleTime: 5 * 60 * 1000,
    gcTime: 10 * 60 * 1000,
  })

  const schemas = overview?.schemas || []

  // Flatten all tables with schema reference
  const allTables: CatalogTableItem[] = schemas.flatMap((s) => s.tables)

  // Filter tables by schema and search
  const filteredTables = allTables.filter((tbl) => {
    const matchesSchema = selectedSchema === 'ALL' || tbl.schema_name === selectedSchema
    const term = searchTerm.toLowerCase().trim()
    const matchesSearch =
      !term ||
      tbl.table_name.toLowerCase().includes(term) ||
      (tbl.description && tbl.description.toLowerCase().includes(term))
    return matchesSchema && matchesSearch
  })

  const getSchemaBadgeColor = (schema: string) => {
    switch (schema.toLowerCase()) {
      case 'mdm':
        return 'bg-sky-500/10 text-sky-400 border-sky-500/20'
      case 'bronze':
        return 'bg-amber-500/10 text-amber-400 border-amber-500/20'
      case 'silver':
        return 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
      case 'quarantine':
        return 'bg-rose-500/10 text-rose-400 border-rose-500/20'
      case 'gold':
        return 'bg-indigo-500/10 text-indigo-400 border-indigo-500/20'
      default:
        return 'bg-[var(--bg-elevated)] text-[var(--text-secondary)] border-[var(--border-subtle)]'
    }
  }

  return (
    <div className="space-y-4 font-sans">
      {/* SECTION HEADER */}
      <div className="ops-card flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4">
        <div>
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-[var(--accent-emerald)]">
              <BookOpen className="w-4 h-4" />
            </div>
            <h2 className="text-base font-bold text-[var(--text-primary)] tracking-tight">
              LIVING DATA CATALOG &amp; INTERACTIVE LINEAGE
            </h2>
            <span className="px-2 py-0.5 text-[10px] font-mono bg-indigo-500/12 text-indigo-700 dark:text-indigo-300 border border-indigo-500/25 rounded-md font-semibold tabular-nums">
              {overview?.total_tables ?? '—'} BẢNG / {overview?.total_schemas ?? 5} SCHEMAS
            </span>
          </div>
          <p className="text-xs text-[var(--text-muted)] mt-1">
            Từ điển dữ liệu sống và sơ đồ phả hệ truy vết nguồn gốc 100% từ Broker API qua Bronze ➔ Silver ➔ Gold ➔ DuckDB Serving
          </p>
        </div>

        {/* VIEW SELECTOR SWITCH */}
        <div className="flex items-center gap-2">
          <div className="flex items-center bg-[var(--bg-elevated)] border border-[var(--border-hairline)] p-1 rounded-lg">
            <button
              onClick={() => setActiveView('catalog')}
              className={`ops-btn px-3 py-1.5 text-xs font-medium cursor-pointer ${
                activeView === 'catalog'
                  ? 'bg-[var(--bg-surface)] text-[var(--accent-emerald)] font-semibold border border-[var(--border-subtle)] shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              TỪ ĐIỂN {overview?.total_tables ?? '—'} BẢNG
            </button>
            <button
              onClick={() => setActiveView('lineage')}
              className={`ops-btn px-3 py-1.5 text-xs font-medium cursor-pointer ${
                activeView === 'lineage'
                  ? 'bg-[var(--bg-surface)] text-[var(--accent-emerald)] font-semibold border border-[var(--border-subtle)] shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              SƠ ĐỒ PHẢ HỆ (LINEAGE DAG)
            </button>
          </div>

          <button
            onClick={() => {
              refetchOverview()
            }}
            className="ops-btn p-1.5 bg-[var(--bg-elevated)] hover:bg-[var(--bg-subtle)] border border-[var(--border-subtle)] text-[var(--text-secondary)] cursor-pointer"
            title="Làm mới Catalog"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {activeView === 'catalog' ? (
        <>
          {/* SCHEMA FILTER PILLS */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <button
                onClick={() => setSelectedSchema('ALL')}
                className={`ops-btn px-3 py-1.5 border font-medium cursor-pointer ${
                  selectedSchema === 'ALL'
                    ? 'bg-emerald-500/12 text-[var(--accent-emerald)] border-emerald-500/35 font-semibold shadow-xs'
                    : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-subtle)] hover:text-[var(--text-primary)]'
                }`}
              >
                TẤT CẢ SCHEMAS ({overview?.total_tables ?? '—'})
              </button>
              {schemas.map((s) => (
                <button
                  key={s.schema_name}
                  onClick={() => setSelectedSchema(s.schema_name)}
                  className={`ops-btn px-3 py-1.5 border flex items-center gap-1.5 font-medium cursor-pointer ${
                    selectedSchema === s.schema_name
                      ? 'bg-emerald-500/12 text-[var(--accent-emerald)] border-emerald-500/35 font-semibold shadow-xs'
                      : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-subtle)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  <span>{s.schema_name}</span>
                  <span className="text-[10px] px-1.5 py-0.2 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] text-[var(--text-secondary)] rounded font-mono tabular-nums">
                    {s.table_count}
                  </span>
                </button>
              ))}
            </div>

            <div className="relative w-full sm:w-72">
              <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-2.5" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Tìm bảng theo tên hoặc mô tả..."
                className="w-full pl-9 pr-3 py-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] focus:border-emerald-500 rounded-lg text-xs text-[var(--text-primary)] outline-hidden"
              />
            </div>
          </div>

          {/* TABLE GRID */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {isLoadingOverview ? (
              <div className="col-span-full p-12 text-center text-xs text-[var(--text-muted)]">
                <div className="w-7 h-7 border-2 border-[var(--border-subtle)] border-t-emerald-500 rounded-full animate-spin mx-auto mb-2" />
                <span>Đang tải metadata từ điển bảng Lakehouse...</span>
              </div>
            ) : filteredTables.length === 0 ? (
              <div className="col-span-full p-12 text-center text-xs text-[var(--text-muted)]">
                Không tìm thấy bảng nào khớp với từ khóa tìm kiếm.
              </div>
            ) : (
              filteredTables.map((tbl) => (
                <div
                  key={`${tbl.schema_name}_${tbl.table_name}`}
                  onClick={() => setSelectedTable(tbl)}
                  className="ops-card hover:border-emerald-500/40 p-4 cursor-pointer flex flex-col justify-between group"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2 mb-2.5">
                      <span
                        className={`text-[10px] font-mono px-2 py-0.5 rounded-md border font-semibold ${getSchemaBadgeColor(
                          tbl.schema_name
                        )}`}
                      >
                        {tbl.schema_name}
                      </span>
                      <span className="text-[10px] font-mono text-[var(--text-muted)] px-1.5 py-0.2 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded">
                        {tbl.table_type}
                      </span>
                    </div>

                    <h3 className="text-xs font-bold font-mono text-[var(--text-primary)] group-hover:text-[var(--accent-emerald)] break-all">
                      {tbl.table_name}
                    </h3>
                    <p className="text-[11px] text-[var(--text-muted)] mt-2 line-clamp-2 leading-relaxed">
                      {tbl.description || 'Bảng dữ liệu vật chất hóa trên DuckDB Lakehouse.'}
                    </p>
                  </div>

                  <div className="mt-4 pt-3 border-t border-[var(--border-hairline)] flex items-center justify-between text-[11px]">
                    <span className="text-[var(--text-muted)] font-medium">Số bản ghi:</span>
                    <strong className="text-[var(--text-primary)] font-mono tabular-nums">
                      {tbl.row_count.toLocaleString()}
                    </strong>
                  </div>
                </div>
              ))
            )}
          </div>
        </>
      ) : (
        /* INTERACTIVE LINEAGE DAG GRAPH */
        <DataCatalogLineageDAG
          onInspectTable={(tableName) => {
            const cleanName = tableName.includes('.') ? tableName.split('.')[1] : tableName
            const found = allTables.find(
              (t) => t.table_name === cleanName || t.table_name === tableName
            )
            if (found) {
              setSelectedTable(found)
            } else {
              const schema = tableName.includes('.') ? tableName.split('.')[0] : 'lakehouse'
              setSelectedTable({
                schema_name: schema,
                table_name: cleanName,
                table_type: 'BASE TABLE',
                row_count: 0,
                description: `Bảng thực thể ${tableName} trong đồ thị phả hệ Lakehouse`,
              })
            }
          }}
        />
      )}

      {/* DATA DICTIONARY DRAWER / MODAL */}
      {selectedTable && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs">
          <div className="ops-card rounded-2xl w-full max-w-4xl max-h-[85vh] overflow-hidden flex flex-col shadow-2xl">
            {/* MODAL HEADER */}
            <div className="p-5 border-b border-[var(--border-hairline)] flex items-center justify-between bg-[var(--bg-elevated)]">
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-[var(--accent-emerald)]">
                  <Database className="w-4 h-4" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`text-[10px] font-mono px-2 py-0.5 rounded-md border ${getSchemaBadgeColor(
                        selectedTable.schema_name
                      )}`}
                    >
                      {selectedTable.schema_name}
                    </span>
                    <h3 className="text-base font-bold font-mono text-[var(--text-primary)]">
                      {selectedTable.table_name}
                    </h3>
                  </div>
                  <p className="text-xs text-[var(--text-muted)] mt-1">
                    {selectedTable.description || 'Từ điển dữ liệu chi tiết cột, kiểu và ràng buộc'}
                  </p>
                </div>
              </div>

              <button
                onClick={() => setSelectedTable(null)}
                className="p-1.5 rounded-lg hover:bg-[var(--bg-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <XCircle className="w-5 h-5" />
              </button>
            </div>

            {/* MODAL BODY */}
            <div className="p-5 overflow-y-auto space-y-4">
              <div className="grid grid-cols-3 gap-3 text-xs">
                <div className="p-3 bg-[var(--bg-canvas)] border border-[var(--border-hairline)] rounded-lg">
                  <span className="text-[var(--text-muted)] text-[11px]">Tổng bản ghi:</span>
                  <div className="text-lg font-bold font-mono text-[var(--text-primary)] tabular-nums mt-1">
                    {selectedTable.row_count.toLocaleString()}
                  </div>
                </div>
                <div className="p-3 bg-[var(--bg-canvas)] border border-[var(--border-hairline)] rounded-lg">
                  <span className="text-[var(--text-muted)] text-[11px]">Số lượng cột:</span>
                  <div className="text-lg font-bold font-mono text-[var(--accent-emerald)] tabular-nums mt-1">
                    {dictionary?.columns.length || 0}
                  </div>
                </div>
                <div className="p-3 bg-[var(--bg-canvas)] border border-[var(--border-hairline)] rounded-lg">
                  <span className="text-[var(--text-muted)] text-[11px]">Định dạng lưu trữ:</span>
                  <div className="text-lg font-bold font-mono text-[var(--accent-cyan)] mt-1">
                    DUCKDB ZSTD
                  </div>
                </div>
              </div>

              {/* COLUMNS TABLE */}
              <div className="border border-[var(--border-subtle)] rounded-xl overflow-hidden">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-[var(--bg-elevated)] text-[var(--text-muted)] border-b border-[var(--border-hairline)] text-[11px]">
                    <tr>
                      <th className="p-2.5 w-12 font-mono">#</th>
                      <th className="p-2.5">TÊN CỘT</th>
                      <th className="p-2.5">KIỂU DỮ LIỆU</th>
                      <th className="p-2.5">RÀNG BUỘC NULL</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-hairline)]">
                    {isLoadingDictionary ? (
                      <tr>
                        <td colSpan={4} className="p-6 text-center text-[var(--text-muted)]">
                          Đang tải danh sách cột từ DuckDB...
                        </td>
                      </tr>
                    ) : (
                      dictionary?.columns.map((col: CatalogDictionaryColumn, idx: number) => (
                        <tr key={col.column_name} className="ops-table-row">
                          <td className="p-2.5 text-[var(--text-muted)] font-mono">{idx + 1}</td>
                          <td className="p-2.5 font-mono font-semibold text-[var(--text-primary)]">
                            {col.column_name}
                          </td>
                          <td className="p-2.5 text-[var(--accent-cyan)] font-mono text-[11px]">
                            {col.data_type}
                          </td>
                          <td className="p-2.5">
                            {col.is_nullable ? (
                              <span className="text-[var(--accent-amber)] text-[11px] font-mono">NULLABLE</span>
                            ) : (
                              <span className="text-[var(--accent-emerald)] text-[11px] font-mono font-semibold">NOT NULL</span>
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
