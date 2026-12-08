import { useCallback, useId, useState } from 'react'
import { AlertTriangle, Bus, Loader2, MapPin } from 'lucide-react'
import { toast } from 'sonner'
import { LoadError } from '@/components/common/load-error'
import { useServiceData } from '@/hooks/use-service-data'
import { assignStudent, getPlacement } from '@/services/admin-service'

// Choosing a child's route for each run of their plan (decided 7 Dec 2026):
// a route, never a bus. The bus is the one the Schedule has on that route,
// on the stretch the child's stop falls in. Routes come nearest first; a
// route far from the pin warns, and one whose bus has no free seat can't
// be saved until the Schedule gives it a bigger bus.
//
// Used by the accepted card on New applications and by the student's page.

const RUN_LABELS = { morning: 'Pickup', evening: 'Drop-off' }

const selectClass =
  'h-12 w-full min-w-0 rounded-xl border bg-card px-3 outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50'

// "450 m" or "3.2 km".
function distance(metres) {
  return metres >= 1000 ? `${(metres / 1000).toFixed(1)} km` : `${metres} m`
}

function optionLabel(option) {
  const parts = [option.route.name, distance(option.stop.metres)]
  if (option.problem) parts.push(option.problem.code === 'NO_BUS' ? 'no bus' : 'bus full')
  return parts.join(' · ')
}

export function RoutePicker({
  studentId,
  firstName,
  submitLabel = 'Save routes',
  onSaved,
}) {
  const load = useCallback(() => getPlacement(studentId), [studentId])
  const data = useServiceData(load)

  if (data.status === 'loading') {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        Finding the nearest routes…
      </p>
    )
  }
  if (data.status === 'error') return <LoadError onRetry={data.reload} />
  return (
    <RouteChoices
      runs={data.data.runs}
      studentId={studentId}
      firstName={firstName}
      submitLabel={submitLabel}
      onSaved={onSaved}
    />
  )
}

function RouteChoices({ runs, studentId, firstName, submitLabel, onSaved }) {
  const active = ['morning', 'evening'].filter((run) => runs[run])
  // The current route if they have one, else the nearest as a suggestion.
  const start = (run) => {
    const options = runs[run].options
    return (options.find((o) => o.isCurrent) ?? options[0])?.route.id ?? ''
  }
  const [choice, setChoice] = useState(() =>
    Object.fromEntries(active.map((run) => [run, start(run)])),
  )
  const [isSaving, setIsSaving] = useState(false)

  const picked = (run) =>
    runs[run].options.find((o) => o.route.id === choice[run]) ?? null
  const blocked = active.some(
    (run) => !picked(run) || (picked(run).problem && !picked(run).isCurrent),
  )
  const unchanged = active.every((run) => picked(run)?.isCurrent)

  async function save(event) {
    event.preventDefault()
    setIsSaving(true)
    try {
      const body = {
        morning: choice.morning ? { routeId: choice.morning } : null,
        evening: choice.evening ? { routeId: choice.evening } : null,
      }
      const student = await assignStudent(studentId, body)
      const names = [...new Set(active.map((run) => picked(run).route.name))]
      toast.success(`${firstName} is on the ${names.join(' and the ')}`, {
        description: 'The parent and the drivers are told.',
      })
      onSaved?.(student)
    } catch (error) {
      toast.error(error.message)
      setIsSaving(false)
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-5">
      {active.map((run) => (
        <RunChoice
          key={run}
          run={run}
          placement={runs[run]}
          value={choice[run]}
          option={picked(run)}
          sameStopAsPickup={
            run === 'evening' &&
            Boolean(runs.morning) &&
            choice.morning === choice.evening &&
            samePin(runs.morning.place.position, runs.evening.place.position)
          }
          onChange={(routeId) =>
            setChoice((current) => ({ ...current, [run]: routeId }))
          }
        />
      ))}
      <div className="flex justify-end">
        <button
          type="submit"
          disabled={blocked || unchanged || isSaving}
          className="flex h-12 items-center gap-2 rounded-full bg-primary px-6 font-bold text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
        >
          {isSaving && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
          {submitLabel}
        </button>
      </div>
    </form>
  )
}

// The same pin for pickup and drop-off (to about 10 cm): on the same route
// they share one stop.
function samePin(a, b) {
  return Math.abs(a[0] - b[0]) < 1e-6 && Math.abs(a[1] - b[1]) < 1e-6
}

function RunChoice({ run, placement, value, option, sameStopAsPickup, onChange }) {
  const { trip, place, options } = placement
  // Unique on the page: New applications shows one card per accepted child,
  // and a label must find its own card's menu, not the first on the page.
  const id = `${useId()}-${run}-route`
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-semibold">
        {RUN_LABELS[run]}
        {trip ? (
          <span className="font-normal text-muted-foreground">
            {' '}
            · {trip.name}, <span className="font-mono">{trip.time}</span>
          </span>
        ) : (
          <span className="font-normal text-warning">
            {' '}
            · no trip time covers this grade yet
          </span>
        )}
      </legend>
      <p className="flex gap-2 text-sm text-muted-foreground">
        <MapPin className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        {place.address}
      </p>
      <label htmlFor={id} className="sr-only">
        {RUN_LABELS[run]} route
      </label>
      <select
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className={selectClass}
      >
        {options.map((o) => (
          <option key={o.route.id} value={o.route.id}>
            {optionLabel(o)}
            {o.isCurrent ? ' · current' : ''}
          </option>
        ))}
      </select>
      {option && (
        <OptionDetails
          run={run}
          option={option}
          trip={trip}
          sameStopAsPickup={sameStopAsPickup}
        />
      )}
    </fieldset>
  )
}

// Where the child gets on or off. A route keeps one list of stops with
// pickup times; the drop-off runs it in reverse at the Schedule's evening
// time, so the drop-off line names the stop without a clock time.
function stopLine({ run, stop, sameStopAsPickup }) {
  if (run === 'morning') {
    return stop.shared
      ? `Shares the stop ${stop.name}, ${distance(stop.metres)} away, at ${stop.time}.`
      : `A new stop, ${stop.name}, at about ${stop.time}. Earlier stops move a little earlier.`
  }
  if (sameStopAsPickup) {
    return `Gets off at the same stop as the pickup, ${stop.name}.`
  }
  return stop.shared
    ? `Gets off at the stop ${stop.name}, ${distance(stop.metres)} away.`
    : `Gets off at a new stop, ${stop.name}, on the way back.`
}

function OptionDetails({ run, option, trip, sameStopAsPickup }) {
  const { stop, bus, problem, warning } = option
  return (
    <div className="flex flex-col gap-2 text-sm">
      <p className="text-muted-foreground">
        {stopLine({ run, stop, sameStopAsPickup })}
      </p>
      {bus && trip && (
        <p className="flex items-center gap-2 text-muted-foreground">
          <Bus className="size-4 shrink-0" aria-hidden="true" />
          Boards {bus.number}: {bus.riders} of {bus.seats} seats taken on the{' '}
          {trip.name.toLowerCase()}.
        </p>
      )}
      {warning && (
        <p
          role="status"
          className="flex gap-2 rounded-xl bg-warning-soft px-4 py-3 font-medium text-warning"
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {warning}
        </p>
      )}
      {problem && !option.isCurrent && (
        <p
          role="alert"
          className="rounded-xl bg-destructive/10 px-4 py-3 font-medium text-destructive"
        >
          {problem.message}
        </p>
      )}
    </div>
  )
}
