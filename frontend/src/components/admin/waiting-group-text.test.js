import { describe, expect, it } from 'vitest'
import {
  groupSummary,
  optionDetail,
  optionLabel,
  optionNotes,
  seatLines,
} from './waiting-group-text'

const entry = (overrides) => ({
  trip: { id: 'junior-am', name: 'Junior pickup', time: '06:00' },
  stretch: 1,
  bus: { id: 'bus-06', number: 'Bus 06', seats: 33 },
  free: 7,
  needs: 2,
  ...overrides,
})

const option = (overrides) => ({
  route: { id: 'ruaka', name: 'Ruaka route' },
  metres: 400,
  newStops: 0,
  seats: [entry()],
  fits: true,
  problem: null,
  warning: null,
  ...overrides,
})

describe('optionLabel and optionDetail', () => {
  it('names the route, its new stops, and why it does not fit', () => {
    expect(optionLabel(option())).toBe('Ruaka route · shares their stops')
    expect(optionLabel(option({ newStops: 1 }))).toBe(
      'Ruaka route · 1 new stop',
    )
    expect(
      optionLabel(option({ newStops: 3, fits: false, problem: 'BUS_FULL' })),
    ).toBe('Ruaka route · 3 new stops · not enough seats')
    expect(optionLabel(option({ fits: false, problem: 'NO_BUS' }))).toBe(
      'Ruaka route · shares their stops · no bus',
    )
    expect(optionDetail(option())).toBe(
      'Passes within 400 m of the farthest home.',
    )
    expect(optionDetail(option({ metres: 2100 }))).toBe(
      'Passes within 2.1 km of the farthest home.',
    )
  })
})

describe('seatLines', () => {
  it('gives each trip time and stretch its bus and free seats', () => {
    expect(
      seatLines(
        option({
          seats: [
            entry(),
            entry({
              trip: { id: 'pm', name: 'Drop-off', time: '16:00' },
              stretch: 2,
              bus: null,
              free: 0,
            }),
          ],
        }),
      ),
    ).toEqual([
      'Junior pickup, 06:00 · Bus 06 · 7 free, 2 joining',
      'Drop-off, 16:00, stretch 2 · no bus in the Schedule · 2 joining',
    ])
  })
})

describe('optionNotes', () => {
  it('says nothing when the bus has room and the route is close', () => {
    expect(optionNotes(option())).toEqual([])
  })

  it('warns about a far home and a bus left nearly full', () => {
    expect(
      optionNotes(
        option({
          warning: "Zuri's pickup is 2.1 km from this route.",
          seats: [entry({ free: 3, needs: 2 })],
        }),
      ),
    ).toEqual([
      "Zuri's pickup is 2.1 km from this route.",
      'Bus 06 will be at 32 of 33 seats on the junior pickup after this.',
    ])
  })
})

describe('groupSummary', () => {
  it('describes how spread out and how big the group is', () => {
    const students = Array.from({ length: 6 }, (_, n) => ({ id: n }))
    expect(groupSummary({ students, spreadKm: 1.2, canFillBus: false })).toBe(
      'Homes within 1.2 km of each other · too few to fill a bus of their own',
    )
    expect(
      groupSummary({ students: [{}], spreadKm: 0, canFillBus: false }),
    ).toBe('One home · too few to fill a bus of their own')
  })
})
