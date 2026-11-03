// 화면에 보이는 말. 내부 코드(규칙 ID, 방법 이름, 영문 키)를 그대로 화면에 쓰지 않는다
export const RULES = {
  Q01_missing_quantity: '수량이 비어 있음',
  Q02_period_out_of_year: '보고 연도 밖의 거래',
  Q03_duplicate_line: '중복 입력 의심',
  Q04_supplier_name_variant: '협력사 이름 표기 차이',
  Q05_unit_price_outlier: '단가가 비정상(단위·통화 확인)',
  Q06_factor_scope_not_product: '제품이 아닌 공정 배출계수',
  Q07_unit_dimension: '단위가 계수와 맞지 않음',
  Q08_factor_source_mixed: '같은 품목에 다른 출처 계수',
}

// 평가 데이터에 일부러 넣은 입력 오류 종류
export const ERRORS = {
  missing_quantity: '수량 누락',
  period_out_of_year: '보고 연도 밖 거래',
  duplicate_line: '중복 입력',
  supplier_name_variant: '협력사 이름 표기 차이',
  unit_mass_swap: '수량 단위 오기(kg↔t)',
  currency_mix: '통화 혼입(원↔달러)',
}

// 계산 방법 4종. level은 자료 구체성의 화면 순서이며 실제 정확도 등급이 아니다.
export const METHODS = {
  supplier_specific: { label: '협력사 제품 자료', long: '협력사 제품 자료', level: 4, color: 'var(--primary)' },
  hybrid: { label: '협력사 회사 자료', long: '협력사 회사 자료', level: 3, color: 'var(--muted)' },
  distance_based: { label: '거리 기반', long: '거리 기반 추정', level: 2, color: 'var(--subtle)' },
  average_data: { label: '평균 계수', long: '품목 평균 계수', level: 2, color: 'var(--subtle)' },
  spend_based: { label: '구매액 추정', long: '구매액 추정', level: 1, color: 'var(--border-strong)' },
}
export const METHOD_ORDER = ['supplier_specific', 'hybrid', 'average_data', 'distance_based', 'spend_based']

export const STATUS = {
  excluded_category: { label: '다른 카테고리 · 계산 대상 아님', tone: 'neu' },
  needs_form: { label: '확인 필요 · 형태', tone: 'warn' },
  needs_naics: { label: '확인 필요 · 업종', tone: 'warn' },
  needs_review: { label: '검토 대기', tone: 'neu' },
  reviewed: { label: '검토 완료', tone: 'ok' },
  excluded_error: { label: '계산 제외', tone: 'dan' },
}

export const SEVERITY = { error: '오류', warning: '주의', info: '참고' }
export const CATEGORIES = { cat1: 'Cat.1 구매', cat2: 'Cat.2 자본재', cat3: 'Cat.3 연료·에너지 상류', cat4: 'Cat.4 운송·보관',
  cat5: 'Cat.5 폐기물', cat6: 'Cat.6 출장', cat7: 'Cat.7 통근', scope12: 'Scope 1·2', undecided: '판단 불가' }

export const MATERIALS = {
  aluminum: '알루미늄',
  ammonia: '암모니아',
  argon: '아르곤',
  chlorine: '염소',
  hdpe: '고밀도 폴리에틸렌',
  hydrogen: '수소',
  nickel: '니켈',
  nitrogen: '질소',
  oxygen: '산소',
  stainless: '스테인리스',
}

export const SOURCES = {
  keiti_2021: '환경성적표지 평가계수',
  kr_lci: '국가 LCI DB',
  desnz: '영국 DESNZ 환산계수',
}

export const BASIS = { part_no: '품번 일치', item_name: '품목명 일치', company: '회사 단위', manual: '직접 연결' }
export const PACKAGES = [
  { key: 'report', label: '공시용', note: '공시 자료에 넣는 배출량 요약' },
  { key: 'verifier', label: '검증기관용', note: '계산 근거와 예외 승인 사유 포함' },
  { key: 'next', label: '협력사 요청용', note: '자료를 받을 협력사와 요청 칸' },
]

export const term = (table, key) => table[key] ?? key
