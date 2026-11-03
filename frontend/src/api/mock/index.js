// 예시 데이터 어댑터 (VITE_API_MOCK=1). 응답 모양은 backend/app/api 의 실제 라우트를 따른다
import { AxiosError } from 'axios'
import initialBatches from './data/batches.json'
import evaluationReport from './data/eval_report_sample.json'

let batches = structuredClone(initialBatches)
const calc = (method, kgco2e, formula, extra = {}) => ({ method, kgco2e, assumptions: { formula, complete: true, missing: [], ...extra } })
const cand = (factor_id, name, kgco2e, unit = 'kg') => ({ factor_id, name, source: 'keiti_2021', unit, kgco2e })
const mk = (id, item_name, supplier, quantity, unit, amount, status, extra = {}) => ({
  id, line_ref: String(id).padStart(4, '0'), item_name, supplier, quantity, unit, amount, currency: 'KRW', status,
  classification: { category: 'cat1', reason: '예시 분류', warnings: [] },
  candidates: [], findings: [], calculation: null, supplier_link: null, ...extra,
})

const sampleLines = () => [
  mk(1, '실리콘 웨이퍼 300mm', 'S-001', 1200, '장', 612000000, 'reviewed', { calculation: calc('supplier_specific', 1284600, '1,200 장 × 1,070.5 kgCO2e/장'), supplier_link: { supplier_data_id: 1, basis: 'part_no', kind: 'product', hybrid_blocked: null, missing_reason: null } }),
  mk(2, '텅스텐 육불화물(WF6)', 'S-002', 840, 'kg', 178400000, 'reviewed', { calculation: calc('hybrid', 402100, '공급사 Scope 1·2 120,000 + 투입 소재 282,100 = 402,100 kgCO2e', { complete: false, missing: ['기타 상류'] }), supplier_link: { supplier_data_id: 2, basis: 'company', kind: 'company', hybrid_blocked: null, missing_reason: null } }),
  mk(3, '질소 가스 (액화)', 'S-003', 96000, 'Nm³', 121600000, 'needs_review', { candidates: [cand(2, '질소', 0.1517)], calculation: calc('average_data', 688000, '96,000 Nm³ × 7.17 kgCO2e/Nm³') }),
  mk(4, '포토레지스트 KrF', 'S-004', 1150, 'L', 210200000, 'needs_review', { calculation: calc('spend_based', 951300, '210,200,000원 → USD 환산 × 업종 계수'), supplier_link: { supplier_data_id: 3, basis: 'company', kind: 'company', hybrid_blocked: ['투입 소재 자료 없음'], missing_reason: null } }),
  mk(5, '구리 도금액', 'S-004', 2600, 'L', 88400000, 'needs_review', { calculation: calc('spend_based', 215700, '88,400,000원 → USD 환산 × 업종 계수') }),
  mk(6, '연마 슬러리 (CMP)', 'S-005', 3400, 'L', 96300000, 'needs_review', { candidates: [cand(6, '슬러리', 0.052, 'L')], calculation: calc('average_data', 176400, '3,400 L × 51.9 kgCO2e/L') }),
  mk(7, '고순도 알루미늄 타깃', 'S-006', 1240, 'kg', 64700000, 'needs_form', {
    candidates: [{ ...cand(1, '알루미늄 (형태 29개)', 0.0365), needs_form: true, price_range: [8.2, 16.5], variants: [
      { factor_id: 11, factor_name: '판' }, { factor_id: 12, factor_name: '주괴' }, { factor_id: 13, factor_name: '박' }, { factor_id: 14, factor_name: '스퍼터링 타깃' }, { factor_id: 15, factor_name: '선재' }] }],
  }),
  mk(8, '석영 링', 'S-007', 60, '개', 27000000, 'reviewed', { calculation: calc('supplier_specific', 22900, '60 개 × 381.7 kgCO2e/개') }),
  mk(9, '이소프로필알코올', 'S-002', 9200, 'L', 22800000, 'needs_review', { candidates: [cand(9, '이소프로필알코올', 0.0067, 'L')], calculation: calc('average_data', 61200, '9,200 L × 6.65 kgCO2e/L') }),
  mk(10, '네온 가스', 'S-003', 1800, 'Nm³', 16500000, 'needs_review', { calculation: calc('spend_based', 48500, '16,500,000원 → USD 환산 × 업종 계수') }),
  mk(11, '황산 (EL급)', 'S-008', 18500, 'L', 42100000, 'needs_review', {
    candidates: [cand(11, '황산', 0.14)], calculation: calc('average_data', 93800, '18,500 L × 1.84 × 0.14 kgCO2e'),
    findings: [{ rule_id: 'Q07_unit_dimension', severity: 'warning', message: '구매 단위는 L, 계수 단위는 kg입니다. 밀도 1.84 kg/L로 환산했습니다.' },
      { rule_id: 'Q05_unit_price_outlier', severity: 'error', message: '같은 품목 평균 단가보다 6.2배 높습니다.' }],
  }),
  mk(12, '폴리이미드 필름', 'S-006', 154, 'm²', 15400000, 'needs_naics'),
  mk(13, '폐기 구매품', 'S-009', 1, '건', 3000000, 'excluded_error', { findings: [{ rule_id: 'Q01_missing_quantity', severity: 'error', message: '필수 수량 정보가 없어 계산에서 제외되었습니다.' }] }),
  mk(14, '시험 장비', 'S-010', 2, '개', 100, 'excluded_error', { period: '2024-01', classification: { category: 'cat2', reason: '고정자산', warnings: [] }, capital: { input: {}, pcf: null }, calculation_errors: ['취득연도와 제품 자료 또는 지출 경로를 확인하세요'] }),
  mk(15, '부품 트럭 운송', 'S-011', 1, '건', 100000, 'needs_naics', { classification: { category: 'cat4', reason: '제3자 운송', warnings: [] }, transport: { input: {}, storage: false } }),
  mk(17, '출장 항공', 'S-012', 1, '건', 80000, 'needs_naics', { classification: { category: 'cat6', reason: '출장', warnings: [] }, travel: { input: {} } }),
  mk(16, '창고 보관', 'S-011', 1, '건', 50000, 'needs_naics', { classification: { category: 'cat4', reason: '보관', warnings: [] }, transport: { input: {}, storage: true } }),
]

