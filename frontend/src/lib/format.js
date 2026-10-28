export const num = (value, digits = 0) => {
  if (value == null || value === '') return '—'
  return Number(value).toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

// 작은 값이 0.0으로 보이지 않도록 크기에 따라 자릿수를 늘린다
export const tonnes = (kgco2e, digits) => {
  if (kgco2e == null) return '—'
  const t = Number(kgco2e) / 1000
  return num(t, digits ?? (Math.abs(t) >= 10 ? 1 : Math.abs(t) >= 0.1 ? 2 : 3))
}
export const pct = (v, digits = 1) => (v == null ? '—' : `${(v * 100).toFixed(digits)}%`)
export const errText = (error) => error?.detail ?? '요청을 처리하지 못했습니다.'
export const asLines = (data) => (Array.isArray(data) ? data : data?.lines ?? [])

export const calcOf = (line) => {
  const c = line.calculation
  if (!c) return null
  return Array.isArray(c) ? { method: c[0], kgco2e: c[1], assumptions: c[2] ?? {} } : c
}

export const dateText = (iso) => {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return String(iso ?? '')
  return `${d.getMonth() + 1}월 ${d.getDate()}일`
}

export const timeText = (iso) => {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const h = d.getHours()
  return `${d.getMonth() + 1}월 ${d.getDate()}일 ${h < 12 ? '오전' : '오후'} ${h % 12 || 12}:${String(d.getMinutes()).padStart(2, '0')}`
}

// 파일 받기 (내보내기·빈 양식)
export const saveBlob = (blob, filename) => {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
