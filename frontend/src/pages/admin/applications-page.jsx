import { ArrowRight, Inbox } from 'lucide-react'
import { Link } from 'react-router'
import {
  AcceptedCard,
  ApplicationCard,
  DeclinedCard,
} from '@/components/admin/application-card'
import { LoadError } from '@/components/common/load-error'
import { PageLoading } from '@/components/common/page-loading'
import { SectionHeading } from '@/components/common/section-heading'
import { PageHeader } from '@/components/layout/page-header'
import { useServiceData } from '@/hooks/use-service-data'
import { plural } from '@/lib/format'
import { listApplications } from '@/services/admin-service'

// New applications (FR-2.4): children their parents added to Fika, before
// the office decides. Accepting one keeps their card here, asking for a
// route; once their routes are saved they join Students (decided 6 Dec
// 2026). Students taken off a route later wait in Students instead.
export function AdminApplicationsPage() {
  const data = useServiceData(listApplications)

  if (data.status === 'loading') return <PageLoading />
  if (data.status === 'error') return <LoadError onRetry={data.reload} />

  const { pending, accepted, declined, needsRouteCount, today } = data.data

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="People"
        title="New applications"
        description="Children their parents added to Fika. Accept a child, then choose their route here; they join Students once it is saved. If you decline, the parent sees your reason."
      />

      {needsRouteCount > 0 && (
        <Link
          to="/admin/students?bus=needs-route"
          className="flex items-center justify-between gap-4 rounded-2xl bg-accent px-5 py-4 text-accent-foreground hover:bg-accent/80"
        >
          <span>
            <span className="font-semibold">
              {plural(needsRouteCount, 'student')} taken off a route{' '}
              {needsRouteCount === 1 ? 'needs' : 'need'} a new one.
            </span>{' '}
            See them in Students.
          </span>
          <ArrowRight className="size-5 shrink-0" aria-hidden="true" />
        </Link>
      )}

      <section aria-labelledby="pending-title" className="flex flex-col gap-3">
        <SectionHeading
          id="pending-title"
          title={`Waiting for your decision (${pending.length})`}
        />
        {pending.length === 0 ? (
          <div className="flex flex-col items-center gap-2 rounded-3xl border border-dashed p-10 text-center text-muted-foreground">
            <Inbox className="size-8" aria-hidden="true" />
            <p>No new applications. You’re up to date.</p>
          </div>
        ) : (
          <ul className="grid grid-cols-1 gap-3 xl:grid-cols-2">
            {pending.map((application) => (
              <li key={application.id}>
                <ApplicationCard
                  application={application}
                  today={today}
                  onChanged={data.reload}
                />
              </li>
            ))}
          </ul>
        )}
      </section>

      {accepted.length > 0 && (
        <section
          aria-labelledby="accepted-title"
          className="flex flex-col gap-3"
        >
          <SectionHeading
            id="accepted-title"
            title={`Accepted · choose a route (${accepted.length})`}
          />
          <ul className="grid grid-cols-1 gap-3 xl:grid-cols-2">
            {accepted.map((application) => (
              <li key={application.id}>
                <AcceptedCard
                  application={application}
                  today={today}
                  onChanged={data.reload}
                />
              </li>
            ))}
          </ul>
        </section>
      )}

      {declined.length > 0 && (
        <section
          aria-labelledby="declined-title"
          className="flex flex-col gap-3"
        >
          <SectionHeading
            id="declined-title"
            title={`Declined (${declined.length})`}
          />
          <ul className="grid grid-cols-1 gap-3 xl:grid-cols-2">
            {declined.map((application) => (
              <li key={application.id}>
                <DeclinedCard
                  application={application}
                  today={today}
                  onChanged={data.reload}
                />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
