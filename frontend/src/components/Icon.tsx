/**
 * Small hand-drawn icon set used throughout the app.
 *
 * Deliberately NOT an npm icon library: the project avoids adding new
 * dependencies where a lightweight local component does the job, and this
 * keeps the whole design free of any external asset/network dependency
 * during an offline hackathon demo. Every icon is plain inline SVG built
 * from basic primitives (circle/line/rect/path), sized by font-size via
 * `1em` width/height so it inherits color and scales with surrounding text.
 */
export type IconName =
  | 'dashboard'
  | 'report'
  | 'animal'
  | 'herd'
  | 'plus'
  | 'edit'
  | 'trash'
  | 'chevronRight'
  | 'menu'
  | 'close'
  | 'globe'
  | 'logout'
  | 'mapPin'
  | 'alertTriangle'
  | 'checkCircle'
  | 'info'
  | 'arrowLeft'
  | 'user'
  | 'users'
  | 'activity'
  | 'shield'
  | 'search'
  | 'calendar'
  | 'camera'
  | 'clock'
  | 'phone'
  | 'stethoscope'
  | 'upload'
  | 'bell'
  | 'trendingUp'
  | 'refresh'
  | 'cloud'
  | 'droplet'
  | 'sun'
  | 'storm'
  | 'syringe'
  | 'flask'
  | 'building'

interface IconProps {
  name: IconName
  size?: number
  className?: string
}

const SHARED_PROPS = {
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
}

