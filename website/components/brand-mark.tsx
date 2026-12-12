// Sagt logo mark, matching the official logo files: a speech bubble with a
// voice waveform in orange (#FF8A3D). The bubble is navy (#131A26) on light
// backgrounds and white on dark backgrounds.
export function BrandMark({ className, onDark = false }: { className?: string; onDark?: boolean }) {
  return (
    <svg viewBox="0 0 48 48" fill="none" aria-hidden="true" className={className}>
      <path fill={onDark ? '#FFFFFF' : '#131A26'} d="M14 4h20a10 10 0 0 1 10 10v14a10 10 0 0 1-10 10H21l-9.5 7.5V37.7A10 10 0 0 1 4 28V14A10 10 0 0 1 14 4z" />
      <g fill="#FF8A3D">
        <rect x="12.5" y="17" width="3.6" height="8" rx="1.8" />
        <rect x="19" y="12" width="3.6" height="18" rx="1.8" />
        <rect x="25.5" y="15" width="3.6" height="12" rx="1.8" />
        <rect x="32" y="18" width="3.6" height="6" rx="1.8" />
      </g>
    </svg>
  )
}
