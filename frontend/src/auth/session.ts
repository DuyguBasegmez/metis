import { create } from 'zustand'
import type { User } from '../contracts'
import { getMe, setUnauthorizedHandler, signOut as apiSignOut } from '../api/client'
import { disconnectStream } from '../stream/connection'

type AuthState = {
  status: 'checking' | 'signed_out' | 'signed_in' | 'error'
  user: User | null
  /** the session ended while a document was open: start clean after signing in again */
  expired: boolean
  check: () => Promise<void>
  signedIn: (user: User) => void
  /** false when the server could not be reached: the session is still alive, stay signed in */
  signOut: () => Promise<boolean>
}

export const useAuth = create<AuthState>((set, get) => ({
  status: 'checking',
  user: null,
  expired: false,
  check: async () => {
    try {
      const user = await getMe()
      set(user ? { status: 'signed_in', user } : { status: 'signed_out', user: null })
    } catch {
      set({ status: 'error', user: null })
    }
  },
  signedIn: (user) => {
    if (get().expired) {
      // The canvas, stream and watchers were set up for the old session: reload the page.
      window.location.reload()
      return
    }
    set({ status: 'signed_in', user })
  },
  signOut: async () => {
    try {
      await apiSignOut()
    } catch {
      return false
    }
    disconnectStream()
    // Back to the start screen with nothing of the old session in memory.
    window.location.assign(window.location.pathname)
    return true
  },
}))

setUnauthorizedHandler(() => {
  const { status } = useAuth.getState()
  if (status !== 'signed_in') return
  disconnectStream()
  useAuth.setState({ status: 'signed_out', user: null, expired: true })
})
