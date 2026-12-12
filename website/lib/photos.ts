// Field photos behind the hero card and the phone. Free-to-use photos from Unsplash,
// loaded from Unsplash's image server. To swap one, change its id here.
const u = (id: string, w = 1200) => `https://images.unsplash.com/${id}?auto=format&fit=crop&w=${w}&q=70`

export const photos = {
  rooftopUnits: u('photo-1642749776312-aa42ce20c9f5'), // technicians at rooftop cooling units
  rooftopUnitsWide: u('photo-1642749776312-aa42ce20c9f5', 2000),
  toolBelt: u('photo-1625148230889-8195e85aae6b', 900), // tradesperson with a tool belt
  tabletOnSite: u('photo-1778074762022-c33cc42f79ae', 900), // two workers checking a tablet on site
  rooftopWalk: u('photo-1705579605238-24a90c8799c5'), // technician on a roof with cooling units
  ceilingInstall: u('photo-1785682118449-21da8825754d'), // worker on a lift installing ceiling components
}

// A photo over a fallback colour, with a light dark tint so it sits behind the cards.
export const photoPanel = (url: string): React.CSSProperties => ({
  backgroundImage: `linear-gradient(rgb(16 21 30 / 0.18), rgb(16 21 30 / 0.18)), url(${url})`,
  backgroundSize: 'cover',
  backgroundPosition: 'center',
})
