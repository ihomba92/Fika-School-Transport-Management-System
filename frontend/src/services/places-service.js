import { api } from '@/lib/api-client'

// Street names for map pins (api/openapi.yaml, Places).

// "Ngong Road, Adams Arcade" for a pin, or null when nothing is known there.
export async function getAddressAt([lat, lng]) {
  const found = await api.get('/places/address', {
    lat: lat.toFixed(6),
    lng: lng.toFixed(6),
  })
  return found?.address ?? null
}
