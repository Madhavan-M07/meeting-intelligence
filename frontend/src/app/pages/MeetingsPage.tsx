import { type FormEvent, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { Icon } from '../../components/Icon'
import { MeetingList } from '../../features/meetings/MeetingList'
import './pages.css'

/** Every meeting, searchable (`?q=`), each with "Chat" (on the dashboard) and "Transcript". */
export function MeetingsPage() {
  const [params] = useSearchParams()
  const query = params.get('q') ?? ''

  return (
    <div className="page">
      <header className="page__header page__header--row">
        <div>
          <h1 className="page__title">Meetings</h1>
          <p className="muted">
            Every uploaded meeting. Choose <strong>Chat</strong> to talk about one meeting on the
            dashboard, or <strong>Transcript</strong> to read it line by line.
          </p>
        </div>
        <Link to="/?upload=1" className="button button--primary">
          <Icon name="upload" size={16} />
          Upload transcript
        </Link>
      </header>
      {/* Keyed by the query, so a search from the top bar shows up in the box. */}
      <SearchBox key={query} initial={query} />
      <MeetingList query={query} />
    </div>
  )
}

function SearchBox({ initial }: { initial: string }) {
  const [, setParams] = useSearchParams()
  const [draft, setDraft] = useState(initial)

  function search(event: FormEvent) {
    event.preventDefault()
    const trimmed = draft.trim()
    setParams(trimmed ? { q: trimmed } : {}, { replace: true })
  }

  return (
    <form role="search" className="meetings-search" onSubmit={search}>
      <Icon name="search" />
      <label htmlFor="meetings-search" className="visually-hidden">
        Find meetings by title
      </label>
      <input
        id="meetings-search"
        type="search"
        placeholder="Find meetings by title…  (press Enter)"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
      />
    </form>
  )
}
