import { Link } from 'react-router'

import { Avatar } from '../../components/Avatar'
import { EmptyState, ErrorState, Skeleton } from '../../components/States'
import { plural } from '../../lib/format'
import { usePeople } from './queries'
import './PeopleDirectory.css'

/** Semantic memory, part one: who has spoken in which meetings. */
export function PeopleDirectory() {
  const people = usePeople()

  if (people.isPending) return <Skeleton lines={4} />
  if (people.isError) {
    return <ErrorState error={people.error} onRetry={() => void people.refetch()} />
  }
  if (people.data.length === 0) {
    return (
      <EmptyState icon="users" title="No people yet">
        Speakers appear here once a meeting is uploaded.
      </EmptyState>
    )
  }
  return (
    <ul className="people">
      {people.data.map((person) => (
        <li key={person.name} className="person">
          <Avatar name={person.name} size={36} />
          <div className="person__body">
            <strong>{person.name}</strong>
            <span className="muted person__count">{plural(person.meetings.length, 'meeting')}</span>
            <div className="person__meetings">
              {person.meetings.map((meeting) => (
                <Link key={meeting.id} to={`/meetings/${meeting.id}`} className="person__meeting">
                  {meeting.title}
                </Link>
              ))}
            </div>
          </div>
        </li>
      ))}
    </ul>
  )
}
