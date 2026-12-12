// Verk logo mark, matching the official logo files: a rounded square holding three
// lines of a work order, the last one in orange (#FF8A3D). The square is navy
// (#131A26) on light backgrounds and white on dark backgrounds.
export function BrandMark({ className, onDark = false }: { className?: string; onDark?: boolean }) {
  const square = onDark ? '#F3F5F7' : '#131A26'
  const line = onDark ? '#131A26' : '#F3F5F7'
  return (
    <svg viewBox="0 0 48 48" fill="none" aria-hidden="true" className={className}>
      <rect x="4" y="4" width="40" height="40" rx="10" fill={square} />
      <rect x="13" y="13.5" width="22" height="4" rx="2" fill={line} />
      <rect x="13" y="22" width="15" height="4" rx="2" fill={line} />
      <rect x="13" y="30.5" width="22" height="4" rx="2" fill="#FF8A3D" />
    </svg>
  )
}
