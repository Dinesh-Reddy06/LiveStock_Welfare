import Alert from '../components/Alert'
import Card from '../components/Card'
import { useAuth } from '../context/AuthContext'

/**
 * Reached only by a profile role this frontend doesn't build a dedicated
 * UI for (FIELD_WORKER/OFFICIAL accounts use the reporter-style pages;
 * anything else — e.g. a role added later — lands here instead of an
 * infinite redirect loop between the farmer and vet sections).
 */
export default function NoAccessPage() {
  const { profile, signOut } = useAuth()

  return (
    <div className="page page-narrow">
      <Card>
        <h1>No dashboard for this account yet</h1>
        <Alert variant="info">
          Your account role{profile ? ` (${profile.role})` : ''} doesn&apos;t have a dedicated screen in this
          application yet. Please contact your administrator.
        </Alert>
        <button type="button" className="button-secondary" onClick={() => void signOut()}>
          Sign out
        </button>
      </Card>
    </div>
  )
}
