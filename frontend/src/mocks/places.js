import { distanceKm } from '@/lib/grouping'
import { store } from './admin-store'

// GET /places/address. The real server asks OpenStreetMap; the mock names
// the nearest sample stop's street when the pin is within 1.5 km of one,
// so the form can be tried without a network. Further away: nothing (204),
// and the parent types it.
const NEAR_KM = 1.5

export function addressAt(query) {
  const position = [Number(query.lat), Number(query.lng)]
  if (!position.every(Number.isFinite)) {
    const error = new Error('Place the pin on the map')
    error.status = 422
    error.code = 'VALIDATION'
    throw error
  }
  let nearest = null
  for (const route of store.routes) {
    for (const stop of route.stops) {
      if (!stop.position) continue
      const km = distanceKm(position, stop.position)
      if (km <= NEAR_KM && (!nearest || km < nearest.km)) nearest = { km, stop }
    }
  }
  if (!nearest) return null
  return { address: nearest.stop.name.split(' · ').at(-1) }
}
