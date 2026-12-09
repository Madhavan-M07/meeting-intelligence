import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { stubApi } from '../../test/fakeApi'
import { UploadCard } from './UploadCard'

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <UploadCard />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function chooseFile(name: string) {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')
  if (!input) throw new Error('file input missing')
  return userEvent.upload(input, new File(['[00:00:01] A: hi'], name), { applyAccept: false })
}

const DRAFT = '[00:00:01] Speaker 1: Ship Friday.\n[00:00:09] Speaker 2: QA first.\n'
const RENAMED = '[00:00:01] Priya: Ship Friday.\n[00:00:09] Speaker 2: QA first.\n'
const ONE_LINE = '[00:00:01] Speaker 1: Hi.\n'
const LOCAL_DRAFT =
  '[00:00:01] Speaker: Ship Friday.\n[00:00:05] Speaker: QA first.\n[00:00:09] Speaker: Agreed.\n'

describe('UploadCard', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('rejects a wrong file type before uploading', async () => {
    const fetchMock = stubApi({})
    renderCard()

    await chooseFile('notes.pdf')

    expect(screen.getByRole('alert')).toHaveTextContent('not a .txt or .vtt transcript')
    expect(screen.getByRole('button', { name: /Upload and analyse/ })).toBeDisabled()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('fills the date from the file name, and sends the date the user changed it to', async () => {
    const sent: { meetingDate?: FormDataEntryValue | null } = {}
    stubApi({
      '/api/v1/meetings': (_url, init) => {
        if (!(init?.body instanceof FormData)) throw new Error('expected a multipart upload')
        sent.meetingDate = init.body.get('meeting_date')
        return Response.json(
          {
            id: 'new',
            title: 'review',
            status: 'processing',
            utterance_count: 1,
            speakers: ['A'],
            duration_s: 1,
          },
          { status: 202 },
        )
      },
    })
    renderCard()

    await chooseFile('2026-12-09-review.txt')
    const date = screen.getByLabelText('Meeting date')
    expect(date).toHaveValue('2026-12-09')

    await userEvent.clear(date)
    await userEvent.type(date, '2026-12-08')
    await userEvent.click(screen.getByRole('button', { name: /Upload and analyse/ }))

    expect(await screen.findByRole('link', { name: 'Open' })).toBeInTheDocument()
    expect(sent.meetingDate).toBe('2026-12-08')
  })

  it('lists the lines the server could not parse', async () => {
    stubApi({
      '/api/v1/meetings': () =>
        Response.json(
          {
            title: 'Transcript format is invalid',
            status: 422,
            errors: [{ line: 14, reason: 'missing timestamp' }],
          },
          { status: 422, headers: { 'content-type': 'application/problem+json' } },
        ),
    })
    renderCard()

    await chooseFile('bad.txt')
    await userEvent.click(screen.getByRole('button', { name: /Upload and analyse/ }))

    expect(await screen.findByText('Transcript format is invalid')).toBeInTheDocument()
    expect(screen.getByText('Line 14')).toBeInTheDocument()
  })

  it('confirms an upload and links to the meeting', async () => {
    stubApi({
      '/api/v1/meetings': () =>
        Response.json(
          {
            id: 'new',
            title: 'Weekly',
            status: 'processing',
            utterance_count: 12,
            speakers: ['A'],
            duration_s: 300,
          },
          { status: 202 },
        ),
    })
    renderCard()

    await chooseFile('weekly.vtt')
    await userEvent.click(screen.getByRole('button', { name: /Upload and analyse/ }))

    expect(await screen.findByRole('link', { name: 'Open' })).toHaveAttribute(
      'href',
      '/meetings/new',
    )
  })

  it('transcribes a recording, lets the speakers be named, then uploads the reviewed text', async () => {
    const sent: { file?: FormDataEntryValue | null } = {}
    const fetchMock = stubApi({
      '/api/v1/transcriptions': () =>
        Response.json({
          transcript: DRAFT,
          speakers: ['Speaker 1', 'Speaker 2'],
          line_count: 2,
          duration_s: 9,
          model: 'gemini-test',
          speakers_separated: true,
        }),
      '/api/v1/meetings': (_url, init) => {
        if (!(init?.body instanceof FormData)) throw new Error('expected a multipart upload')
        sent.file = init.body.get('file')
        return Response.json(
          {
            id: 'new',
            title: 'standup',
            status: 'processing',
            utterance_count: 2,
            speakers: ['Priya', 'Speaker 2'],
            duration_s: 9,
          },
          { status: 202 },
        )
      },
    })
    renderCard()

    await chooseFile('standup.mp3')
    expect(screen.queryByRole('button', { name: /Upload and analyse/ })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Transcribe recording/ }))

    const name = await screen.findByRole('textbox', { name: 'Name for Speaker 1' })
    await userEvent.clear(name)
    await userEvent.type(name, 'Priya{Enter}')
    expect(screen.getByRole('textbox', { name: /Transcript/ })).toHaveValue(RENAMED)
    expect(fetchMock).toHaveBeenCalledTimes(1) // nothing uploaded yet

    await userEvent.click(screen.getByRole('button', { name: /Upload and analyse/ }))

    expect(await screen.findByRole('link', { name: 'Open' })).toBeInTheDocument()
    const uploaded = sent.file
    if (!(uploaded instanceof File)) throw new Error('nothing was uploaded')
    expect(uploaded.name).toBe('standup.txt')
    expect(await uploaded.text()).toBe(RENAMED)
  })

  it('refuses a speaker name the transcript format cannot hold', async () => {
    stubApi({
      '/api/v1/transcriptions': () =>
        Response.json({
          transcript: ONE_LINE,
          speakers: ['Speaker 1'],
          line_count: 1,
          duration_s: 1,
          model: 'gemini-test',
          speakers_separated: true,
        }),
    })
    renderCard()

    await chooseFile('a.wav')
    await userEvent.click(screen.getByRole('button', { name: /Transcribe recording/ }))
    const name = await screen.findByRole('textbox', { name: 'Name for Speaker 1' })
    await userEvent.type(name, ': PM{Enter}')

    expect(screen.getByRole('alert')).toHaveTextContent('cannot contain')
    expect(screen.getByRole('textbox', { name: /Transcript/ })).toHaveValue(ONE_LINE)
  })

  it('says why a recording could not be transcribed', async () => {
    stubApi({
      '/api/v1/transcriptions': () =>
        Response.json(
          {
            title: 'Service unavailable',
            status: 503,
            detail: 'Dependency unavailable: voice transcription (set GEMINI_API_KEY to use it)',
          },
          { status: 503, headers: { 'content-type': 'application/problem+json' } },
        ),
    })
    renderCard()

    await chooseFile('a.m4a')
    await userEvent.click(screen.getByRole('button', { name: /Transcribe recording/ }))

    expect(await screen.findByText(/GEMINI_API_KEY/)).toBeInTheDocument()
  })

  it('asks who said each line when the local model could not tell voices apart', async () => {
    stubApi({
      '/api/v1/transcriptions': () =>
        Response.json({
          transcript: LOCAL_DRAFT,
          speakers: ['Speaker'],
          line_count: 3,
          duration_s: 9,
          model: 'whisper-base',
          speakers_separated: false,
        }),
    })
    renderCard()

    await chooseFile('standup.wav')
    await userEvent.click(screen.getByRole('button', { name: /Transcribe recording/ }))

    expect(await screen.findByText(/Transcribed on this computer/)).toBeInTheDocument()
    expect(screen.getByText(/3 lines still without a name/)).toBeInTheDocument()
    await userEvent.type(
      screen.getByRole('combobox', { name: 'Speaker at 00:00:01' }),
      'Priya{Enter}',
    )
    await userEvent.type(
      screen.getByRole('combobox', { name: 'Speaker at 00:00:05' }),
      'Bob{Enter}',
    )

    expect(screen.getByRole('textbox', { name: 'Transcript' })).toHaveValue(
      '[00:00:01] Priya: Ship Friday.\n[00:00:05] Bob: QA first.\n[00:00:09] Speaker: Agreed.\n',
    )
    expect(screen.getByText(/1 line still without a name/)).toBeInTheDocument()
  })
})
