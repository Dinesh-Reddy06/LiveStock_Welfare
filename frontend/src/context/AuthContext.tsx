import { useQueryClient } from '@tanstack/react-query'
import type { Session } from '@supabase/supabase-js'
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'

import { apiClient, ApiError, setAccessToken } from '../api/apiClient'
import { supabaseAuth } from '../api/supabaseAuth'
import type { Address, Profile, ProfileUpdateInput, Role, ServiceVillage } from '../types'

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
  // PHASE 1 (items 3/7/9/10): collected once at registration, for
  // VETERINARIAN/PARA_VET (primaryDistrict + serviceAreas) and OFFICIAL
  // (primaryDistrict as their single jurisdiction district, + department/
  // designation) only — undefined/omitted for FARMER. Never editable again
  // afterward (see MyProfilePage, which only ever displays these).
  primaryDistrict?: string
  // Structured service areas: each village carries the gazetteer id that
  // case eligibility is matched on. Replaced a flat string[] of typed names,
  // which could not tell two same-named villages apart.
  serviceVillages?: ServiceVillage[]
  department?: string
  designation?: string
  // PHASE 2 (2026), item 2: required alongside the above for
  // VETERINARIAN/PARA_VET/OFFICIAL — see RoleCoverageFields.
  professionalIdNumber?: string
}

interface SignupOutcome {
  /** false means: the auth account exists, but the profiles row does not
   * (yet) — the caller should route to the /finish-setup retry screen
   * instead of the dashboard. */
  profileReady: boolean
  // PHASE 2 (2026): handed back so SignupPage can offer the document-upload
  // step for a professional role right away, without a second fetch.
  profile?: Profile
}

interface AuthContextValue {
  session: Session | null
  profile: Profile | null
  loading: boolean
  // PHASE 1 BUG FIX (item 2, "auth/profile races"): `loading` only covers
  // the initial Supabase session lookup. `profile` is fetched separately,
  // asynchronously, after a session appears (see loadProfile below) --
  // there is a real window, on every login and on every full-page refresh,
  // where `session` is already set but `profile` hasn't resolved yet.
  // ProtectedRoute used to read that window as "authenticated, no profile"
  // and redirect to /finish-setup, even for accounts that have a perfectly
  // good profile -- a visible flash to the wrong route (and, on some
  // browsers, a lost deep link) on every login/refresh. `profileLoading`
  // lets callers (ProtectedRoute) distinguish "still checking" from
  // "checked, and there really is no profile".
  profileLoading: boolean
  profileError: string | null
  signUp: (input: SignupInput) => Promise<SignupOutcome>
  signIn: (email: string, password: string) => Promise<void>
  signOut: () => Promise<void>
  retryProfileCreation: (input: Omit<SignupInput, 'email' | 'password'>) => Promise<void>
  updateProfile: (input: ProfileUpdateInput) => Promise<void>
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [session, setSession] = useState<Session | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [loading, setLoading] = useState(true)
  // Starts true: on first mount we don't yet know whether there's a session
  // to load a profile for. Resolved to false as soon as we know either way
  // (no session at all, or a profile fetch attempt has completed).
  //
  // PERFORMANCE (the tab-switch reload): this must only ever be true while
  // we genuinely do not know whether a profile exists. It used to be set
  // back to `true` on every profile reload, and `ProtectedRoute` renders a
  // full-page "Loading…" whenever it is true — so a token refresh, or
  // simply switching browser tabs and back, unmounted the entire
  // application and remounted every page from scratch, re-firing all of
  // their fetches. `loadProfile` now takes a `background` flag for exactly
  // this reason: a refresh of a profile we already hold never touches it.
  const [profileLoading, setProfileLoading] = useState(true)
  const [profileError, setProfileError] = useState<string | null>(null)
  // Which user id the currently-held profile belongs to. Lets the auth
  // listener tell "the same user's token was refreshed" (nothing to do)
  // apart from "a different user signed in" (reload).
  const loadedForUserId = useRef<string | null>(null)

  // Guards against a second, genuine race: signUp() fires an explicit
  // createProfileRow() (a POST) at the same time Supabase's own
  // onAuthStateChange listener fires loadProfile() (a GET) in response to
  // the same new session. Whichever resolves LAST used to win — so a
  // fresh 201 from createProfileRow could be immediately overwritten with
  // `null` by a 404 from a loadProfile() that started earlier but happened
  // to resolve later. Every write to `profile` bumps this counter and
  // captures its own value first, so a stale response can never clobber a
  // newer one, regardless of resolution order.
  const profileRequestSeq = useRef(0)

