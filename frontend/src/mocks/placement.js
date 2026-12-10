import { PLANS } from '@/config/plans'
import { sampleNow } from '@/data/sample-clock'
import { addDays, toDateKey } from '@/lib/dates'
import { distanceKm } from '@/lib/grouping'
import { busStudents } from '@/lib/shifts'
import { toClock, toMinutes } from '@/lib/trip-times'
import {
  AdminServiceError,
  currentTerm,
  findBus,
  findRoute,
  findStudent,
  store,
  studentTrips,
  withDetails,
} from './admin-store'

// Stand-in for putting a child on a route (Module 2, Part 4, decided 6 and
// 7 Dec 2026): GET /admin/students/{id}/placement and PUT …/assignment.
// The same rules as app/students/placement.py: share a stop within 100 m,
// otherwise a new stop where it adds the least distance, the stops before
// it starting earlier; nearest routes first; a warning past 1.5 km; the
// bus comes from the Schedule, and a full one refuses.

const SHARE_METRES = 100
const FAR_METRES = 1500
const ROAD_FACTOR = 1.4
const METRES_PER_MINUTE = (20 * 1000) / 60
const RUN_WORDS = { morning: 'pickup', evening: 'drop-off' }

const metres = (a, b) => Math.round(distanceKm(a, b) * 1000)
const roadMinutes = (m) => (m * ROAD_FACTOR) / METRES_PER_MINUTE
const homes = (route) => route.stops.filter((s) => s.id !== 'school')

// A mock child has one place; the drop-off is the pickup unless set.
function placeOf(student, run) {
  return run === 'evening'
    ? (student.dropoff ?? student.pickup)
    : student.pickup
}

function sharedStop(route, pin) {
  let best = null
  for (const stop of homes(route)) {
    const distance = metres(stop.position, pin)
    if (distance <= SHARE_METRES && (!best || distance < best.distance)) {
      best = { stop, distance }
    }
  }
  return best
}

function cheapestInsertion(route, pin) {
  let best = null
  route.stops.forEach((after, index) => {
    const added =
      index === 0
        ? metres(pin, after.position)
        : metres(route.stops[index - 1].position, pin) +
          metres(pin, after.position) -
          metres(route.stops[index - 1].position, after.position)
    if (!best || added < best.added) best = { index, added }
  })
  return best
}

function stretchAt(route, index) {
  const after = route.stops[index]
  if (after.id !== 'school') return after.stretch ?? 1
  return index > 0 ? (route.stops[index - 1].stretch ?? 1) : 1
}

function nearestMetres(route, pin) {
  const stops = homes(route).length ? homes(route) : route.stops
  return Math.min(...stops.map((s) => metres(s.position, pin)))
}

// The bus the Schedule has on a route's stretch for a trip time, today or
// on the latest day before it.
function routeBus(routeId, stretch, tripId) {
  const today = toDateKey(sampleNow())
  const row = store.shifts
    .filter(
      (r) =>
        r.routeId === routeId &&
        r.tripId === tripId &&
        (r.stretch ?? 1) === stretch &&
        r.date <= today,
    )
    .sort((a, b) => b.date.localeCompare(a.date))[0]
  return row ? findBus(row.busId) : null
}

function streetName(address) {
  const street = (address ?? '').split(',')[0].trim().slice(0, 60).trim()
  return street.length >= 2 ? street : 'New stop'
}

function where(route, place) {
  const pin = place.position
  const shared = sharedStop(route, pin)
  if (shared) {
    const { stop, distance } = shared
    return {
      stop: {
        shared: true,
        id: stop.id,
        name: stop.name,
        metres: distance,
        time: stop.time,
      },
      stretch: stop.stretch ?? 1,
    }
  }
  // Times run forward from the start (decided 9 Dec 2026): the new stop is
  // the one before it plus a minute and the drive; a new first stop is the
  // start.
  const { index } = cheapestInsertion(route, pin)
  const time =
    index === 0
      ? route.stops[0].time
      : toClock(
          toMinutes(route.stops[index - 1].time) +
            Math.ceil(
              roadMinutes(metres(route.stops[index - 1].position, pin)) + 1,
            ),
        )
  return {
    stop: {
      shared: false,
      name: streetName(place.address),
      metres: nearestMetres(route, pin),
      time,
    },
    stretch: stretchAt(route, index),
    index,
  }
}

