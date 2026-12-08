import type { CSSProperties } from 'react'

import { initials } from '../lib/format'
import { speakerColor } from '../lib/speakers'
import './Avatar.css'

/** A speaker's initials in their tone. */
export function Avatar({ name, size = 28 }: { name: string; size?: number }) {
  return (
    <span
      className="avatar"
      style={{ width: size, height: size, background: speakerColor(name) }}
      title={name}
      aria-hidden="true"
    >
      {initials(name)}
    </span>
  )
}

/** Overlapping avatars, then "+N" for the rest. */
export function AvatarStack({ names, max = 4 }: { names: string[]; max?: number }) {
  const shown = names.slice(0, max)
  const hidden = names.length - shown.length
  return (
    <span className="avatar-stack" aria-label={names.join(', ')} role="img">
      {shown.map((name) => (
        <Avatar key={name} name={name} size={24} />
      ))}
      {hidden > 0 && <span className="avatar avatar--more">+{hidden}</span>}
    </span>
  )
}

/** The speaker's name in a small pill with their tone, as in the transcript. */
export function SpeakerTag({ name }: { name: string }) {
  return (
    <span className="speaker-tag" style={{ '--tone': speakerColor(name) } as CSSProperties}>
      {name}
    </span>
  )
}
