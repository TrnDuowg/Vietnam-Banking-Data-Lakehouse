import React, { useState } from 'react'
import { Landmark } from 'lucide-react'

interface NewsImageWithFallbackProps {
  src?: string | null
  alt: string
  symbol?: string
  className?: string
  aspectRatio?: '16/9' | '1/1' | '4/3' | 'auto'
  priority?: boolean
}

export const NewsImageWithFallback: React.FC<NewsImageWithFallbackProps> = ({
  src,
  alt,
  symbol = 'SECTOR',
  className = '',
  aspectRatio = '16/9',
  priority = false
}) => {
  const [hasError, setHasError] = useState(false)
  const [loaded, setLoaded] = useState(false)

  React.useEffect(() => {
    setHasError(false)
    setLoaded(false)
  }, [src])

  React.useEffect(() => {
    if (!src || loaded || hasError) return
    const timer = setTimeout(() => {
      setHasError(true)
    }, 5000)
    return () => clearTimeout(timer)
  }, [src, loaded, hasError])

  const cleanSym = (symbol || 'SECTOR').trim().toUpperCase()

  const aspectClass =
    aspectRatio === '16/9'
      ? 'aspect-video'
      : aspectRatio === '1/1'
      ? 'aspect-square'
      : aspectRatio === '4/3'
      ? 'aspect-[4/3]'
      : ''

  const hasCustomWidth = className.includes('w-')
  const widthClass = hasCustomWidth ? '' : 'w-full'

  if (!src || hasError) {
    return (
      <div
        className={`${widthClass} ${aspectClass} rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] flex flex-col items-center justify-center p-3 relative overflow-hidden select-none ${className}`}
      >
        <div className="absolute inset-0 opacity-10 bg-[radial-gradient(#ff8a3d_1px,transparent_1px)] [background-size:12px_12px]" />
        <div className="relative z-10 flex flex-col items-center space-y-1.5 text-center">
          <div className="w-9 h-9 rounded-[2px] bg-[var(--accent-tangerine-soft)] border border-[var(--accent-tangerine)]/35 flex items-center justify-center text-orange-800 dark:text-[var(--accent-tangerine)]">
            <Landmark className="w-5 h-5" />
          </div>
          <span className="font-mono font-bold text-xs tracking-wider text-slate-700 dark:text-[var(--text-primary)]">
            {cleanSym}
          </span>
          <span className="text-[10px] text-[var(--text-muted)] font-mono">
            BẢN TIN NGÂN HÀNG
          </span>
        </div>
      </div>
    )
  }

  return (
    <div
      className={`${widthClass} ${aspectClass} rounded-[2px] overflow-hidden bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] relative ${className}`}
    >
      {!loaded && (
        <div className="absolute inset-0 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] animate-pulse flex items-center justify-center">
          <span className="text-[10px] font-mono text-[var(--text-muted)]">Đang tải...</span>
        </div>
      )}
      <img
        src={src}
        alt={alt}
        referrerPolicy="no-referrer"
        loading="eager"
        fetchPriority={priority ? 'high' : 'auto'}
        decoding={priority ? 'sync' : 'async'}
        onLoad={() => setLoaded(true)}
        onError={() => setHasError(true)}
        className={`w-full h-full object-cover transition-opacity duration-300 ${
          loaded ? 'opacity-100' : 'opacity-0'
        }`}
      />
    </div>
  )
}

