import { createClient } from '@supabase/supabase-js'

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY

if (!supabaseUrl || !supabaseAnonKey) {
  throw new Error(
    'Missing VITE_SUPABASE_URL / VITE_SUPABASE_ANON_KEY. Copy frontend/.env.example to ' +
      'frontend/.env and fill in the anon (public) key only — never the service_role key.',
  )
}

// This client is used ONLY for Supabase Auth (signup / login / session /
// token refresh) with the public anon key. It never talks to the database
// directly — all application data access goes through the FastAPI backend,
// which verifies this session's access token server-side (see
// backend/app/auth/dependencies.py).
export const supabaseAuth = createClient(supabaseUrl, supabaseAnonKey)
