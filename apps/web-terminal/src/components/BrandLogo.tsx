import React from 'react'

interface BrandLogoProps {
  className?: string
}

/** Ocean-blue 3-tier Medallion Lakehouse emblem for VN Bank Lakehouse. */
export const BrandLogo: React.FC<BrandLogoProps> = ({ className = 'w-5 h-5' }) => (
  <svg
    viewBox="0 0 64 64"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
    aria-hidden="true"
  >
    <path
      d="M32 11L53 22.5L32 34L11 22.5L32 11Z"
      stroke="#38bdf8"
      strokeWidth="5.5"
      strokeLinejoin="round"
    />
    <path
      d="M11 33L32 44.5L53 33"
      stroke="#0284c7"
      strokeWidth="5.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
    <path
      d="M11 43.5L32 55L53 43.5"
      stroke="currentColor"
      strokeWidth="5.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
)
