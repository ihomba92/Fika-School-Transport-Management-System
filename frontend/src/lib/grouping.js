// FR-3.3 to FR-3.6: students taken off a route are grouped by how close
// their homes are, so the office can put a whole group on one route. Which
// stop each child gets is decided when placing (within 100 m, or a new one
// at their pin): see mocks/placement.js and app/students/groups.py.

// Homes within this distance of another home in the group join the group.
export const GROUP_KM = 1.5

// A group this big could fill a bus of its own (FR-3.3); smaller groups
// join the nearest bus that has free seats (FR-3.4).
export const OWN_BUS_SIZE = 15

const EARTH_KM = 6371

// The distance in kilometres between two [latitude, longitude] points, over
// the earth's surface (the haversine formula). Roads are longer; this is
// good enough to compare which stop is nearest.
export function distanceKm([lat1, lng1], [lat2, lng2]) {
  const rad = (degrees) => (degrees * Math.PI) / 180
  const dLat = rad(lat2 - lat1)
  const dLng = rad(lng2 - lng1)
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dLng / 2) ** 2
  return 2 * EARTH_KM * Math.asin(Math.sqrt(a))
}

// Groups students whose homes are near each other: a student joins a group
// if they are within `maxKm` of anyone already in it, and groups that a
// student links are merged. Each group gets its centre and its spread (the
// largest distance between two of its homes).
//   students  [{ id, pickup: { position } }]
export function groupByArea(students, maxKm = GROUP_KM) {
  const groups = []
  for (const student of students) {
    const near = groups.filter((group) =>
      group.some(
        (other) =>
          distanceKm(other.pickup.position, student.pickup.position) <= maxKm,
      ),
    )
    const merged = [...near.flat(), student]
    for (const group of near) groups.splice(groups.indexOf(group), 1)
    groups.push(merged)
  }
  return groups.map((members) => {
    const positions = members.map((s) => s.pickup.position)
    const centre = [
      average(positions.map((p) => p[0])),
      average(positions.map((p) => p[1])),
    ]
    const spreadKm = Math.max(
      0,
      ...positions.flatMap((a) => positions.map((b) => distanceKm(a, b))),
    )
    return { students: members, centre, spreadKm }
  })
}

function average(numbers) {
  return numbers.reduce((total, n) => total + n, 0) / numbers.length
}
