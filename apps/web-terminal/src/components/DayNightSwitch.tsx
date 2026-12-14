/* Lucian UX/UI Prompt #021 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#021 */
import React from 'react'
import { useTheme } from '../context/ThemeContext'
import './DayNightSwitch.css'

interface DayNightSwitchProps {
  compact?: boolean
  showLabel?: boolean
  className?: string
}

export const DayNightSwitch: React.FC<DayNightSwitchProps> = ({
  compact = true,
  showLabel = false,
  className = '',
}) => {
  const { theme, toggleTheme } = useTheme()
  const isNight = theme === 'dark'

  const handleToggle = (e: React.MouseEvent<HTMLButtonElement>) => {
    const prefersReduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    const docWithTransition = document as Document & {
      startViewTransition?: (cb: () => void) => { ready: Promise<void> }
    }

    if (prefersReduced || typeof docWithTransition.startViewTransition !== 'function') {
      toggleTheme()
      return
    }

    const rect = e.currentTarget.getBoundingClientRect()
    const x = e.clientX || rect.left + rect.width / 2
    const y = e.clientY || rect.top + rect.height / 2
    const endRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y)
    )

    const transition = docWithTransition.startViewTransition(() => {
      toggleTheme()
    })

    if (transition && transition.ready && typeof document.documentElement.animate === 'function') {
      transition.ready
        .then(() => {
          document.documentElement.animate(
            {
              clipPath: [
                `circle(0px at ${x}px ${y}px)`,
                `circle(${endRadius}px at ${x}px ${y}px)`,
              ],
            },
            {
              duration: 450,
              easing: 'cubic-bezier(0.65, 0, 0.35, 1)',
              pseudoElement: '::view-transition-new(root)',
            }
          )
        })
        .catch(() => {
          // Bỏ qua nếu view transition bị hủy giữa chừng
        })
    }
  }

  return (
    <div className={`u021-wrapper ${compact ? 'is-compact' : ''} ${className}`}>
      <div className="u021-scale-container">
        <div className={`u021 ${isNight ? 'is-night' : ''} ${showLabel ? 'has-label' : ''}`}>
          <button
            className="u021-sw"
            type="button"
            role="switch"
            aria-checked={isNight}
            aria-label={isNight ? 'Chuyển sang giao diện Ban Ngày (Light mode)' : 'Chuyển sang giao diện Ban Đêm (Dark mode)'}
            onClick={handleToggle}
            title={isNight ? 'Chuyển sang Tone Sáng (Day)' : 'Chuyển sang Tone Tối (Night)'}
          >
            <span className="u021-halo" aria-hidden="true">
              <i></i>
              <i></i>
              <i></i>
            </span>
            <span className="u021-stars" aria-hidden="true">
              <i style={{ left: '30px', top: '20px' }}></i>
              <i style={{ left: '58px', top: '56px', animationDelay: '-0.6s', width: '3px', height: '3px' }}></i>
              <i style={{ left: '86px', top: '26px', animationDelay: '-1.2s' }}></i>
              <i style={{ left: '44px', top: '72px', animationDelay: '-1.8s', width: '3px', height: '3px' }}></i>
              <i style={{ left: '110px', top: '60px', animationDelay: '-0.9s', width: '2px', height: '2px' }}></i>
              <i style={{ left: '20px', top: '46px', animationDelay: '-1.5s', width: '2px', height: '2px' }}></i>
            </span>
            <span className="u021-clouds" aria-hidden="true">
              <i></i>
              <i></i>
            </span>
            <span className="u021-knob" aria-hidden="true">
              <span className="u021-moon">
                <i></i>
                <i></i>
                <i></i>
              </span>
            </span>
          </button>

          {showLabel && (
            <p className="u021-lab" aria-hidden="true">
              <span>
                Ban Ngày<small>Phiên sáng</small>
              </span>
              <span>
                Ban Đêm<small>Phiên tối</small>
              </span>
            </p>
          )}
        </div>
      </div>
    </div>
  )
}
