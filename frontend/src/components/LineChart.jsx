export default function LineChart({ name, points }) {
  const xAt = (index) => 45 + index * (420 / Math.max(1, points.length - 1))
  const yAt = (value) => 150 - value * 900
  const toolPath = points
    .map((point, index) => `${xAt(index)},${yAt(point.tool.net_error_rate)}`)
    .join(' ')
  const spendPath = points
    .map((point, index) => `${xAt(index)},${yAt(point.spend_baseline.net_error_rate)}`)
    .join(' ')

  return (
    <div>
      <h3>{name === 'a' ? '시나리오 가' : '시나리오 나'}</h3>
      <svg viewBox="0 0 500 190" role="img" aria-label={`${name} k별 순오차율 비교`}>
        <line x1="40" y1="160" x2="480" y2="160" stroke="currentColor" />
        {points.map((point, index) => (
          <g key={point.k}>
            <circle cx={xAt(index)} cy={yAt(point.tool.net_error_rate)} r="3" fill="#1F5BD8" />
            <circle
              cx={xAt(index)}
              cy={yAt(point.spend_baseline.net_error_rate)}
              r="3"
              fill="#B45309"
            />
            <text x={xAt(index)} y="178" textAnchor="middle">{point.k}</text>
          </g>
        ))}
        <polyline fill="none" stroke="#1F5BD8" strokeWidth="2" points={toolPath} />
        <polyline fill="none" stroke="#B45309" strokeWidth="2" points={spendPath} />
      </svg>
      <small>파랑: tool 순 · 주황: 구매액 순 · n={points.length || '—'}</small>
    </div>
  )
}
