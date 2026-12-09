import { useState } from 'react'

import { Button } from '../../components/Button'
import { ErrorState } from '../../components/States'
import { useDeleteMeeting } from './queries'

type DeleteMeetingButtonProps = {
  meetingId: string
  /** Called once the meeting is gone, e.g. to leave its page. */
  onDeleted: () => void
}

/** Deletes a meeting after a second click; leaving the button cancels the confirmation. */
export function DeleteMeetingButton({ meetingId, onDeleted }: DeleteMeetingButtonProps) {
  const remove = useDeleteMeeting(meetingId)
  const [confirming, setConfirming] = useState(false)

  function deleteIt() {
    if (!confirming) {
      setConfirming(true)
      return
    }
    remove.mutate(undefined, { onSuccess: onDeleted })
  }

  return (
    <>
      <Button
        variant="ghost"
        icon="trash"
        onClick={deleteIt}
        onBlur={() => setConfirming(false)}
        disabled={remove.isPending}
        title="Deletes the transcript, summary, decisions, action items and the chats about only this meeting"
      >
        {remove.isPending ? 'Deleting…' : confirming ? 'Click again to delete' : 'Delete meeting'}
      </Button>
      {remove.isError && <ErrorState error={remove.error} />}
    </>
  )
}