let linesByBatch = new Map([[1, sampleLines()]])
let confirmation = null
let supplierData = [
  { id: 1, supplier_id: 'S-001', supplier_name: '누리웨이퍼', kind: 'product', part_no: 'NW-300P', item_name: '실리콘 웨이퍼 300mm', data_year: 2024, source_file: '누리웨이퍼_제품별.xlsx', uploaded_at: '2025-09-12T00:00:00Z', linked_lines: 1 },
  { id: 2, supplier_id: 'S-002', supplier_name: '한결케미칼', kind: 'company', part_no: null, item_name: null, data_year: 2024, source_file: '한결케미칼_회사자료.csv', uploaded_at: '2025-08-30T00:00:00Z', linked_lines: 1 },
  { id: 3, supplier_id: 'S-004', supplier_name: '청람화학', kind: 'company', part_no: null, item_name: null, data_year: 2024, source_file: '청람화학_회사자료.xlsx', uploaded_at: '2025-10-20T00:00:00Z', linked_lines: 1 },
  { id: 4, supplier_id: 'S-008', supplier_name: '이음산업', kind: 'product', part_no: null, item_name: '황산 96%', data_year: 2024, source_file: '이음산업_설문응답.xlsx', uploaded_at: '2025-10-02T00:00:00Z', linked_lines: 0 },
  { id: 5, supplier_id: 'S-010', supplier_name: '합성 장비 공급사', kind: 'product', part_no: null, item_name: '시험 장비', pcf_kgco2e: 11, pcf_unit: '개', data_year: 2024, source_file: 'synthetic-device-v1.csv', uploaded_at: '2025-10-02T00:00:00Z', linked_lines: 0 },
]
const missingReasons = { 'S-005': '소재 계수 미산정' }
const transportByYear = new Map()