  const loadProfile = useCallback(async ({ background = false } = {}) => {
    const seq = ++profileRequestSeq.current
    // A background refresh keeps the current profile (and therefore the whole
    // rendered app) on screen while it revalidates. Only a load where we have
    // nothing to show blocks.
    if (!background) setProfileLoading(true)
    try {
      const loaded = await apiClient.get<Profile>('/profiles/me')
      if (seq !== profileRequestSeq.current) return
      setProfile(loaded)
      setProfileError(null)
    } catch (err) {
      if (seq !== profileRequestSeq.current) return
      if (err instanceof ApiError && err.status === 404) {
        // Authenticated, but no profile row yet — not an error state, the
        // UI will route to signup-completion.
        setProfile(null)
      } else if (!background) {
        setProfileError('Could not load your profile. Check your connection and try again.')
      }
      // A failed *background* refresh is deliberately silent: we already have
      // a good profile on screen, and a transient dropout should not turn the
      // app into an error page.
    } finally {
      if (seq === profileRequestSeq.current) {
        // Always resolved here, success or failure — this is the flag
        // ProtectedRoute waits on before it's safe to conclude "no profile
        // exists" and redirect to /finish-setup.
        setProfileLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    let active = true

    /**
     * Single place that reacts to "the session is now X".
     *
     * Called both by the initial getSession() and by every
     * onAuthStateChange event. Supabase emits on sign-in, sign-out, token
     * refresh, and whenever it re-validates the session — which includes
     * the browser tab regaining focus. The previous version responded to
     * ALL of those by re-fetching /profiles/me behind a blocking loading
     * flag, which is what made switching tabs blank the whole app and
     * remount (and therefore re-fetch) every page. Keying off the user id
     * means a token refresh for the user we already have is a no-op.
     */
    function applySession(newSession: Session | null) {
      if (!active) return
      setSession(newSession)
      // Keep the API client's token current — this is what lets apiClient
      // skip getSession() on every request.
      setAccessToken(newSession?.access_token ?? null)
      setLoading(false)

      if (!newSession) {
        // Signed out (or never signed in): drop the profile and every
        // cached server response, so the next account can never see the
        // previous one's data.
        if (loadedForUserId.current !== null) queryClient.clear()
        loadedForUserId.current = null
        setProfile(null)
        setProfileLoading(false)
        return
      }

      const userId = newSession.user.id
      if (loadedForUserId.current === userId) {
        // Same user, new token. Nothing to fetch, nothing to unmount.
        return
      }

      // A different user, or the first session of this page load.
      const isAccountSwitch = loadedForUserId.current !== null
      if (isAccountSwitch) queryClient.clear()
      loadedForUserId.current = userId
      void loadProfile()
    }

    void supabaseAuth.auth.getSession().then(({ data }) => applySession(data.session))
    const { data: listener } = supabaseAuth.auth.onAuthStateChange((_event, newSession) =>
      applySession(newSession),
    )

    return () => {
      active = false
      listener.subscription.unsubscribe()
    }
  }, [loadProfile, queryClient])

  const createProfileRow = useCallback(async (input: Omit<SignupInput, 'email' | 'password'>) => {
    const seq = ++profileRequestSeq.current
    const created = await apiClient.post<Profile>('/profiles/me', {
      full_name: input.fullName,
      role: input.role,
      preferred_language: input.preferredLanguage,
      address: input.address,
      phone_number: input.phoneNumber,
      primary_district: input.primaryDistrict,
      service_area_villages: input.serviceVillages ?? [],
      department: input.department,
      designation: input.designation,
      professional_id_number: input.professionalIdNumber,
    })
    profileRequestSeq.current = seq
    setProfile(created)
    setProfileError(null)
    setProfileLoading(false)
    return created
  }, [])

  // PHASE 1 (item 3, prototype location rule): address/service-areas/
  // jurisdiction are captured once at registration and are display-only
  // afterward — this no longer accepts or sends `address`. Kept to name,
  // language and phone, which stay self-service.
  const updateProfile = useCallback(async (input: ProfileUpdateInput) => {
    const seq = ++profileRequestSeq.current
    const updated = await apiClient.put<Profile>('/profiles/me', {
      full_name: input.full_name,
      preferred_language: input.preferred_language,
      phone_number: input.phone_number,
    })
    profileRequestSeq.current = seq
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
        const created = await createProfileRow(input)
        return { profileReady: true, profile: created }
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
    // Invalidate any in-flight loadProfile/createProfileRow call so it can
    // never re-populate `profile` after this sign-out resolves.
    profileRequestSeq.current += 1
    await supabaseAuth.auth.signOut()
    setProfile(null)
    setProfileError(null)
    setProfileLoading(false)
  }, [])

  // PERFORMANCE: this used to be a fresh object literal on every render, so
  // every `useAuth()` consumer — Layout, NotificationBell, ProtectedRoute,
  // RoleRoute and every page — re-rendered whenever anything in this
  // provider changed, whether or not the value they read had. Memoizing on
  // the actual values means a consumer only re-renders when something it
  // could observe genuinely changed.
  const value = useMemo(
    () => ({
      session,
      profile,
      loading,
      profileLoading,
      profileError,
      signUp,
      signIn,
      signOut,
      retryProfileCreation,
      updateProfile,
    }),
    [
      session,
      profile,
      loading,
      profileLoading,
      profileError,
      signUp,
      signIn,
      signOut,
      retryProfileCreation,
      updateProfile,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within an AuthProvider')
  return ctx
}
