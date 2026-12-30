import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'

interface Props {
  children: ReactNode
  widgetName?: string
  fallbackHeight?: string
  onReset?: () => void
}

interface State {
  hasError: boolean
  error: Error | null
}

export class CockpitErrorBoundary extends Component<Props, State> {
  public state: State = {
    hasError: false,
    error: null
  }

  public static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error }
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error(`[CockpitErrorBoundary - ${this.props.widgetName || 'Widget'}]`, error, errorInfo)
  }

  public handleRetry = () => {
    this.setState({ hasError: false, error: null })
    if (this.props.onReset) {
      this.props.onReset()
    }
  }

  public render() {
    if (this.state.hasError) {
      const widgetTitle = this.props.widgetName || 'Phân hệ dữ liệu'
      return (
        <div
          className={`w-full ${this.props.fallbackHeight || 'min-h-[220px]'} workstation-pane rounded-[8px] border border-rose-200 dark:border-rose-500/30 p-4 flex flex-col items-center justify-center text-center font-mono text-xs`}
        >
          <div className="w-9 h-9 rounded-[8px] bg-rose-50 dark:bg-rose-500/15 border border-rose-200 dark:border-rose-500/30 text-rose-700 dark:text-rose-400 flex items-center justify-center mb-2.5">
            <AlertTriangle className="w-5 h-5" />
          </div>
          <div className="font-bold text-slate-900 dark:text-slate-100 text-sm mb-1">{widgetTitle} tạm thời gián đoạn</div>
          <p className="text-[11px] text-[var(--text-muted)] max-w-md leading-relaxed mb-3">
            {this.state.error?.message || 'Không thể tải dữ liệu từ máy chủ.'}
          </p>
          <button
            onClick={this.handleRetry}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[8px] bg-rose-50 dark:bg-rose-500/15 hover:bg-rose-100 dark:hover:bg-rose-500/25 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-500/40 text-[11px] font-bold transition shadow-xs cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Thử lại kết nối</span>
          </button>
        </div>
      )
    }

    return this.props.children
  }
}