const ok = (data) => [200, data]
const fail = (status, detail) => [status, { detail }]
const lines = (id) => linesByBatch.get(Number(id)) || []
const findLine = (id) => [...linesByBatch.values()].flat().find((l) => l.id === Number(id))

const handlers = [
  ['get', /^\/batches$/, () => { syncBatches(); return ok(batches) }],
  ['post', /^\/batches\/upload$/, uploadBatch],
  ['post', /^\/batches\/(\d+)\/run$/, (_p, id) => ok({ batch_id: Number(id), confirmed: false })],
  ['get', /^\/batches\/(\d+)\/supplier-transport$/, (_p, id) => ok(transportRows(id))],
  ['post', /^\/batches\/(\d+)\/supplier-transport$/, (_p, id, body) => {
    const year = batches.find((b) => b.id === Number(id))?.report_year
    body.suppliers.forEach((row) => transportByYear.set(`${year}:${row.supplier_id}`, row))
    return ok({ batch_ids: [Number(id)] })
  }],
  ['get', /^\/batches\/(\d+)\/lines$/, (p, id) => ok({ confirmed: Boolean(confirmation?.confirmed), lines: lines(id).filter((l) => !p.status || l.status === p.status) })],
  ['post', /^\/lines\/(\d+)\/classification$/, setClassification],
  ['get', /^\/factors\/search$/, (p) => p.scope === 'travel' ? ok([{ id: 300, name: '항공 Long-haul Economy class', source: 'desnz', version: '2026', unit: 'passenger.km', kgco2e: 0.06926, scope: 'travel' }]) : p.scope === 'hotel' ? ok([{ id: 301, name: '숙박 Korea', source: 'desnz', version: '2026', unit: 'room.night', kgco2e: 55.8, scope: 'hotel' }]) : p.scope === 'transport' ? ok([{ id: 200, name: '트럭 (합성)', source: 'synthetic', version: 'v1', unit: 'ton.km', kgco2e: 0.192419625, scope: 'transport' }]) : ok([{ id: 100, name: '시험 장비 평균 (합성)', source: 'synthetic', version: 'v1', unit: '개', kgco2e: 7, scope: 'product' }])],
  ['post', /^\/lines\/(\d+)\/capital-input$/, saveCapital],
  ['post', /^\/lines\/(\d+)\/transport-input$/, saveTransport],
  ['post', /^\/lines\/(\d+)\/travel-input$/, saveTravel],
  ['get', /^\/lines\/(\d+)\/capital-factor-confirmation$/, () => ok(null)],
  ['get', /^\/lines\/(\d+)\/form-options$/, formOptions],
  ['post', /^\/lines\/(\d+)\/form$/, chooseForm],
  ['get', /^\/naics\/search$/, (p) => ok([['334413', '반도체 및 관련 장치 제조업'], ['325180', '기초 화학물질 제조업']].filter(([c, t]) => !p.q || c.includes(p.q) || t.includes(p.q)).map(([naics_code, title]) => ({ naics_code, title })))],
  ['post', /^\/lines\/(\d+)\/naics$/, chooseNaics],
  ['post', /^\/lines\/review-bulk$/, reviewBulk],
  ['post', /^\/lines\/(\d+)\/review$/, markReviewed],
  ['post', /^\/lines\/(\d+)\/ack$/, acknowledge],
  ['get', /^\/batches\/(\d+)\/blockers$/, blockers],
  ['post', /^\/batches\/(\d+)\/confirm$/, confirmBatch],
  ['get', /^\/batches\/(\d+)\/confirmation$/, () => ok(confirmation || { confirmed: false, changed_line_ids: [] })],
  ['get', /^\/batches\/(\d+)\/export$/, (p) => ok(p.format === 'json' ? { 공급사: [{ 공급사: 'S-004', 점수: 951.3 }, { 공급사: 'S-003', 점수: 620.4 }, { 공급사: 'S-008', 점수: 93.8 }] } : new Blob(['예시 파일'], { type: 'application/octet-stream' }))],
  ['get', /^\/supplier-data$/, () => ok(supplierData)],
  ['get', /^\/supplier-data\/unlinked$/, unlinked],
  ['get', /^\/supplier-data\/template$/, () => ok(new Blob(['예시 양식']))],
  ['post', /^\/supplier-data\/upload$/, () => ok({ added: { product: 2, company: 1, material: 4, missing_reason: 0 }, errors: [{ sheet: '자료', row: 3, reason: 'product 자료의 pcf_unit가 빠짐' }], changed_line_ids: [4], batch_ids: [1] })],
  ['post', /^\/supplier-data\/(\d+)\/link$/, linkData],
  ['get', /^\/batches\/(\d+)\/suppliers-without-data$/, withoutData],
  ['post', /^\/suppliers\/([^/]+)\/missing-reason$/, (_p, sid, body) => { missingReasons[sid] = body.reason; return ok(true) }],
  ['get', /^\/eval\/runs$/, () => ok([sampleRun()])],
  ['get', /^\/eval\/runs\/(\d+)$/, () => ok({ ...sampleRun(), report: evaluationReport })],
]