function seatProblem(route, bus, riders, trip) {
  const words = trip.name[0].toLowerCase() + trip.name.slice(1)
  if (!bus) {
    return {
      code: 'NO_BUS',
      message: `${route.name} has no bus on the ${words}. Give it one in the Schedule first.`,
    }
  }
  if (riders >= bus.seats) {
    return {
      code: 'BUS_FULL',
      message: `${bus.number} on ${route.name} has no free seat on the ${words}.`,
    }
  }
  return null
}

function ridersOn(bus, trip, student) {
  return busStudents(store.students, bus.id, trip).filter(
    (s) => s.id !== student.id,
  ).length
}

function option(student, run, trip, route) {
  const place = placeOf(student, run)
  const { stop, stretch } = where(route, place)
  const distance = nearestMetres(route, place.position)
  const bus = trip ? routeBus(route.id, stretch, trip.id) : null
  const riders = bus ? ridersOn(bus, trip, student) : 0
  const problem = trip ? seatProblem(route, bus, riders, trip) : null
  const point = run === 'morning' ? 'pickup point' : 'drop-off point'
  const km =
    distance >= 1000 ? `${(distance / 1000).toFixed(1)} km` : `${distance} m`
  return {
    route: { id: route.id, name: route.name },
    stop: stop.shared ? stop : { ...stop, metres: distance },
    stretch,
    bus: bus ? { ...bus, riders } : null,
    busFull: Boolean(problem),
    problem,
    warning:
      distance > FAR_METRES
        ? `${route.name} is ${km} from ${student.name.split(' ')[0]}'s ${point}.`
        : null,
    isCurrent: student[`${run}RouteId`] === route.id,
  }
}

function accepted(studentId) {
  const student = findStudent(studentId)
  if (student.stage !== 'needs-route' && student.stage !== 'on-route') {
    throw new AdminServiceError('Accept the application first.')
  }
  return student
}

export function getPlacement(studentId) {
  const student = accepted(studentId)
  const trips = studentTrips(student)
  const runs = {}
  for (const run of ['morning', 'evening']) {
    const trip = trips[run]
    const plan = PLANS[student.plan]
    const inPlan = run === 'morning' ? plan.hasMorning : plan.hasEvening
    runs[run] = inPlan
      ? {
          trip: trip && { id: trip.id, name: trip.name, time: trip.time },
          place: placeOf(student, run),
          options: store.routes
            .map((route) => option(student, run, trip, route))
            .sort(
              (a, b) =>
                a.stop.metres - b.stop.metres ||
                a.route.name.localeCompare(b.route.name),
            ),
        }
      : null
  }
  return { runs }
}

function placeRun(student, run, route) {
  const place = placeOf(student, run)
  const found = where(route, place)
  let stopId = found.stop.id
  if (!found.stop.shared) {
    // A new stop where it adds least; the stops after it, and the school,
    // come later by the detour (decided 9 Dec 2026).
    const { added } = cheapestInsertion(route, place.position)
    const later =
      found.index > 0
        ? Math.ceil(roadMinutes(added) + 1)
        : Math.ceil(
            roadMinutes(metres(place.position, route.stops[0].position)) + 1,
          )
    stopId = `${route.id}-${Math.random().toString(16).slice(2, 10)}`
    route.stops.forEach((stop, i) => {
      if (i >= found.index) stop.time = toClock(toMinutes(stop.time) + later)
    })
    route.stops.splice(found.index, 0, {
      id: stopId,
      name: found.stop.name,
      landmark: place.landmark || undefined,
      position: place.position,
      time: found.stop.time,
      stretch: found.stretch,
    })
  }
  place.stopId = stopId
  student[`${run}RouteId`] = route.id
  return found.stretch
}

