import { memo } from 'react'

export function Mark() {
  return (
    <svg width="35" height="35" viewBox="0 0 36 36" aria-hidden="true">
      <rect width="36" height="36" rx="9" fill="#394ede" />
      <path
        d="M7 25V16Q7 7 16 7V12Q12 12 12 16H16V25ZM20 25V16Q20 7 29 7V12Q25 12 25 16H29V25Z"
        fill="white"
      />
    </svg>
  )
}

// A decorative family of Bézier curves, independent of any research data.
export const Signal = memo(function Signal() {
  return (
    <svg aria-hidden="true" className="signal" viewBox="0 0 570 172" fill="none">
      <defs>
        <linearGradient id="wave">
          <stop stopColor="#4068ff" stopOpacity="0" />
          <stop offset=".25" stopColor="#536cff" />
          <stop offset=".52" stopColor="#293fec" />
          <stop offset=".78" stopColor="#149eae" />
          <stop offset="1" stopColor="#15b8a7" stopOpacity="0" />
        </linearGradient>
        <pattern id="grid" width="14" height="14" patternUnits="userSpaceOnUse">
          <circle cx="7" cy="7" r=".75" fill="#687695" opacity=".27" />
        </pattern>
      </defs>
      <rect x="76" y="23" width="448" height="126" fill="url(#grid)" />
      {Array.from({ length: 52 }, (_, i) => {
        const t = i / 51
        return (
          <path
            key={i}
            stroke="url(#wave)"
            strokeWidth={i % 6 ? 0.76 : 1.15}
            opacity={0.38 + 0.42 * t}
            strokeDasharray={i % 4 === 0 ? '1 3' : undefined}
            d={`M0 ${84 + t * 50} C120 ${169 - 168 * t} 158 ${-119 + 346 * t} 277 ${78 + 25 * t} S385 ${-115 + 352 * t} 570 ${103 - 78 * t}`}
          />
        )
      })}
      {[
        [119, 105],
        [208, 38],
        [277, 90],
        [342, 126],
        [441, 49],
      ].map(([x, y], i) => (
        <g key={x} transform={`translate(${x} ${y})`} fill={i > 2 ? '#078e96' : '#354cde'}>
          <circle r="9" opacity=".1" />
          <circle r="4.3" stroke="white" strokeWidth="1.5" />
        </g>
      ))}
    </svg>
  )
})