function uploadBatch(_p, body, config) {
  const file = config?.data?.get?.('file')
  const id = Math.max(0, ...batches.map((b) => b.id)) + 1
  const copied = sampleLines().map((l, i) => ({ ...l, id: id * 1000 + i + 1 }))
  linesByBatch.set(id, copied)
  batches = [{ id, category: 'cat1', report_year: Number(config.data.get('report_year')), source_name: file?.name || 'upload.csv',
    created_at: new Date().toISOString(), line_count: copied.length, status_counts: counts(copied), confirmed: false }, ...batches]
  return ok({ batch_id: id, line_count: copied.length })
}

function transportRows(id) {
  const year = batches.find((b) => b.id === Number(id))?.report_year
  return [...new Set(lines(id).map((l) => l.supplier).filter(Boolean))].map((sid) =>
    transportByYear.get(`${year}:${sid}`) ?? { supplier_id: sid, transport_party: '', cost_payer: '' })
}

function counts(list) {
  const c = { needs_form: 0, needs_naics: 0, needs_review: 0, reviewed: 0, excluded_error: 0 }
  list.forEach((l) => { c[l.status] += 1 })
  return c
}
function syncBatches() {
  batches = batches.map((b) => ({ ...b, line_count: lines(b.id).length, status_counts: counts(lines(b.id)), confirmed: b.id === 1 ? Boolean(confirmation?.confirmed) : b.confirmed }))
}

function setClassification(_p, id, body) {
  const l = findLine(id)
  if (!l) return fail(400, '행을 찾을 수 없습니다')
  if (!['cat1', 'cat2', 'cat3', 'cat4', 'cat5', 'cat6', 'cat7', 'scope12', 'undecided'].includes(body.category)) return fail(400, '허용되지 않은 카테고리입니다')
  if (!body.user?.trim() || !body.reason?.trim()) return fail(400, '수정자와 사유가 필요합니다')
  const automatic = l.classification.automatic ?? l.classification
  l.classification = { ...automatic, automatic, category: body.category, reason: `수동 수정: ${body.reason}`,
    manual: { category: body.category, reason: body.reason.trim(), modified_by: body.user.trim(), modified_at: new Date().toISOString() } }
  l.status = ['cat1','cat2'].includes(body.category) ? 'needs_review' : 'excluded_category'
  l.calculation = null
  l.findings = []
  confirmation = null
  return ok(l.classification)
}

