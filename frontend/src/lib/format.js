export const kg = (value) => {
  if (value == null) return '—'
  return Number(value).toLocaleString('ko-KR', { maximumFractionDigits: 2 })
}

export const tonnes = (value) => {
  if (value == null) return '—'
  return (Number(value) / 1000).toLocaleString('ko-KR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

export const errText = (error) => error?.detail ?? '요청을 처리하지 못했습니다.'

export const asLines = (data) => {
  if (Array.isArray(data)) return data
  return data?.lines ?? []
}

export const calcOf = (line) => {
  if (!Array.isArray(line.calculation)) return line.calculation
  return {
    method: line.calculation[0],
    kgco2e: line.calculation[1],
    assumptions: line.calculation[2],
  }
}
