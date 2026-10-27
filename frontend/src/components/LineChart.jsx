// 지원한 공급사 수(가로)별 남은 총배출량 오차(세로). 두 순서의 seed 평균을 선으로 비교한다
const W = 460
const H = 220
const L = 48
const B = 36
const T = 12

export default function LineChart({ points }) {
  const rows = Object.entries(points)
    .map(([k, v]) => ({
      k: Number(k),
      tool: v.tool_net_error_distribution?.mean,
      spend: v.spend_net_error_distribution?.mean,
    }))
    .sort((a, b) => a.k - b.k)
  if (!rows.length) return <p className="pf-dim">데이터 없음</p>
  const top = Math.max(...rows.flatMap((r) => [r.tool, r.spend]).filter((v) => v != null)) || 1
  const x = (i) => L + (i * (W - L - 12)) / Math.max(1, rows.length - 1)
  const y = (v) => T + (1 - v / top) * (H - T - B)
  const line = (key) => rows.map((r, i) => `${x(i)},${y(r[key])}`).join(' ')
  const ticks = [0, top / 2, top]

  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="지원한 공급사 수별 남은 오차" className="pf-chart">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={L} x2={W - 8} y1={y(t)} y2={y(t)} stroke="var(--pf-line)" />
          <text x={L - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--pf-dim)">
            {(t * 100).toFixed(1)}%
          </text>
        </g>
      ))}
      {rows.map((r, i) => (
        <text key={r.k} x={x(i)} y={H - B + 16} textAnchor="middle" fontSize="11" fill="var(--pf-dim)">{r.k}</text>
      ))}
      <text x={(L + W) / 2} y={H - 4} textAnchor="middle" fontSize="11" fill="var(--pf-dim)">지원한 공급사 수</text>
      <polyline fill="none" stroke="var(--pf-sky)" strokeWidth="2" points={line('spend')} />
      <polyline fill="none" stroke="var(--pf-ink)" strokeWidth="2" points={line('tool')} />
      {rows.map((r, i) => <circle key={r.k} cx={x(i)} cy={y(r.tool)} r="3" fill="var(--pf-ink)" />)}
    </svg>
  )
}
