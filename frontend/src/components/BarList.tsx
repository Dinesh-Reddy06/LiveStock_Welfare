interface BarListItem {
  key: string
  label: string
  value: number
  color?: string
}

interface BarListProps {
  items: BarListItem[]
}

/** A plain, hand-rolled horizontal bar list — no charting library, in
 * keeping with the project's hand-built Icon set and "no new dependencies
 * where a lightweight local component does the job" convention. Bars are
 * sized relative to the largest value in the list. */
export default function BarList({ items }: BarListProps) {
  const max = Math.max(1, ...items.map((item) => item.value))
  return (
    <div className="bar-list">
      {items.map((item) => (
        <div className="bar-list-row" key={item.key}>
          <span className="bar-list-label" title={item.label}>
            {item.label}
          </span>
          <span className="bar-list-track">
            <span
              className="bar-list-fill"
              style={{ width: `${(item.value / max) * 100}%`, background: item.color }}
            />
          </span>
          <span className="bar-list-value">{item.value}</span>
        </div>
      ))}
    </div>
  )
}
