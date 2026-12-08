import { type KeyboardEvent, useId, useState } from 'react'

import { Icon } from '../../components/Icon'
import { plural } from '../../lib/format'
import {
  PLACEHOLDER_SPEAKER,
  draftLines,
  renameSpeaker,
  setLineSpeaker,
  speakerNameProblem,
  speakersIn,
} from './transcriptDraft'
import './TranscriptReview.css'

/**
 * A draft transcript made from a recording, before it is uploaded: give the speakers real names
 * (so answers cite the right person) and fix any words.
 *
 * When the model told the voices apart (Gemini), each speaker is renamed once. When it could not
 * (local Whisper: every line says "Speaker"), each line gets its own speaker box.
 */
export function TranscriptReview({
  text,
  speakersSeparated,
  onChange,
}: {
  text: string
  speakersSeparated: boolean
  onChange: (text: string) => void
}) {
  const lines = draftLines(text)
  const unnamed = lines.filter((line) => line.speaker === PLACEHOLDER_SPEAKER).length

  return (
    <section className="review" aria-label="Review the transcript">
      {speakersSeparated ? (
        <>
          <div className="review__head">
            <strong>Review before uploading</strong>
            <span className="muted">
              Speakers were told apart by their voices. Give them real names so answers cite the
              right person. Giving two speakers the same name merges them.
            </span>
          </div>
          <div className="review__speakers">
            {speakersIn(text).map((speaker) => (
              <SpeakerName
                key={speaker}
                name={speaker}
                label={`Name for ${speaker}`}
                onRename={(to) => onChange(renameSpeaker(text, speaker, to))}
              />
            ))}
          </div>
        </>
      ) : (
        <LineSpeakers text={text} onChange={onChange} unnamed={unnamed} />
      )}

      <details className="review__edit" open={speakersSeparated}>
        <summary>Edit the text · {plural(lines.length, 'line')}</summary>
        <textarea
          aria-label="Transcript"
          className="review__text mono"
          value={text}
          rows={10}
          spellCheck={false}
          onChange={(event) => onChange(event.target.value)}
        />
      </details>
    </section>
  )
}

/** One speaker box per line, for drafts whose speakers could not be told apart. */
function LineSpeakers({
  text,
  onChange,
  unnamed,
}: {
  text: string
  onChange: (text: string) => void
  unnamed: number
}) {
  const listId = useId()
  const names = speakersIn(text).filter((name) => name !== PLACEHOLDER_SPEAKER)

  return (
    <>
      <div className="review__notice" role="note">
        <Icon name="bulb" />
        <div>
          <strong>Transcribed on this computer: say who is speaking</strong>
          <span className="muted">
            Gemini wasn’t available, so the local model transcribed this. It can’t tell voices
            apart, so each sentence is its own line. Type who said it; names you’ve used are
            suggested.
            {unnamed > 0 && ` ${plural(unnamed, 'line')} still without a name.`}
          </span>
        </div>
      </div>
      <datalist id={listId}>
        {names.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      <ol className="review__lines">
        {draftLines(text).map((line) => (
          <li key={`${line.index}:${line.speaker}`} className="review__line">
            <span className="review__clock mono">{line.clock}</span>
            <SpeakerName
              name={line.speaker === PLACEHOLDER_SPEAKER ? '' : line.speaker}
              label={`Speaker at ${line.clock}`}
              placeholder="Who?"
              listId={listId}
              onRename={(to) => onChange(setLineSpeaker(text, line.index, to))}
            />
            <span className="review__said">{line.text}</span>
          </li>
        ))}
      </ol>
    </>
  )
}

/** A speaker name box: applied when it loses focus or Enter is pressed, if the name is valid. */
function SpeakerName({
  name,
  label,
  onRename,
  placeholder,
  listId,
}: {
  name: string
  label: string
  onRename: (to: string) => void
  placeholder?: string
  listId?: string
}) {
  const [value, setValue] = useState(name)
  const changed = value.trim() !== name && value.trim() !== ''
  const problem = changed ? speakerNameProblem(value) : null

  function commit() {
    if (changed && !problem) onRename(value.trim())
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key !== 'Enter') return
    event.preventDefault() // rename, don't submit the upload form
    commit()
  }

  return (
    <div className="review__speaker">
      <input
        type="text"
        aria-label={label}
        aria-invalid={problem ? true : undefined}
        placeholder={placeholder}
        list={listId}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onBlur={commit}
        onKeyDown={onKeyDown}
      />
      {problem && (
        <span className="review__problem" role="alert">
          {problem}
        </span>
      )}
    </div>
  )
}
