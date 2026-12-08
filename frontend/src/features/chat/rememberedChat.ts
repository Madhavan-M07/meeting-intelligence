/**
 * Which conversation each chat panel had open, for this browser tab (sessionStorage), so that
 * leaving a page and coming back reopens it. Only the id is kept; the messages come from the
 * server. Storage can be unavailable (private mode, quota): then nothing is remembered.
 */

const KEY_PREFIX = 'chat:'

export function rememberedConversation(slot: string): string | null {
  try {
    return sessionStorage.getItem(KEY_PREFIX + slot)
  } catch {
    return null
  }
}

/** `id` null forgets the slot (a new chat). */
export function rememberConversation(slot: string, id: string | null): void {
  try {
    if (id) sessionStorage.setItem(KEY_PREFIX + slot, id)
    else sessionStorage.removeItem(KEY_PREFIX + slot)
  } catch {
    // Not remembered: the chat still works, it just starts empty next time.
  }
}