function formOptions(_p, id) {
  const c = findLine(id)?.candidates?.[0]
  return c ? ok({ needs_form: true, options: c.variants, price_range: c.price_range }) : fail(400, '형태 후보를 찾을 수 없습니다.')
}
function chooseForm(_p, id, body) {
  const l = findLine(id)
  if (!l) return fail(404, '행을 찾을 수 없습니다.')
  if (body.free_text) { l.status = 'needs_naics'; l.candidates = [] } else {
    l.status = 'needs_review'
    l.calculation = calc('average_data', 18500, `${l.quantity} ${l.unit} × 14.9 kgCO2e/${l.unit}`)
  }
  syncBatches()
  return ok({ status: l.status })
}
function chooseNaics(_p, id, body) {
  const l = findLine(id)
  if (!l) return fail(404, '행을 찾을 수 없습니다.')
  l.status = 'needs_review'; l.naics_code = body.naics_code
  l.calculation = calc('spend_based', 120000, `${l.amount.toLocaleString()}원 → USD 환산 × 업종 계수`)
  if (l.classification?.category === 'cat2' && !l.capital?.input?.acquisition_year) l.status = 'excluded_error'
  confirmation = null
  syncBatches()
  return ok({ status: l.status })
}
function setReviewed(l, user) {
  if (l.status === 'excluded_category') throw new Error('Cat.1 밖으로 분류된 행은 검토 대상이 아닙니다')
  if (['needs_form', 'needs_naics'].includes(l.status)) throw new Error(`${l.status} 상태를 먼저 해소해야 합니다`)
  if (!user?.trim() || l.status === 'excluded_error' || !l.calculation?.assumptions?.complete) throw new Error('미계산·오류·불완전 행은 검토 완료할 수 없습니다')
  l.status = 'reviewed'; l.reviewed_by = user
}

function saveTravel(_p, id, body) {
  const l = findLine(id)
  if (l?.classification?.category !== 'cat6' || !body.user?.trim()) return fail(400, 'Cat.6 행과 확인자가 필요합니다')
  const hotel = body.kind === 'hotel'
  const activity = body.method === 'distance_based' || body.method === 'average_data' || (body.method === 'auto' && body.factor_id != null)
  if (activity && !(hotel ? body.nights > 0 && body.factor_id === 301 : body.distance_km > 0 && body.factor_id === 300)) return fail(400, '입력이 불완전합니다')
  l.travel = { input: body }
  l.calculation = !activity ? (l.naics_code ? calc('spend_based', 40000, '예시 지출 추정') : null)
    : hotel ? calc('average_data', body.nights * (body.rooms || 1) * 55.8, `${body.rooms || 1} 객실 × ${body.nights} 박 × 55.8 kgCO2e`)
      : calc('distance_based', body.distance_km * (body.persons || 1) * (body.rf ? 0.11704 : 0.06926), `${body.distance_km} km × ${body.persons || 1} 인 × 계수`)
  l.status = l.calculation ? 'needs_review' : 'needs_naics'
  confirmation = null
  return ok({ changed_line_ids: [l.id] })
}

