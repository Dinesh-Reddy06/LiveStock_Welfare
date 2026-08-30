import type { DailyCount } from '../types'

interface TimeSeriesChartProps {
  data: DailyCount[]
}

function shortDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

/** Plain vertical bar chart for "reports over time" — one bar per day in
 * the window, including zero-report days (official_service.get_trends
 * zero-fills the whole window so the series reads as a real day-by-day
 * trend rather than a few wide, scattered bars). Hand-rolled, no charting
 * library, matching BarList.tsx's approach for the other Trends sections.
 * Each column keeps a faint baseline track so a zero-report day is still
 * visible as a distinct day, not just empty space. */
export default function TimeSeriesChart({ data }: TimeSeriesChartProps) {
  if (data.length === 0) return null

  const max = Math.max(1, ...data.map((d) => d.count))
  const peak = data.reduce((best, d) => (d.count > best.count ? d : best), data[0])
  // Avoid a crowded x-axis when the window is long (up to 30 days) — label
  // roughly every 5th day, plus always the first and last.
  const labelEvery = Math.max(1, Math.ceil(data.length / 8))

  return (
    <div>
      {peak.count > 0 && (
        <p className="timeseries-peak">
          Peak: <strong>{peak.count}</strong> report{peak.count === 1 ? '' : 's'} on {shortDate(peak.date)}
        </p>
      )}
      <div className="timeseries-chart">
        {data.map((d) => (
          <div className="timeseries-bar-col" key={d.date} title={`${shortDate(d.date)}: ${d.count} report(s)`}>
            <div className="timeseries-bar" style={{ height: `${(d.count / max) * 100}%` }} />
          </div>
        ))}
      </div>
      <div className="timeseries-axis">
        {data.map((d, i) =>
          i === 0 || i === data.length - 1 || i % labelEvery === 0 ? <span key={d.date}>{shortDate(d.date)}</span> : null,
        )}
      </div>
    </div>
  )
}
