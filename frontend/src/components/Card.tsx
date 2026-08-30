import type { ReactNode } from 'react'

interface CardProps {
  children: ReactNode
  className?: string
  padded?: boolean
}

/** Generic surface container used across dashboard, forms and lists. */
export default function Card({ children, className, padded = true }: CardProps) {
  const classes = ['card', padded ? 'card-padded' : '', className ?? ''].filter(Boolean).join(' ')
  return <div className={classes}>{children}</div>
}