// choice: { morning: { routeId } | null, evening: { routeId } | null }
export function assignRoutes(studentId, choice) {
  const student = accepted(studentId)
  const plan = PLANS[student.plan]
  const trips = studentTrips(student)
  const runs = ['morning', 'evening'].filter((run) =>
    run === 'morning' ? plan.hasMorning : plan.hasEvening,
  )
  const routes = {}
  for (const run of runs) {
    const routeId = choice?.[run]?.routeId
    if (!routeId) {
      throw new AdminServiceError(`Choose a route for the ${RUN_WORDS[run]}.`)
    }
    const route = findRoute(routeId)
    if (!route) throw new AdminServiceError('We could not find that route.')
    const trip = trips[run]
    if (!trip) {
      throw new AdminServiceError(
        `No trip time covers ${student.grade} on the ${RUN_WORDS[run]} yet. Add one in Fleet first.`,
      )
    }
    const staying = student[`${run}RouteId`] === route.id
    if (!staying) {
      const pick = option(student, run, trip, route)
      if (pick.problem) throw new AdminServiceError(pick.problem.message)
    }
    routes[run] = route
  }
  for (const run of ['morning', 'evening']) {
    if (!routes[run]) {
      student[`${run}RouteId`] = null
      student[`${run}BusId`] = null
      continue
    }
    const stretch = placeRun(student, run, routes[run])
    // The mock keeps each child's bus, read from the Schedule, so its
    // screens can count riders as before.
    student[`${run}BusId`] =
      routeBus(routes[run].id, stretch, trips[run].id)?.id ?? null
  }
  // Placed for the first time: they join Students and fees start today.
  if (student.stage === 'needs-route' && !student.joinedOn) {
    student.joinedOn = toDateKey(sampleNow())
  }
  student.stage = 'on-route'
  return withDetails(student)
}

// ── Waiting for a route (Modules 4 and 5, Part 3) ───────────────────────
// The same rules as app/students/groups.py and waiting.py.

function refused(status, code, message) {
  const error = new AdminServiceError(message)
  error.status = status
  error.code = code
  return error
}

function runsOf(student) {
  const plan = PLANS[student.plan]
  return ['morning', 'evening'].filter((run) =>
    run === 'morning' ? plan.hasMorning : plan.hasEvening,
  )
}

// A stop no child boards at any more goes.
function removeIfUnused(routeId, stopId) {
  if (!routeId || !stopId) return
  const used = store.students.some(
    (s) => s.pickup?.stopId === stopId || s.dropoff?.stopId === stopId,
  )
  const route = findRoute(routeId)
  if (!used && route) route.stops = route.stops.filter((s) => s.id !== stopId)
}

// POST /admin/students/{id}/take-off-route: off both runs, pins kept.
export function takeOffRoute(studentId) {
  const student = findStudent(studentId)
  if (student.stage !== 'on-route') {
    throw refused(
      409,
      'NOT_ON_ROUTE',
      `${student.name.split(' ')[0]} isn't on a route. Reload to see the latest.`,
    )
  }
  for (const run of ['morning', 'evening']) {
    const routeId = student[`${run}RouteId`]
    const place = run === 'morning' ? student.pickup : student.dropoff
    const stopId = place?.stopId
    // An evening with no drop-off of its own shares the pickup's stop,
    // cleared with the morning.
    if (place) place.stopId = null
    student[`${run}RouteId`] = null
    student[`${run}BusId`] = null
    removeIfUnused(routeId, stopId)
  }
  student.stage = 'needs-route' // joinedOn is kept: still on Students
  // A sample child on a route since the term began has no joinedOn; give
  // them one well before the first due date, so their fees don't move.
  student.joinedOn ??= addDays(currentTerm().dueDates[0], -30)
}

// Each child in turn on a copy of the route: (stretch per run, new stops).
function whereTheyGo(route, students) {
  const copy = { ...route, stops: route.stops.map((s) => ({ ...s })) }
  const stretchOf = {}
  let added = 0
  for (const student of students) {
    for (const run of runsOf(student)) {
      const found = where(copy, placeOf(student, run))
      if (!found.stop.shared) {
        copy.stops.splice(found.index, 0, {
          id: `new-${added}`,
          name: found.stop.name,
          position: placeOf(student, run).position,
          time: found.stop.time,
          stretch: found.stretch,
        })
        added += 1
      }
      stretchOf[`${student.id}:${run}`] = found.stretch
    }
  }
  return { stretchOf, added }
}

