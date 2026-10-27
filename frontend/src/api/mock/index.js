// 출처: LCI-Match Frontend/src/api/mock/index.js (커밋 aa77e7a)의 어댑터 모양. 경로 처리기는 T-13에서 채운다
import { AxiosError } from 'axios'
import initialBatches from './data/batches.json'
import evaluationReport from './data/eval_report_sample.json'

// [메서드, 경로 패턴(baseURL '/api' 제외), 처리기(쿼리 params, ...경로 인자, 요청 본문) → [status, body] (Promise도 가능)]
let batches = structuredClone(initialBatches)
const linesByBatch = new Map([[1, [
  { id: 42, line_ref: '0042', item_name: '알루미늄 소재 (규격 미기재)', supplier: 'S-014', quantity: 1200, unit: 'kg', status: 'needs_form', candidates: [{ factor_id: 1, name: '알루미늄 (형태 31개)', source: 'keiti_2021', unit: 'kg', kgco2e: 0.0365, needs_form: true, price_range: [0.0365, 40.6], variants: [{ factor_id: 11, factor_name: '알루미늄 판' }, { factor_id: 12, factor_name: '알루미늄 주괴' }, { factor_id: 13, factor_name: '알루미늄 박' }] }], findings: [], calculation: null },
  { id: 108, line_ref: '0108', item_name: 'C2F6 가스 47L', supplier: 'S-031', quantity: 12, unit: '병', status: 'needs_naics', candidates: [], findings: [], calculation: null },
  { id: 215, line_ref: '0215', item_name: '고순도 질소가스 N2 99.999%', supplier: 'S-007', quantity: 3400, unit: 'kg', status: 'needs_review', candidates: [{ factor_id: 2, name: '질소', source: 'keiti_2021', unit: 'kg', kgco2e: 0.1517 }], findings: [{ rule_id: 'Q03_duplicate_line', severity: 'error', message: '중복 행 의심: 0214와 품목·수량·공급사가 같음' }], calculation: { method: 'average_data', kgco2e: 515.78, assumptions: { formula: '3,400 kg × 0.1517 kgCO2e/kg', factor_source: 'keiti_2021' } } },
  { id: 301, line_ref: '0301', item_name: '산소 O2 산업용', supplier: 'S-007', quantity: 900, unit: 'kg', status: 'reviewed', candidates: [{ factor_id: 3, name: '산소', source: 'keiti_2021', unit: 'kg', kgco2e: 0.126 }], findings: [], calculation: { method: 'average_data', kgco2e: 113.4, assumptions: { formula: '900 kg × 0.126 kgCO2e/kg' } } },
  { id: 330, line_ref: '0330', item_name: '수소가스', supplier: 'S-019', quantity: 50, unit: 'kg', status: 'needs_review', candidates: [{ factor_id: 4, name: '수소', source: 'keiti_2021', unit: 'kg', kgco2e: 0.709 }], findings: [{ rule_id: 'Q05_unit_mass_swap', severity: 'warning', message: '수량 단위와 계수 기준 단위를 확인하세요.' }], calculation: { method: 'average_data', kgco2e: 35.45, assumptions: { formula: '50 kg × 0.709 kgCO2e/kg' } } },
  { id: 411, line_ref: '0411', item_name: '니켈 원재료', supplier: 'S-023', quantity: 20, unit: 'kg', status: 'reviewed', candidates: [{ factor_id: 5, name: '니켈', source: 'keiti_2021', unit: 'kg', kgco2e: 27.8361 }], findings: [], calculation: { method: 'average_data', kgco2e: 556.722, assumptions: { formula: '20 kg × 27.8361 kgCO2e/kg' } } },
  { id: 509, line_ref: '0509', item_name: '폐기 구매품', supplier: 'S-044', quantity: 1, unit: '건', status: 'excluded_error', candidates: [], findings: [{ rule_id: 'Q01_missing_quantity', severity: 'error', message: '필수 수량 정보가 없어 제외된 행입니다.' }], calculation: null },
]]])
let confirmation = null
const handlers = [
  ['get', /^\/batches$/, async () => [200, batches]],
  ['post', /^\/batches\/upload$/, async (_p, body, config) => { const file = config?.data?.get?.('file'); const id = Math.max(0, ...batches.map((b) => b.id)) + 1; const copied = structuredClone(linesByBatch.get(1)).map((l, i) => ({ ...l, id: id * 1000 + i + 1 })); linesByBatch.set(id, copied); batches = [{ id, category: 'cat1', report_year: Number(config.data.get('report_year')), source_name: file?.name || 'upload.csv', created_at: new Date().toISOString(), line_count: copied.length, status_counts: {}, confirmed: false }, ...batches]; return [200, { batch_id: id, line_count: copied.length }] }],
  ['post', /^\/batches\/(\d+)\/run$/, async (_p, id) => [200, { batch_id: Number(id), confirmed: false }]],
  ['get', /^\/batches\/(\d+)\/lines$/, async (params, id) => { const lines = linesByBatch.get(Number(id)) || []; const status = params.status; return [200, { confirmed: Boolean(confirmation?.confirmed), lines: lines.filter((l) => !status || l.status === status) }] }],
  ['get', /^\/lines\/(\d+)\/form-options$/, async (_p, id) => { const l = [...linesByBatch.values()].flat().find((x) => x.id === Number(id)); return l?.candidates?.[0] ? [200, { needs_form: true, options: l.candidates[0].variants, price_range: l.candidates[0].price_range }] : [400, { detail: '형태 후보를 찾을 수 없습니다.' }] }],
  ['post', /^\/lines\/(\d+)\/form$/, async (_p, id, body) => { const l = [...linesByBatch.values()].flat().find((x) => x.id === Number(id)); if (!l) return [404, { detail: '행을 찾을 수 없습니다.' }]; if (body.free_text) { l.form_text = body.free_text; l.status = 'needs_naics'; l.candidates = [] } else { l.selected_factor_id = body.factor_id; l.status = 'needs_review' }; return [200, { status: l.status }] }],
  ['get', /^\/naics\/search$/, async (params) => [200, ['334413', '325180'].filter((c) => !params.q || c.includes(params.q) || '반도체 화학제품'.includes(params.q)).map((naics_code, i) => ({ naics_code, title: i ? '기초 화학물질 제조업' : '반도체 및 관련 장치 제조업' }))]],
  ['post', /^\/lines\/(\d+)\/naics$/, async (_p, id, body) => { const l = [...linesByBatch.values()].flat().find((x) => x.id === Number(id)); if (!l) return [404, { detail: '행을 찾을 수 없습니다.' }]; l.naics_code = body.naics_code; l.status = 'needs_review'; return [200, { status: l.status }] }],
  ['post', /^\/lines\/(\d+)\/supplier-input$/, async (_p, id, body) => { const l = [...linesByBatch.values()].flat().find((x) => x.id === Number(id)); if (!l) return [404, { detail: '행을 찾을 수 없습니다.' }]; l.supplier_input = body; return [200, { saved: true }] }],
  ['post', /^\/lines\/(\d+)\/review$/, async (_p, id, body) => { const l = [...linesByBatch.values()].flat().find((x) => x.id === Number(id)); if (!l || ['needs_form', 'needs_naics'].includes(l.status)) return [400, { detail: '형태·업종을 먼저 선택하세요.' }]; l.status = 'reviewed'; l.reviewed_by = body.user; return [200, { status: l.status }] }],
  ['post', /^\/lines\/(\d+)\/ack$/, async (_p, id, body) => { const l = [...linesByBatch.values()].flat().find((x) => x.id === Number(id)); if (!body.reason?.trim()) return [400, { detail: '예외 승인 사유가 필요합니다.' }]; l.acknowledged = { ...body }; l.findings = l.findings.filter((f) => f.rule_id !== body.rule_id); return [200, { acknowledged: true }] }],
  ['get', /^\/batches\/(\d+)\/blockers$/, async (_p, id) => { const lines = linesByBatch.get(Number(id)) || []; const counts = Object.fromEntries(['needs_form', 'needs_naics', 'needs_review', 'excluded_error'].map((s) => [s, lines.filter((l) => l.status === s).length])); const unresolved_errors = lines.flatMap((l) => l.findings.filter((f) => f.severity === 'error' && !l.acknowledged).map((f) => ({ line_id: l.id, rule_id: f.rule_id }))); return [200, { counts, unresolved_errors }] }],
  ['post', /^\/batches\/(\d+)\/confirm$/, async (_p, id, body) => { const lines = linesByBatch.get(Number(id)) || []; if (lines.some((l) => !['reviewed'].includes(l.status)) || lines.some((l) => l.findings.some((f) => f.severity === 'error') && !l.acknowledged)) return [409, { detail: '확정 차단 항목이 남아 있습니다.' }]; confirmation = { confirmed: true, user: body.user, changed_line_ids: [] }; batches = batches.map((b) => b.id === Number(id) ? { ...b, confirmed: true } : b); return [200, { confirmed: true }] }],
  ['get', /^\/batches\/(\d+)\/confirmation$/, async () => [200, confirmation || { confirmed: false, changed_line_ids: [] }]],
  ['get', /^\/eval\/runs$/, async () => [200, [{ id: 1, created_at: '2026-10-27', label: '실측 seed 1~3', seeds: [1, 2, 3], b1_seeds: [1], basis: '합성 데이터 기준', summary: {} }]]],
  ['get', /^\/eval\/runs\/(\d+)$/, async () => [200, { id: 1, created_at: '2026-10-27', label: '실측 seed 1~3', seeds: [1, 2, 3], b1_seeds: [1], basis: '합성 데이터 기준', report: evaluationReport }]],
]

export default async function mockAdapter(config) {
  const method = config.method
  const path = config.url.split('?')[0]
  await new Promise((resolve) => setTimeout(resolve, 200))
  let status = 404
  let data = { detail: '예시 데이터에 없는 경로입니다.' }
  for (const [m, pattern, handler] of handlers) {
    const found = method === m && path.match(pattern)
    if (!found) continue
    const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
    ;[status, data] = await handler(config.params ?? {}, ...found.slice(1).map(decodeURIComponent), body, config)
    break
  }
  const response = { data, status, statusText: String(status), headers: {}, config, request: {} }
  if (status >= 400) throw new AxiosError(`Request failed with status code ${status}`, String(status), config, null, response)
  return response
}