function paths(name: IconName) {
  switch (name) {
    case 'dashboard':
      return (
        <>
          <rect x="3.5" y="3.5" width="7.5" height="7.5" rx="1.5" />
          <rect x="13" y="3.5" width="7.5" height="4.5" rx="1.5" />
          <rect x="13" y="10" width="7.5" height="10.5" rx="1.5" />
          <rect x="3.5" y="13" width="7.5" height="7.5" rx="1.5" />
        </>
      )
    case 'report':
      return (
        <>
          <rect x="5" y="4" width="14" height="17" rx="2" />
          <rect x="9" y="2.5" width="6" height="3" rx="1" />
          <line x1="8" y1="11" x2="16" y2="11" />
          <line x1="8" y1="14.5" x2="16" y2="14.5" />
          <line x1="8" y1="18" x2="12.5" y2="18" />
        </>
      )
    case 'animal':
      return (
        <>
          <ellipse cx="12" cy="14" rx="6" ry="5" />
          <circle cx="6.5" cy="7.5" r="2" />
          <circle cx="10.5" cy="5.5" r="1.7" />
          <circle cx="14.5" cy="5.5" r="1.7" />
          <circle cx="17.5" cy="7.5" r="2" />
        </>
      )
    case 'herd':
      return (
        <>
          <ellipse cx="8" cy="14" rx="4.3" ry="3.6" />
          <ellipse cx="16" cy="14" rx="4.3" ry="3.6" />
          <circle cx="5.5" cy="8.5" r="1.6" />
          <circle cx="10.5" cy="8" r="1.6" />
          <circle cx="17.5" cy="8.5" r="1.6" />
        </>
      )
    case 'plus':
      return (
        <>
          <line x1="12" y1="5" x2="12" y2="19" />
          <line x1="5" y1="12" x2="19" y2="12" />
        </>
      )
    case 'edit':
      return (
        <>
          <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4.2 1.1L5 14.8Z" />
          <line x1="14.5" y1="5.5" x2="18" y2="9" />
        </>
      )
    case 'trash':
      return (
        <>
          <line x1="4.5" y1="7" x2="19.5" y2="7" />
          <path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
          <path d="M6.5 7 7.3 19.5A2 2 0 0 0 9.3 21.3h5.4a2 2 0 0 0 2-1.8L17.5 7" />
          <line x1="10.3" y1="11" x2="10.3" y2="17" />
          <line x1="13.7" y1="11" x2="13.7" y2="17" />
        </>
      )
    case 'chevronRight':
      return <polyline points="9 5 16 12 9 19" />
    case 'menu':
      return (
        <>
          <line x1="4" y1="7" x2="20" y2="7" />
          <line x1="4" y1="12" x2="20" y2="12" />
          <line x1="4" y1="17" x2="20" y2="17" />
        </>
      )
    case 'close':
      return (
        <>
          <line x1="6" y1="6" x2="18" y2="18" />
          <line x1="18" y1="6" x2="6" y2="18" />
        </>
      )
    case 'globe':
      return (
        <>
          <circle cx="12" cy="12" r="8.5" />
          <ellipse cx="12" cy="12" rx="3.6" ry="8.5" />
          <line x1="3.5" y1="12" x2="20.5" y2="12" />
        </>
      )
    case 'logout':
      return (
        <>
          <path d="M10 21H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
          <polyline points="15 16 20 11 15 6" />
          <line x1="20" y1="11" x2="9" y2="11" />
        </>
      )
    case 'mapPin':
      return (
        <>
          <path d="M12 21s-6.5-6-6.5-10.8a6.5 6.5 0 0 1 13 0C18.5 15 12 21 12 21Z" />
          <circle cx="12" cy="10.2" r="2.3" />
        </>
      )
    case 'alertTriangle':
      return (
        <>
          <path d="M12 3.5 21.5 20h-19Z" />
          <line x1="12" y1="9.5" x2="12" y2="14" />
          <circle cx="12" cy="17" r="0.15" fill="currentColor" stroke="currentColor" strokeWidth="2.2" />
        </>
      )
    case 'checkCircle':
      return (
        <>
          <circle cx="12" cy="12" r="8.5" />
          <polyline points="8.2 12.3 11 15 15.8 9.3" />
        </>
      )
    case 'info':
      return (
        <>
          <circle cx="12" cy="12" r="8.5" />
          <line x1="12" y1="11" x2="12" y2="16" />
          <circle cx="12" cy="7.6" r="0.15" fill="currentColor" stroke="currentColor" strokeWidth="2.2" />
        </>
      )
    case 'arrowLeft':
      return (
        <>
          <line x1="19" y1="12" x2="5" y2="12" />
          <polyline points="11 6 5 12 11 18" />
        </>
      )
    case 'user':
      return (
        <>
          <circle cx="12" cy="8" r="3.6" />
          <path d="M4.3 20.2a7.7 7.7 0 0 1 15.4 0" />
        </>
      )
    case 'users':
      return (
        <>
          <circle cx="8.5" cy="8" r="3" />
          <path d="M2.8 19.5a5.7 5.7 0 0 1 11.4 0" />
          <circle cx="16.5" cy="9" r="2.4" />
          <path d="M14.7 12.3a5 5 0 0 1 6.5 4.9" />
        </>
      )
    case 'activity':
      return <polyline points="2.5 13 7 13 9.5 6 14 20 16.5 13 21.5 13" />
    case 'shield':
      return <path d="M12 3 20 6.2v5.3c0 5-3.4 8.4-8 9.5-4.6-1.1-8-4.5-8-9.5V6.2Z" />
    case 'search':
      return (
        <>
          <circle cx="10.5" cy="10.5" r="6.5" />
          <line x1="15.3" y1="15.3" x2="20.5" y2="20.5" />
        </>
      )
    case 'calendar':
      return (
        <>
          <rect x="3.5" y="5" width="17" height="15.5" rx="2" />
          <line x1="3.5" y1="10" x2="20.5" y2="10" />
          <line x1="8" y1="3" x2="8" y2="6.5" />
          <line x1="16" y1="3" x2="16" y2="6.5" />
        </>
      )
    case 'camera':
      return (
        <>
          <path d="M4 8h3l1.5-2.5h7L17 8h3a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 20 20H4a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 4 8Z" />
          <circle cx="12" cy="13.5" r="3.6" />
        </>
      )
    case 'clock':
      return (
        <>
          <circle cx="12" cy="12" r="8.5" />
          <polyline points="12 7.5 12 12 15.5 14" />
        </>
      )
    case 'phone':
      return (
        <path d="M6.6 3.5 9 4.3a1.1 1.1 0 0 1 .7 1.3l-.8 3a1.1 1.1 0 0 1-.5.6l-1.6 1a13.5 13.5 0 0 0 5.9 5.9l1-1.6a1.1 1.1 0 0 1 .6-.5l3-.8a1.1 1.1 0 0 1 1.3.7l.8 2.4a1.5 1.5 0 0 1-.5 1.7 4.3 4.3 0 0 1-3.6 1c-5-.6-10-5.5-10.6-10.6a4.3 4.3 0 0 1 1-3.6 1.5 1.5 0 0 1 1.4-.5Z" />
      )
    case 'stethoscope':
      return (
        <>
          <path d="M5.5 3.5v6a4 4 0 0 0 8 0v-6" />
          <line x1="3.7" y1="3.5" x2="7.3" y2="3.5" />
          <line x1="11.7" y1="3.5" x2="15.3" y2="3.5" />
          <path d="M9.5 13.5v2.8a4.7 4.7 0 0 0 9.4 0v-1.3" />
          <circle cx="19.5" cy="12" r="2" />
        </>
      )
    case 'upload':
      return (
        <>
          <path d="M12 16V5" />
          <polyline points="7.5 9.5 12 5 16.5 9.5" />
          <path d="M4.5 16.5v2A2.5 2.5 0 0 0 7 21h10a2.5 2.5 0 0 0 2.5-2.5v-2" />
        </>
      )
    case 'bell':
      return (
        <>
          <path d="M6 10a6 6 0 0 1 12 0c0 4.2 1.4 5.8 2 6.5H4c.6-.7 2-2.3 2-6.5Z" />
          <path d="M10 19.5a2.2 2.2 0 0 0 4 0" />
        </>
      )
    case 'trendingUp':
      return (
        <>
          <polyline points="3.5 17 9.5 11 13.5 15 20.5 7" />
          <polyline points="14.5 7 20.5 7 20.5 13" />
        </>
      )
    case 'refresh':
      return (
        <>
          <path d="M4.5 12a7.5 7.5 0 0 1 12.8-5.3L20 9" />
          <polyline points="20 4 20 9 15 9" />
          <path d="M19.5 12a7.5 7.5 0 0 1-12.8 5.3L4 15" />
          <polyline points="4 20 4 15 9 15" />
        </>
      )
    case 'cloud':
      return (
        <path d="M7 18.5a4.3 4.3 0 0 1-.6-8.5 5.8 5.8 0 0 1 11.2-1.9A4.3 4.3 0 0 1 17.3 18.5H7Z" />
      )
    case 'droplet':
      return (
        <path d="M12 3.3s6.2 7.1 6.2 11.2a6.2 6.2 0 0 1-12.4 0C5.8 10.4 12 3.3 12 3.3Z" />
      )
    case 'sun':
      return (
        <>
          <circle cx="12" cy="12" r="4.3" />
          <line x1="12" y1="2.5" x2="12" y2="5" />
          <line x1="12" y1="19" x2="12" y2="21.5" />
          <line x1="4.2" y1="4.2" x2="6" y2="6" />
          <line x1="18" y1="18" x2="19.8" y2="19.8" />
          <line x1="2.5" y1="12" x2="5" y2="12" />
          <line x1="19" y1="12" x2="21.5" y2="12" />
          <line x1="4.2" y1="19.8" x2="6" y2="18" />
          <line x1="18" y1="6" x2="19.8" y2="4.2" />
        </>
      )
    case 'storm':
      return (
        <>
          <path d="M7 15.5a4.3 4.3 0 0 1-.6-8.5 5.8 5.8 0 0 1 11.2-1.9A4.3 4.3 0 0 1 17.3 15.5H7Z" />
          <polyline points="13 14.5 10.5 18.5 13.5 18.5 11 22.5" />
        </>
      )
    case 'syringe':
      return (
        <>
          <line x1="20" y1="4" x2="17" y2="7" />
          <path d="M17.5 6.5 20 4l-1.5-1.5L16 5" />
          <path d="M15.8 6.2 3.5 18.5V21h2.5L18.3 8.7Z" />
          <line x1="12" y1="9" x2="14.5" y2="11.5" />
          <line x1="9.3" y1="11.7" x2="11.8" y2="14.2" />
        </>
      )
    case 'flask':
      return (
        <>
          <path d="M10 3.5h4" />
          <path d="M10.5 3.5v5.8L5.2 18a1.7 1.7 0 0 0 1.5 2.5h10.6a1.7 1.7 0 0 0 1.5-2.5l-5.3-8.7V3.5" />
          <line x1="7.5" y1="14.5" x2="16.5" y2="14.5" />
        </>
      )
    case 'building':
      return (
        <>
          <rect x="4.5" y="3.5" width="11" height="17" rx="1.2" />
          <line x1="8" y1="7.5" x2="8" y2="7.5" />
          <line x1="11.5" y1="7.5" x2="11.5" y2="7.5" />
          <line x1="8" y1="11" x2="8" y2="11" />
          <line x1="11.5" y1="11" x2="11.5" y2="11" />
          <line x1="8" y1="14.5" x2="8" y2="14.5" />
          <line x1="11.5" y1="14.5" x2="11.5" y2="14.5" />
          <path d="M15.5 9.5h3a1 1 0 0 1 1 1V20h-4" />
          <line x1="9" y1="20" x2="9" y2="20.05" />
          <rect x="8.3" y="17.5" width="2.4" height="3" />
        </>
      )
    default:
      return null
  }
}

export default function Icon({ name, size = 18, className }: IconProps) {
  return (
    <svg
      {...SHARED_PROPS}
      width={size}
      height={size}
      className={className ? `icon ${className}` : 'icon'}
      aria-hidden="true"
      focusable="false"
    >
      {paths(name)}
    </svg>
  )
}
