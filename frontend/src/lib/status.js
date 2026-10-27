export const statuses = [
  ['all', '전체'],
  ['needs_form', '형태 확인 필요'],
  ['needs_naics', '업종 확인 필요'],
  ['needs_review', '검토 대기'],
  ['reviewed', '검토 완료'],
  ['excluded_error', '제외 오류'],
]

export const labels = Object.fromEntries(statuses.slice(1))
