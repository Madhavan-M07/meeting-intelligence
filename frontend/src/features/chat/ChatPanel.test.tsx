import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'

import { answerParts } from './answerParts'
import { ChatPanel } from './ChatPanel'
import type { Chat, ChatTurn } from './useChat'

// Count how often each answer is drawn: answerParts runs once per render of a turn.
vi.mock('./answerParts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./answerParts')>()
  return { answerParts: vi.fn(actual.answerParts) }
})

function turn(id: number, answer: string, status: ChatTurn['status']): ChatTurn {
  return {
    id,
    question: `Question ${id}`,
    answer,
    citations: status === 'done' ? [] : null,
    route: 'factual_qa',
    standaloneQuestion: null,
    historyUsed: 0,
    answered: status === 'done' ? true : null,
    status,
    error: null,
  }
}

// useChat keeps its actions the same between renders; so does this fake.
const noop = () => {}

function chatWith(turns: ChatTurn[]): Chat {
  return {
    turns,
    busy: turns.at(-1)?.status === 'streaming',
    restoring: false,
    conversationId: null,
    ask: async () => {},
    stop: noop,
    retry: noop,
    reset: noop,
    resume: noop,
  }
}

function panel(chat: Chat) {
  return (
    <MemoryRouter>
      <ChatPanel
        chat={chat}
        title="Ask"
        placeholder="Ask"
        suggestions={[]}
        // A new handler on every render, like the pages pass.
        onCitation={() => {}}
      />
    </MemoryRouter>
  )
}

describe('ChatPanel', () => {
  it('redraws only the streaming answer when a token arrives', () => {
    const finished = turn(1, 'Friday.', 'done')
    const { rerender } = render(panel(chatWith([finished, turn(2, 'On', 'streaming')])))
    vi.mocked(answerParts).mockClear()

    rerender(panel(chatWith([finished, turn(2, 'On Monday', 'streaming')])))

    expect(answerParts).toHaveBeenCalledTimes(1)
    expect(answerParts).toHaveBeenCalledWith('On Monday', null)
  })
})
