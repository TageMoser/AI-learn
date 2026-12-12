// Field photos behind the hero card and the phone. Free-to-use photos from Unsplash,
// loaded from Unsplash's image server. To swap one, change its id here.
const u = (id: string, w = 1200) => `https://images.unsplash.com/${id}?auto=format&fit=crop&w=${w}&q=70`

export const photos = {
  rooftopUnits: u('photo-1642749776312-aa42ce20c9f5'), // technicians at rooftop cooling units
  rooftopUnitsWide: u('photo-1642749776312-aa42ce20c9f5', 2000),
  tabletOnSite: u('photo-1778074762022-c33cc42f79ae', 900), // two workers checking a tablet on site
  rooftopWalk: u('photo-1705579605238-24a90c8799c5'), // technician on a roof with cooling units
  ceilingInstall: u('photo-1785682118449-21da8825754d'), // worker on a lift installing ceiling components
}

// A photo over a fallback colour, with a very light dark tint.
export const photoPanel = (url: string): React.CSSProperties => ({
  backgroundImage: `linear-gradient(rgb(16 21 30 / 0.06), rgb(16 21 30 / 0.06)), url(${url})`,
  backgroundSize: 'cover',
  backgroundPosition: 'center',
})
