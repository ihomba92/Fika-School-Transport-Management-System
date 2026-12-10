import { useState } from 'react'
import { Loader2, X } from 'lucide-react'
import { Dialog } from 'radix-ui'
import { toast } from 'sonner'
import { takeOffRoute } from '@/services/admin-service'

// "Take off route" on a student's page (Modules 4 and 5, Part 3), with a
// confirmation that says exactly what happens. The child stays a student
// and waits for a route; the Routes page groups them with neighbours.
export function TakeOffRouteButton({ student, onTakenOff }) {
  const [isOpen, setIsOpen] = useState(false)
  const [isWorking, setIsWorking] = useState(false)
  const firstName = student.name.split(' ')[0]

  async function confirm() {
    setIsWorking(true)
    try {
      await takeOffRoute(student.id)
      toast.success(`${firstName} is off their route`, {
        description: `${firstName} waits for a route on the Routes page. Their parent is notified.`,
      })
      setIsOpen(false)
      onTakenOff()
    } catch (error) {
      toast.error(error.message)
    } finally {
      setIsWorking(false)
    }
  }

  return (
    <Dialog.Root open={isOpen} onOpenChange={setIsOpen}>
      <Dialog.Trigger className="flex h-10 shrink-0 items-center rounded-full border border-danger/40 px-4 text-sm font-semibold text-danger hover:bg-danger-soft">
        Take off route
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content className="fixed inset-x-0 bottom-0 z-50 flex flex-col gap-4 rounded-t-3xl bg-card p-6 text-card-foreground outline-none sm:inset-auto sm:top-1/2 sm:left-1/2 sm:w-full sm:max-w-md sm:-translate-x-1/2 sm:-translate-y-1/2 sm:rounded-3xl">
          <div className="flex items-start justify-between gap-3">
            <Dialog.Title className="font-heading text-xl font-bold">
              Take {firstName} off their route?
            </Dialog.Title>
            <Dialog.Close
              aria-label="Close"
              className="grid size-10 shrink-0 place-items-center rounded-full border hover:bg-muted"
            >
              <X className="size-4" aria-hidden="true" />
            </Dialog.Close>
          </div>
          <Dialog.Description asChild>
            <div className="flex flex-col gap-2 text-sm text-muted-foreground">
              <p>From the next run:</p>
              <ul className="list-disc pl-5">
                <li>
                  {firstName} has no route, morning or evening. A stop no other
                  child uses is removed.
                </li>
                <li>
                  {firstName} stays on Students and waits for a route on the
                  Routes page, grouped with children who live nearby.
                </li>
                <li>Their parent gets a notification.</li>
              </ul>
            </div>
          </Dialog.Description>
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Dialog.Close className="flex h-12 items-center justify-center rounded-full border px-6 font-semibold hover:bg-muted">
              Keep on the route
            </Dialog.Close>
            <button
              type="button"
              onClick={confirm}
              disabled={isWorking}
              className="flex h-12 items-center justify-center gap-2 rounded-full bg-danger px-6 font-bold text-white hover:bg-danger/90 disabled:opacity-50"
            >
              {isWorking && (
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              )}
              Take off route
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
