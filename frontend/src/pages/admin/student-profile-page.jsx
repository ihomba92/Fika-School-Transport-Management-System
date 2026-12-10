import { useCallback, useState } from 'react'
import { ArrowLeft, MapPin, Pencil, Phone } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { PlanBadge } from '@/components/admin/plan-badge'
import { RoutePicker } from '@/components/admin/route-picker'
import { StudentFeeBadge } from '@/components/admin/student-fee-badge'
import { StudentTodayCard } from '@/components/admin/student-today-card'
import { TakeOffRouteButton } from '@/components/admin/take-off-route-button'
import { Card } from '@/components/common/card'
import { LoadError } from '@/components/common/load-error'
import { PageLoading } from '@/components/common/page-loading'
import { PersonPhoto } from '@/components/common/person-photo'
import { PLANS } from '@/config/plans'
import { useServiceData } from '@/hooks/use-service-data'
import { formatDayMonth, formatKes, formatPhone } from '@/lib/format'
import { getStudent } from '@/services/admin-service'

// One student's profile (FR-2.5): photo, plan, stops, parent and fees, and
// their route for each run, which the admin sets here (FR-3.2). A student
// gets a route, never a bus (decided 7 Dec 2026): the Schedule decides which
// bus runs the route each shift, and who drives it.
export function AdminStudentProfilePage() {
  const { studentId } = useParams()
  const load = useCallback(() => getStudent(studentId), [studentId])
  const profile = useServiceData(load)

  if (profile.status === 'loading') return <PageLoading />
  if (profile.status === 'error') {
    return (
      <LoadError message={profile.error.message} onRetry={profile.reload} />
    )
  }

  const { student } = profile.data

  return (
    <div className="flex flex-col gap-6">
      <Link
        to="/admin/students"
        className="flex w-fit items-center gap-2 text-sm font-semibold hover:underline"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        All students
      </Link>

      <Card className="flex flex-col gap-6 p-6 sm:flex-row sm:items-center">
        {/* The photo the parent added, large enough to recognise the child. */}
        <PersonPhoto
          name={student.name}
          src={student.photoUrl}
          className="size-32 rounded-3xl text-3xl"
        />
        <div className="flex flex-col gap-2">
          <p className="font-mono text-[11px] font-semibold tracking-[0.08em] text-muted-foreground uppercase">
            {student.stage !== 'needs-route'
              ? 'Student'
              : student.joinedOn
                ? 'Student · taken off their route, waiting for one'
                : 'Student · accepted, needs a route'}
          </p>
          <h1 className="font-heading text-3xl font-extrabold tracking-tight">
            {student.name}
          </h1>
          <p className="flex flex-wrap items-center gap-2 text-muted-foreground">
            {student.grade}
            <PlanBadge plan={student.plan} />
            <StudentFeeBadge student={student} />
          </p>
        </div>
      </Card>

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="flex flex-col gap-6">
          <RouteCard
            key={[student.morningRouteId, student.eveningRouteId].join('-')}
            student={student}
            onSaved={profile.reload}
          />
        </div>

        <aside className="flex flex-col gap-6">
          <StudentTodayCard
            student={student}
            today={profile.data.today}
            onChanged={profile.reload}
          />
          <Card className="flex flex-col gap-3 p-6">
            <h2 className="font-heading text-lg font-bold">
              Parent / guardian
            </h2>
            <p className="font-semibold">{student.guardian.name}</p>
            <a
              href={`tel:${student.guardian.phone}`}
              className="flex w-fit items-center gap-2 rounded-full border px-4 py-2.5 text-sm font-semibold hover:bg-muted"
            >
              <Phone className="size-4" aria-hidden="true" />
              {formatPhone(student.guardian.phone)}
            </a>
          </Card>
          <FeesCard student={student} />
        </aside>
      </div>
    </div>
  )
}

function Detail({ label, value }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="font-mono text-[11px] font-semibold tracking-[0.06em] text-muted-foreground uppercase">
        {label}
      </dt>
      <dd className="font-semibold">{value}</dd>
    </div>
  )
}

