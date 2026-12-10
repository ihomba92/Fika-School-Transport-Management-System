import { describe, expect, it } from 'vitest'
import { distanceKm, groupByArea } from './grouping'

const at = (id, position) => ({ id, pickup: { position } })

describe('distanceKm', () => {
  it('measures over the earth, in kilometres', () => {
    // Kilimani to Westlands in Nairobi, about 3.9 km apart in a straight line.
    expect(distanceKm([-1.2921, 36.7856], [-1.2676, 36.8108])).toBeCloseTo(
      3.9,
      0,
    )
    expect(distanceKm([-1.29, 36.78], [-1.29, 36.78])).toBe(0)
  })
})

describe('groupByArea', () => {
  it('groups homes near each other, and keeps far ones apart', () => {
    const groups = groupByArea([
      at('a', [-1.2768, 36.7835]),
      at('b', [-1.2802, 36.7875]),
      at('c', [-1.2102, 36.7781]), // Ruaka, about 7 km away
    ])
    expect(groups.map((g) => g.students.map((s) => s.id))).toEqual([
      ['a', 'b'],
      ['c'],
    ])
    expect(groups[0].spreadKm).toBeCloseTo(0.58, 1)
    expect(groups[1].spreadKm).toBe(0)
  })

  it('merges two groups that a new home links', () => {
    const groups = groupByArea(
      [
        at('a', [-1.27, 36.78]),
        at('b', [-1.27, 36.8]), // 2.2 km from a
        at('c', [-1.27, 36.79]), // 1.1 km from each
      ],
      1.5,
    )
    expect(groups).toHaveLength(1)
    expect(groups[0].students.map((s) => s.id)).toEqual(['a', 'b', 'c'])
  })
})

// const route = (id, stops) => ({ id, name: `${id} route`, stops })
// const kilimani = route('kilimani', [
//   { id: 'k1', name: 'Kirichwa Rd', position: [-1.2905, 36.7835] },
//   { id: 'school', name: 'School', position: [-1.2768, 36.7835] },
// ])
// const ruaka = route('ruaka', [
//   { id: 'r1', name: 'Ruaka market', position: [-1.2105, 36.778] },
//   { id: 'school', name: 'School', position: [-1.28, 36.77] },
// ])
