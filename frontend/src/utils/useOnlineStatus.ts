import { useEffect, useState } from 'react'

/** Plain browser online/offline detection (navigator.onLine +
 * online/offline events) — no polling, no assumption that "online" means
 * the backend itself is reachable, only that the device has a network
 * connection. Good enough to decide whether to attempt a submission or
 * queue it (see offlineQueue.ts); an online-but-backend-down submission
 * still fails normally and surfaces its own error. */
export function useOnlineStatus(): boolean {
  const [online, setOnline] = useState(() => (typeof navigator === 'undefined' ? true : navigator.onLine))

  useEffect(() => {
    function handleOnline() {
      setOnline(true)
    }
    function handleOffline() {
      setOnline(false)
    }
    window.addEventListener('online', handleOnline)
    window.addEventListener('offline', handleOffline)
    return () => {
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
    }
  }, [])

  return online
}
