import { type FormEvent, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'

import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { MeetingList } from '../../features/meetings/MeetingList'
import { StatTiles } from '../../features/meetings/StatTiles'
import { UploadCard } from '../../features/meetings/UploadCard'
import './pages.css'

/** Home: workspace numbers, upload, ask across meetings, and the meeting list. */
export function DashboardPage() {
  const [params] = useSearchParams()
  const query = params.get('q') ?? ''

  return (
    <div className="page">
      <header className="page__header">
        <h1 className="page__title">Dashboard</h1>
        <p className="muted">
          Upload meeting transcripts, then ask about discussions, decisions and action items. Every
          answer cites who said it, and when.
        </p>
      </header>
      <StatTiles />
      <div className="dashboard-grid">
        <div className="dashboard-grid__side">
          <UploadCard />
          <AskAcrossCard />
        </div>
        <MeetingList query={query} />
      </div>
    </div>
  )
}

/** A shortcut into the Ask AI page with the question already sent. */
function AskAcrossCard() {
  const navigate = useNavigate()
  const [question, setQuestion] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    const trimmed = question.trim()
    if (trimmed) navigate(`/ask?q=${encodeURIComponent(trimmed)}`)
  }

  return (
    <Card title="Ask across all meetings" icon="sparkle">
      <form className="ask-across" onSubmit={submit}>
        <label htmlFor="ask-across" className="visually-hidden">
          Question about all meetings
        </label>
        <input
          id="ask-across"
          type="text"
          maxLength={1000}
          placeholder="e.g. Which action items are still open?"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <Button
          type="submit"
          variant="primary"
          icon="send"
          iconOnly
          aria-label="Ask"
          disabled={!question.trim()}
        />
      </form>
    </Card>
  )
}