function saveTransport(_p, id, body) {
  const l = findLine(id)
  if (l?.classification?.category !== 'cat4' || !body.user?.trim()) return fail(400, 'Cat.4 행과 확인자가 필요합니다')
  if (!['auto', 'distance_based', 'spend_based'].includes(body.method)) return fail(400, '연료 기반·하이브리드·공급사 특정은 미지원입니다')
  const distance = body.method === 'distance_based' || (body.method === 'auto' && body.factor_id != null)
  if (distance && l.transport.storage) return fail(400, '보관 행은 지출 기반만 지원합니다')
  if (distance && !(body.mass_t > 0 && body.distance_km > 0 && body.factor_id === 200)) return fail(400, '질량·거리는 양수, 계수는 t·km 운송 계수여야 합니다')
  l.transport = { ...l.transport, input: body }
  l.calculation = distance ? calc('distance_based', body.mass_t * body.distance_km * 0.192419625, `${body.mass_t} t × ${body.distance_km} km × 0.192419625 kgCO2e/t·km`)
    : l.naics_code ? calc('spend_based', 120000, '예시 지출 추정') : null
  l.status = l.calculation ? 'needs_review' : 'needs_naics'
  confirmation = null
  return ok({ changed_line_ids: [l.id] })
}
function saveCapital(_p, id, body) {
  const l = findLine(id)
  const batch = batches.find(b => lines(b.id).includes(l))
  if (l?.classification?.category !== 'cat2' || !body.user?.trim()) return fail(400, 'Cat.2 행과 확인자가 필요합니다')
  if (body.acquisition_year !== batch.report_year || (!String(l.period ?? '').startsWith(String(batch.report_year)) && !body.period_reason?.trim())) return fail(400, '취득연도·기간 확인 사유가 필요합니다')
  if (!['auto','spend_based','average_data','supplier_specific'].includes(body.method)) return fail(400, 'Cat.2 hybrid 미지원')
  if (body.method === 'supplier_specific' && !l.capital?.pcf) return fail(400, '연결된 제품 PCF가 필요합니다')
  if (body.method === 'supplier_specific' && l.capital.pcf.unit !== l.unit) return fail(400, '제품 PCF 단위가 다릅니다')
  if (['average_data','supplier_specific'].includes(body.method) && (body.boundary !== 'cradle_to_gate' || !body.source?.trim())) return fail(400, '제품 생산단계 경계·출처 확인 필요')
  if (body.method === 'average_data' && (body.factor_id !== 100 || l.unit !== '개')) return fail(400, '계수 또는 단위가 다릅니다')
  l.capital = { ...l.capital, input: body }
  l.calculation_errors = []
  l.calculation = body.method === 'supplier_specific' ? calc('supplier_specific', l.quantity * l.capital.pcf.kgco2e, '구매량 × 합성 제품 PCF')
    : body.method === 'average_data' ? calc('average_data', l.quantity * 7, `${l.quantity} 개 × 7 kgCO2e/개 (합성)`)
    : l.naics_code ? calc('spend_based', 120000, '예시 지출 추정') : null
  l.status = l.calculation ? 'needs_review' : 'needs_naics'
  confirmation = null
  return ok({ changed_line_ids: [l.id] })
}
function markReviewed(_p, id, body) {
  const l = findLine(id)
  if (!l) return fail(400, `구매 행을 찾을 수 없습니다: ${id}`)
  try { setReviewed(l, body.user) } catch (e) { return fail(400, e.message) }
  syncBatches()
  return ok('reviewed')
}
function reviewBulk(_p, body) {
  const reviewed = [], skipped = []
  body.line_ids.forEach((id) => {
    const l = findLine(id)
    try { if (!l) throw new Error(`구매 행을 찾을 수 없습니다: ${id}`); setReviewed(l, body.user); reviewed.push(id) } catch (e) { skipped.push({ line_id: id, reason: e.message }) }
  })
  syncBatches()
  return ok({ reviewed, skipped })
}
function acknowledge(_p, id, body) {
  const l = findLine(id)
  if (!l) return fail(404, '행을 찾을 수 없습니다.')
  if (!body.reason?.trim()) return fail(400, '예외 승인 사유가 필요합니다.')
  l.acknowledged = true
  l.findings = l.findings.filter((f) => f.rule_id !== body.rule_id)
  return ok(true)
}
function blockers(_p, id) {
  const list = lines(id)
  const c = counts(list)
  const notices = { undecided: list.filter((l) => l.classification?.category === 'undecided').length,
    cost_payer_missing: list.filter((l) => l.classification?.warnings?.includes('운송비 부담자 정보 필요')).length }
  return ok({ notices, counts: c, unresolved_errors: list.filter((l) => !l.acknowledged).flatMap((l) => l.findings.filter((f) => f.severity === 'error').map((f) => ({ line_id: l.id, rule_id: f.rule_id }))) })
}
function confirmBatch(_p, id, body) {
  const b = blockers(null, id)[1]
  if (Object.entries(b.counts).some(([k, n]) => !['reviewed', 'excluded_category'].includes(k) && n > 0) || b.unresolved_errors.length) return fail(409, '확정 차단 항목이 남아 있습니다.')
  confirmation = { confirmed: true, user: body.user, changed_line_ids: [] }
  syncBatches()
  return ok({ confirmed: true })
}
function unlinked() {
  return ok(supplierData.filter((d) => d.linked_lines === 0).map((d) => ({ id: d.id, supplier_id: d.supplier_id, kind: d.kind, part_no: d.part_no, item_name: d.item_name,
    reason: d.item_name ? `품목명 '${d.item_name}'이 구매 품목명과 다름` : '협력사 번호가 구매 내역에 없음' })))
}
function linkData(_p, id, body) {
  const d = supplierData.find((x) => x.id === Number(id))
  if (!d) return fail(400, '공급사 자료를 찾을 수 없습니다')
  d.linked_lines += body.line_ids.length
  body.line_ids.forEach((lid) => { const l = findLine(lid); if (l) {
    l.supplier_link = { supplier_data_id: d.id, basis: 'manual', kind: d.kind, hybrid_blocked: null, missing_reason: null }
    if (l.classification?.category === 'cat2') {
      l.capital = { input: {}, pcf: d.pcf_kgco2e != null ? { kgco2e: d.pcf_kgco2e, unit: d.pcf_unit, supplier_data_id: d.id } : null }
      l.calculation = null; l.status = 'needs_review'
    }
  } })
  confirmation = null
  return ok({ linked: body.line_ids })
}
function withoutData(_p, id) {
  const bySupplier = new Map()
  lines(id).forEach((l) => {
    const link = l.supplier_link
    if (link && (link.kind !== 'company' || !link.hybrid_blocked)) return
    const g = bySupplier.get(l.supplier) ?? { supplier_id: l.supplier, status: link ? 'blocked' : 'none', blocked_reasons: [], line_count: 0, amount_sum: 0, currency: l.currency, missing_reason: missingReasons[l.supplier] ?? null }
    g.line_count += 1; g.amount_sum += l.amount; g.blocked_reasons.push(...(link?.hybrid_blocked ?? []))
    bySupplier.set(l.supplier, g)
  })
  return ok([...bySupplier.values()].map((g) => ({ ...g, blocked_reasons: [...new Set(g.blocked_reasons)], missing_reason: missingReasons[g.supplier_id] ?? null })).sort((a, b) => b.amount_sum - a.amount_sum))
}
function sampleRun() {
  return { id: 1, created_at: '2026-10-27', label: '첫 평가', seeds: [1, 2, 3], b1_seeds: [1], basis: '합성 데이터 기준', summary: {} }
}

export default async function mockAdapter(config) {
  const method = config.method
  const path = config.url.split('?')[0]
  await new Promise((resolve) => setTimeout(resolve, 150))
  let status = 404
  let data = { detail: '예시 데이터에 없는 경로입니다.' }
  for (const [m, pattern, handler] of handlers) {
    const found = method === m && path.match(pattern)
    if (!found) continue
    const args = found.slice(1).map(decodeURIComponent)
    const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
    ;[status, data] = await handler(config.params ?? {}, ...args, body, config)
    break
  }
  syncBatches()
  const response = { data, status, statusText: String(status), headers: {}, config, request: {} }
  if (status >= 400) throw new AxiosError(`Request failed with status code ${status}`, String(status), config, null, response)
  return response
}