function FeesCard({ student }) {
  const { fees } = student
  if (fees.status === 'not-billed') {
    return (
      <Card className="flex flex-col gap-2 p-6">
        <h2 className="font-heading text-lg font-bold">Fees</h2>
        <p className="text-sm text-muted-foreground">
          Fees start once the student is on a bus.
        </p>
      </Card>
    )
  }
  return (
    <Card className="flex flex-col gap-3 p-6">
      <h2 className="font-heading text-lg font-bold">Fees this term</h2>
      <dl className="grid grid-cols-3 gap-3">
        <Detail label="Fee" value={formatKes(fees.fee)} />
        <Detail label="Paid" value={formatKes(fees.paid)} />
        <Detail label="Balance" value={formatKes(fees.balance)} />
      </dl>
      {student.removedOn ? (
        <p className="rounded-2xl bg-muted px-4 py-3 text-sm text-muted-foreground">
          Taken off the bus on {formatDayMonth(student.removedOn)} for unpaid
          fees. Once the balance is paid, choose a route and a bus below to put
          them back.
        </p>
      ) : (
        student.isFlagged && (
          <p className="rounded-2xl bg-danger-soft px-4 py-3 text-sm text-danger">
            {formatKes(fees.amountDue)} was due on{' '}
            {formatDayMonth(fees.dueDate)} and the grace period ended on{' '}
            {formatDayMonth(fees.graceEndsOn)}. The system has flagged this
            student. Nobody is removed from a bus until you confirm it on the
            Payments page.
          </p>
        )
      )}
    </Card>
  )
}

const RUNS = [
  ['morning', 'Pickup', 'Pickup point'],
  ['evening', 'Drop-off', 'Drop-off point'],
]

// Where the child gets on or off on a run: the place the parent set. A
// child without a separate drop-off place gets off where they get on.
function placeOf(student, run) {
  return run === 'evening'
    ? (student.dropoff ?? student.pickup)
    : student.pickup
}

// The student's runs: for each run in their plan, where they get on or off,
// the route and the bus. Only the runs of the plan are shown, so a child
// with only the evening sees only the drop-off. The route was chosen when
// the office accepted them (decided 6 Dec 2026), so this shows it, with
// Change route to edit. A student taken off a route later has none: the
// chooser opens at once.
function RouteCard({ student, onSaved }) {
  const plan = PLANS[student.plan]
  const runs = RUNS.filter(([run]) =>
    run === 'morning' ? plan.hasMorning : plan.hasEvening,
  )
  const hasRoute = runs.some(([run]) => student[`${run}Route`])
  const [isEditing, setIsEditing] = useState(!hasRoute)
  // Taken off their route: straight to the choice of a new one.
  const showPicker = isEditing || !hasRoute
  const firstName = student.name.split(' ')[0]

  return (
    <Card className="flex flex-col gap-5 p-6">
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h2 className="font-heading text-lg font-bold">
            {runs.length === 1
              ? `${runs[0][1]} and route`
              : 'Pickup, drop-off and route'}
          </h2>
          <p className="text-sm text-muted-foreground">
            {showPicker
              ? 'Routes passing nearest the pin come first. The bus is the one the Schedule has on that route each shift.'
              : 'The bus is the one the Schedule has on the route each shift.'}
          </p>
        </div>
        {hasRoute && !showPicker && (
          <div className="flex shrink-0 flex-wrap justify-end gap-2">
            <button
              type="button"
              onClick={() => setIsEditing(true)}
              className="flex h-10 shrink-0 items-center gap-2 rounded-full border px-4 text-sm font-semibold hover:bg-muted"
            >
              <Pencil className="size-4" aria-hidden="true" />
              Change route
            </button>
            {student.stage === 'on-route' && (
              <TakeOffRouteButton student={student} onTakenOff={onSaved} />
            )}
          </div>
        )}
      </div>

      {showPicker ? (
        <div className="flex flex-col gap-3">
          <RoutePicker
            studentId={student.id}
            firstName={firstName}
            submitLabel="Save route"
            onSaved={onSaved}
          />
          {hasRoute && (
            <button
              type="button"
              onClick={() => setIsEditing(false)}
              className="h-10 w-fit self-end rounded-full px-4 text-sm font-semibold hover:bg-muted"
            >
              Cancel
            </button>
          )}
        </div>
      ) : (
        <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {runs.map(([run, label, pointLabel]) => {
            const route = student[`${run}Route`]
            const bus = student[`${run}Bus`]
            const trip = student[`${run}Trip`]
            const place = placeOf(student, run)
            return (
              <div key={run} className="flex flex-col gap-1">
                <dt className="font-mono text-[11px] font-semibold tracking-[0.08em] text-muted-foreground uppercase">
                  {label}
                </dt>
                <dd className="flex gap-2 text-sm">
                  <MapPin
                    className="mt-0.5 size-4 shrink-0 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <span>
                    <span className="text-muted-foreground">
                      {pointLabel}:{' '}
                    </span>
                    {place?.address ?? 'Not set'}
                  </span>
                </dd>
                <dd className="font-semibold">{route?.name ?? 'No route'}</dd>
                <dd className="text-sm text-muted-foreground">
                  {trip ? `${trip.name}, ${trip.time}` : 'No trip time yet'}
                  {bus ? ` · ${bus.number}` : ' · no bus in the Schedule'}
                </dd>
              </div>
            )
          })}
        </dl>
      )}
    </Card>
  )
}
