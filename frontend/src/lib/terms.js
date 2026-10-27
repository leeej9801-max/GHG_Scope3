// 화면에 보이는 말. 내부 코드(규칙 ID, 방법 이름, 영문 키)를 그대로 화면에 쓰지 않는다
export const RULES = {
  Q01_missing_quantity: '수량이 비어 있음',
  Q02_period_out_of_year: '보고 연도 밖의 거래',
  Q03_duplicate_line: '중복 입력 의심',
  Q04_supplier_name_variant: '공급사 이름 표기 차이',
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
  supplier_name_variant: '공급사 이름 표기 차이',
  unit_mass_swap: '수량 단위 오기(kg↔t)',
  currency_mix: '통화 혼입(원↔달러)',
}

export const METHODS = {
  supplier_specific: '공급사 제품 데이터',
  hybrid: '공급사 공정 데이터 + 평균 계수',
  average_data: '수량 × 평균 배출계수',
  spend_based: '구매 금액 × 업종 배출계수',
}

export const SEVERITY = { error: '오류', warning: '주의', info: '참고' }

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
}

export const term = (table, key) => table[key] ?? key
