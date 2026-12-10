import { plural } from '@/lib/format'

// Words for putting a group of students taken off a route back on one
// (Modules 4 and 5, Part 3). Kept out of the component so they can be
// tested. An option is the contract's GroupOption: a route, never a bus or
// a stop; the Schedule decides the bus and each child's pins their stops.

const km = (value) => `${value.toFixed(1)} km`
const distance = (metres) =>
  metres >= 1000 ? km(metres / 1000) : `${metres} m`

const PROBLEM_WORDS = {
  NO_BUS: 'no bus',
  BUS_FULL: 'not enough seats',
  NO_TRIP: 'no trip time',
}

// "Lavington route · shares their stops", "Kilimani route · 3 new stops ·
// not enough seats", for the menu.
export function optionLabel(option) {
  return [
    option.route.name,
    option.newStops === 0
      ? 'shares their stops'
      : plural(option.newStops, 'new stop'),
    ...(option.fits ? [] : [PROBLEM_WORDS[option.problem]]),
  ].join(' · ')
}

// Under the menu: how close the route passes.
export function optionDetail(option) {
  return `Passes within ${distance(option.metres)} of the farthest home.`
}

// One line per trip time and stretch the group rides:
// "Junior pickup, 06:00 · Bus 01 · 8 free, 2 joining".
export function seatLines(option) {
  return option.seats.map((entry) => {
    const trip =
      entry.stretch > 1
        ? `${entry.trip.name}, ${entry.trip.time}, stretch ${entry.stretch}`
        : `${entry.trip.name}, ${entry.trip.time}`
    const bus = entry.bus
      ? `${entry.bus.number} · ${entry.free} free, ${entry.needs} joining`
      : `no bus in the Schedule · ${entry.needs} joining`
    return `${trip} · ${bus}`
  })
}

// Warnings for the chosen option: a far home, and a bus left nearly full.
export function optionNotes(option) {
  const notes = option.warning ? [option.warning] : []
  for (const entry of option.seats) {
    if (!entry.bus || entry.free < entry.needs) continue
    const after = entry.bus.seats - entry.free + entry.needs
    if (after >= entry.bus.seats * 0.9) {
      const trip = entry.trip.name[0].toLowerCase() + entry.trip.name.slice(1)
      notes.push(
        `${entry.bus.number} will be at ${after} of ${entry.bus.seats} seats on the ${trip} after this.`,
      )
    }
  }
  return notes
}

// The line under the group's name.
export function groupSummary(group) {
  const spread =
    group.students.length === 1
      ? 'One home'
      : `Homes within ${km(group.spreadKm)} of each other`
  const size = group.canFillBus
    ? 'enough to fill a bus of their own'
    : 'too few to fill a bus of their own'
  return `${spread} · ${size}`
}