const distanceWords = (m) =>
  m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${m} m`

// The contract's GroupOption: how the whole group would go on `route`.
export function groupOption(route, students, trips) {
  const { stretchOf, added } = whereTheyGo(route, students)
  const needs = new Map()
  let noTrip = null
  for (const student of students) {
    const ridden = studentTrips(student)
    for (const run of runsOf(student)) {
      const trip = ridden[run]
      if (!trip) {
        noTrip ??= { student, run }
        continue
      }
      const key = `${trip.id}:${stretchOf[`${student.id}:${run}`]}`
      needs.set(key, (needs.get(key) ?? 0) + 1)
    }
  }
  const order = trips.map((t) => t.id)
  const seats = [...needs.entries()]
    .map(([key, count]) => {
      const [tripId, stretch] = key.split(':')
      return { tripId, stretch: Number(stretch), count }
    })
    .sort(
      (a, b) =>
        order.indexOf(a.tripId) - order.indexOf(b.tripId) ||
        a.stretch - b.stretch,
    )
    .map(({ tripId, stretch, count }) => {
      const trip = trips.find((t) => t.id === tripId)
      const bus = routeBus(route.id, stretch, tripId)
      const riders = bus ? busStudents(store.students, bus.id, trip).length : 0
      return {
        trip: { id: trip.id, name: trip.name, time: trip.time },
        stretch,
        bus: bus ? { id: bus.id, number: bus.number, seats: bus.seats } : null,
        free: bus ? Math.max(bus.seats - riders, 0) : 0,
        needs: count,
      }
    })
  let problem = noTrip ? 'NO_TRIP' : null
  for (const entry of seats) {
    if (problem) break
    if (!entry.bus) problem = 'NO_BUS'
    else if (entry.free < entry.needs) problem = 'BUS_FULL'
  }
  let far = null
  for (const student of students) {
    for (const run of runsOf(student)) {
      const distance = nearestMetres(route, placeOf(student, run).position)
      if (!far || distance > far.distance) far = { distance, student, run }
    }
  }
  return {
    route: { id: route.id, name: route.name },
    metres: far?.distance ?? 0,
    newStops: added,
    seats,
    fits: problem === null,
    problem,
    warning:
      far && far.distance > FAR_METRES
        ? `${far.student.name.split(' ')[0]}'s ${RUN_WORDS[far.run]} is ${distanceWords(far.distance)} from this route.`
        : null,
  }
}

function refusalOf(option, students) {
  if (option.problem === 'NO_TRIP') {
    for (const student of students) {
      for (const run of runsOf(student)) {
        if (!studentTrips(student)[run]) {
          return refused(
            409,
            'NO_TRIP',
            `No trip time covers ${student.grade} on the ${RUN_WORDS[run]} yet. Add one in Fleet first.`,
          )
        }
      }
    }
  }
  for (const entry of option.seats) {
    const trip = entry.trip.name[0].toLowerCase() + entry.trip.name.slice(1)
    const where =
      entry.stretch > 1
        ? `stretch ${entry.stretch} of the ${trip}`
        : `the ${trip}`
    if (!entry.bus) {
      return refused(
        409,
        'NO_BUS',
        `${option.route.name} has no bus on ${where}. Give it one in the Schedule first.`,
      )
    }
    if (entry.free < entry.needs) {
      const seats = entry.free === 1 ? 'free seat' : 'free seats'
      return refused(
        409,
        'BUS_FULL',
        `${entry.bus.number} has ${entry.free} ${seats} on ${where}, not ${entry.needs}.`,
      )
    }
  }
  return null
}

const byName = (a, b) =>
  a.name.localeCompare(b.name) || a.id.localeCompare(b.id)

// POST /admin/placements/approve: the whole group on one route, or nobody.
export function placeGroup(studentIds, routeId, trips) {
  const route = findRoute(routeId)
  if (!route) throw refused(404, 'NOT_FOUND', 'We could not find that route.')
  const students = studentIds.map((id) =>
    store.students.find((s) => s.id === id),
  )
  if (students.some((s) => s?.stage !== 'needs-route' || !s.joinedOn)) {
    throw refused(
      409,
      'NOT_WAITING',
      'Some of these students are no longer waiting for a route. Reload to see the latest.',
    )
  }
  students.sort(byName)
  const option = groupOption(route, students, trips)
  const problem = option.problem && refusalOf(option, students)
  if (problem) throw problem
  const before = route.stops.length
  for (const student of students) {
    const ridden = studentTrips(student)
    for (const run of runsOf(student)) {
      const stretch = placeRun(student, run, route)
      student[`${run}BusId`] =
        routeBus(route.id, stretch, ridden[run].id)?.id ?? null
    }
    student.stage = 'on-route' // joinedOn is kept
  }
  return {
    route: { id: route.id, name: route.name },
    placed: students.length,
    newStops: route.stops.length - before,
  }
}
