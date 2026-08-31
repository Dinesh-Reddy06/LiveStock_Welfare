import type { Session } from '@supabase/supabase-js'
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from 'react'

import { apiClient, ApiError } from '../api/apiClient'
import { supabaseAuth } from '../api/supabaseAuth'
import type { Address, Profile, ProfileUpdateInput, Role } from '../types'

interface SignupInput {
  email: string
  password: string
  fullName: string
  role: Role
  // FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026, req #1): every role
  // must supply their own free-text address at signup — never a dropdown
  // built from other users' saved locations, and never optional.
  address: Address
  preferredLanguage: string
  // Mandatory for every role as of this pass (req #1).
  phoneNumber: string
}

interface SignupOutcome {
  /** false means: the auth account exists, but the profiles row does not
   * (yet) — the caller should route to the /finish-setup retry screen
   * instead of the dashboard. */
  profileReady: boolean
}

interface AuthContextValue {
  session: Session | null
  profile: Profile | null
  loading: boolean
  profileError: string | null
  signUp: (input: SignupInput) => Promise<SignupOutcome>
  signIn: (email: string, password: string) => Promise<void>
  signOut: () => Promise<void>
  retryProfileCreation: (input: Omit<SignupInput, 'email' | 'password'>) => Promise<void>
  updateProfile: (input: ProfileUpdateInput) => Promise<void>
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [loading, setLoading] = useState(true)
  const [profileError, setProfileError] = useState<string | null>(null)

  const loadProfile = useCallback(async () => {
    try {
      const loaded = await apiClient.get<Profile>('/profiles/me')
      setProfile(loaded)
      setProfileError(null)
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        // Authenticated, but no profile row yet — not an error state, the
        // UI will route to signup-completion.
        setProfile(null)
      } else {
        setProfileError('Could not load your profile. Check your connection and try again.')
      }
    }
  }, [])

  useEffect(() => {
    let active = true
    supabaseAuth.auth.getSession().then(({ data }) => {
      if (!active) return
      setSession(data.session)
      setLoading(false)
      if (data.session) void loadProfile()
    })
    const { data: listener } = supabaseAuth.auth.onAuthStateChange((_event, newSession) => {
      setSession(newSession)
      if (newSession) {
        void loadProfile()
      } else {
        setProfile(null)
      }
    })
    return () => {
      active = false
      listener.subscription.unsubscribe()
    }
  }, [loadProfile])

  const createProfileRow = useCallback(async (input: Omit<SignupInput, 'email' | 'password'>) => {
    const created = await apiClient.post<Profile>('/profiles/me', {
      full_name: input.fullName,
      role: input.role,
      preferred_language: input.preferredLanguage,
      address: input.address,
      phone_number: input.phoneNumber,
    })
    setProfile(created)
    setProfileError(null)
  }, [])

  const updateProfile = useCallback(async (input: ProfileUpdateInput) => {
    const updated = await apiClient.put<Profile>('/profiles/me', {
      full_name: input.full_name,
      preferred_language: input.preferred_language,
      address: input.address,
      phone_number: input.phone_number,
    })
    setProfile(updated)
  }, [])

  const signUp = useCallback(
    async (input: SignupInput): Promise<SignupOutcome> => {
      const { data, error } = await supabaseAuth.auth.signUp({
        email: input.email,
        password: input.password,
      })
      // A real signup failure (bad email, weak password, email already
      // registered, ...): nothing was created, safe to surface directly on
      // the signup form.
      if (error) throw error

      setSession(data.session)

      if (!data.session) {
        // Project has email confirmation enabled: the auth account exists
        // but there's no session yet to call the backend with. The profile
        // row gets created on first successful login instead (see signIn).
        return { profileReady: false }
      }

      try {
        await createProfileRow(input)
        return { profileReady: true }
      } catch {
        // DEFENSIVE HANDLING (requirement): the Supabase Auth account was
        // created successfully and the user has a valid session, but the
        // application profile row failed to be created (e.g. the network
        // dropped, or the backend was briefly unreachable). We deliberately
        // do NOT throw here — throwing would make the signup form show a
        // generic error even though the account is real, which would
        // confuse a farmer into retrying signup with the same email (which
        // would then fail as "already registered"). Instead we record a
        // clear profileError and let the caller route to a dedicated
        // "finish setting up your account" screen that retries the same,
        // idempotent profile-creation call.
        setProfileError(
          'Your account was created, but we could not finish setting up your profile.',
        )
        return { profileReady: false }
      }
    },
    [createProfileRow],
  )

  const retryProfileCreation = useCallback(
    async (input: Omit<SignupInput, 'email' | 'password'>) => {
      try {
        await createProfileRow(input)
      } catch (err) {
        setProfileError(
          'Still could not set up your profile. Please check your connection and try again.',
        )
        throw err
      }
    },
    [createProfileRow],
  )

  const signIn = useCallback(async (email: string, password: string) => {
    const { error } = await supabaseAuth.auth.signInWithPassword({ email, password })
    if (error) throw error
    // onAuthStateChange will fire and call loadProfile(); if that comes
    // back 404 (profile missing — e.g. signup was interrupted earlier),
    // ProtectedRoute below sends the user to /finish-setup automatically.
  }, [])

  const signOut = useCallback(async () => {
    await supabaseAuth.auth.signOut()
    setProfile(null)
    setProfileError(null)
  }, [])

  return (
    <AuthContext.Provider
      value={{
        session,
        profile,
        loading,
        profileError,
        signUp,
        signIn,
        signOut,
        retryProfileCreation,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within an AuthProvider')
  return ctx
}
