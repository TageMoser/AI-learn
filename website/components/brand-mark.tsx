// Verk AI logo, from the official logo files in public/brand: a serif "Verk" whose V
// ends in a spanner head, with a small "AI". Dark version on light backgrounds,
// off-white version on dark backgrounds.
export function BrandMark({ className, onDark = false }: { className?: string; onDark?: boolean }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={onDark ? '/brand/verk-logo-light.svg' : '/brand/verk-logo.svg'} alt="Verk AI" width={1889} height={870} className={className} />
}
