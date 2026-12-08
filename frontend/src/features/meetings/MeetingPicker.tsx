import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'

import type { MeetingListItem } from '../../api/client'
import { Icon } from '../../components/Icon'
import { Skeleton } from '../../components/States'
import { formatDate, plural } from '../../lib/format'
import { StatusBadge } from './StatusBadge'
import { useMeetingList } from './queries'
import './MeetingPicker.css'

type MeetingPickerProps = {
  /** The meeting being talked about, if loaded. */
  current: Pick<MeetingListItem, 'id' | 'title' | 'status'> | null
  onSelect: (meetingId: string) => void
}

/**
 * "Talking about: [Q1 planning ▾]". Opens a searchable list of all meetings (newest first), so
 * any of hundreds of meetings is two keystrokes away; "Browse all meetings" opens the full list.
 */
export function MeetingPicker({ current, onSelect }: MeetingPickerProps) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const panelId = useId()

  useEffect(() => {
    if (!open) return
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  function pick(meetingId: string) {
    setOpen(false)
    onSelect(meetingId)
  }

  return (
    <div className="picker" ref={rootRef}>
      <span className="picker__label">Talking about</span>
      <button
        type="button"
        className="picker__toggle"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`Change meeting (now: ${current?.title ?? 'none'})`}
        onClick={() => setOpen((value) => !value)}
      >
        <Icon name="meetings" size={16} />
        <span className="picker__current">{current?.title ?? 'Choose a meeting'}</span>
        {current && current.status !== 'ready' && <StatusBadge status={current.status} />}
        <span className="picker__chevron" aria-hidden="true">
          ▾
        </span>
      </button>
      {open && (
        <PickerPanel
          id={panelId}
          currentId={current?.id ?? null}
          onPick={pick}
          onClose={() => setOpen(false)}
        />
      )}
    </div>
  )
}

type PickerPanelProps = {
  id: string
  currentId: string | null
  onPick: (meetingId: string) => void
  onClose: () => void
}

function PickerPanel({ id, currentId, onPick, onClose }: PickerPanelProps) {
  const [query, setQuery] = useState('')
  const list = useMeetingList(query.trim())
  const meetings = list.data?.pages.flatMap((page) => page.items) ?? []

  return (
    <div id={id} className="picker__panel" role="dialog" aria-label="Choose a meeting">
      <label className="visually-hidden" htmlFor={`${id}-search`}>
        Find a meeting by title
      </label>
      <input
        id={`${id}-search`}
        className="picker__search"
        type="search"
        placeholder="Find a meeting by title…"
        // The panel opens on purpose, to type: focus the search box.
        autoFocus
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      {list.isPending ? (
        <Skeleton lines={3} />
      ) : meetings.length === 0 ? (
        <p className="picker__empty muted">No meeting title contains that text.</p>
      ) : (
        <ul className="picker__list" aria-label="Meetings">
          {meetings.map((meeting) => (
            <li key={meeting.id}>
              <button
                type="button"
                className="picker__option"
                aria-current={meeting.id === currentId ? 'true' : undefined}
                onClick={() => onPick(meeting.id)}
              >
                <span className="picker__option-title">{meeting.title}</span>
                <span className="picker__option-meta muted">
                  {formatDate(meeting.meeting_date ?? meeting.created_at)}
                  {meeting.conversation_count > 0 &&
                    ` · ${plural(meeting.conversation_count, 'chat')}`}
                </span>
                {meeting.status !== 'ready' && <StatusBadge status={meeting.status} />}
              </button>
            </li>
          ))}
        </ul>
      )}
      <Link to="/meetings" className="picker__all" onClick={onClose}>
        Browse all meetings
        <Icon name="jump" size={14} />
      </Link>
    </div>
  )
}
