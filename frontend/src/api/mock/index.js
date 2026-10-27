// Mock adapter follows the LCI-Match response shape from commit aa77e7a.
import { AxiosError } from 'axios'
import initialBatches from './data/batches.json'
import evaluationReport from './data/eval_report_sample.json'

let batches = structuredClone(initialBatches)
const sampleLines = [
  {
    id: 42,
    line_ref: '0042',
    item_name: '알루미늄 소재 (규격 미기재)',
    supplier: 'S-014',
    quantity: 1200,
    unit: 'kg',
    status: 'needs_form',
    candidates: [{
      factor_id: 1,
      name: '알루미늄 (형태 31개)',
      source: 'keiti_2021',
      unit: 'kg',
      kgco2e: 0.0365,
      needs_form: true,
      price_range: [0.0365, 40.6],
      variants: [
        { factor_id: 11, factor_name: '알루미늄 판' },
        { factor_id: 12, factor_name: '알루미늄 주괴' },
        { factor_id: 13, factor_name: '알루미늄 박' },
      ],
    }],
    findings: [],
    calculation: null,
  },
  {
    id: 108,
    line_ref: '0108',
    item_name: 'C2F6 가스 47L',
    supplier: 'S-031',
    quantity: 12,
    unit: '병',
    status: 'needs_naics',
    candidates: [],
    findings: [],
    calculation: null,
  },
  {
    id: 215,
    line_ref: '0215',
    item_name: '고순도 질소가스 N2 99.999%',
    supplier: 'S-007',
    quantity: 3400,
    unit: 'kg',
    status: 'needs_review',
    candidates: [{
      factor_id: 2,
      name: '질소',
      source: 'keiti_2021',
      unit: 'kg',
      kgco2e: 0.1517,
    }],
    findings: [{
      rule_id: 'Q03_duplicate_line',
      severity: 'error',
      message: '중복 행 의심: 0214와 품목·수량·공급사가 같음',
    }],
    calculation: {
      method: 'average_data',
      kgco2e: 515.78,
      assumptions: {
        formula: '3,400 kg × 0.1517 kgCO2e/kg',
        factor_source: 'keiti_2021',
      },
    },
  },
  {
    id: 301,
    line_ref: '0301',
    item_name: '산소 O2 산업용',
    supplier: 'S-007',
    quantity: 900,
    unit: 'kg',
    status: 'reviewed',
    candidates: [{
      factor_id: 3,
      name: '산소',
      source: 'keiti_2021',
      unit: 'kg',
      kgco2e: 0.126,
    }],
    findings: [],
    calculation: {
      method: 'average_data',
      kgco2e: 113.4,
      assumptions: { formula: '900 kg × 0.126 kgCO2e/kg' },
    },
  },
  {
    id: 330,
    line_ref: '0330',
    item_name: '수소가스',
    supplier: 'S-019',
    quantity: 50,
    unit: 'kg',
    status: 'needs_review',
    candidates: [{
      factor_id: 4,
      name: '수소',
      source: 'keiti_2021',
      unit: 'kg',
      kgco2e: 0.709,
    }],
    findings: [{
      rule_id: 'Q05_unit_mass_swap',
      severity: 'warning',
      message: '수량 단위와 계수 기준 단위를 확인하세요.',
    }],
    calculation: {
      method: 'average_data',
      kgco2e: 35.45,
      assumptions: { formula: '50 kg × 0.709 kgCO2e/kg' },
    },
  },
  {
    id: 411,
    line_ref: '0411',
    item_name: '니켈 원재료',
    supplier: 'S-023',
    quantity: 20,
    unit: 'kg',
    status: 'reviewed',
    candidates: [{
      factor_id: 5,
      name: '니켈',
      source: 'keiti_2021',
      unit: 'kg',
      kgco2e: 27.8361,
    }],
    findings: [],
    calculation: {
      method: 'average_data',
      kgco2e: 556.722,
      assumptions: { formula: '20 kg × 27.8361 kgCO2e/kg' },
    },
  },
  {
    id: 509,
    line_ref: '0509',
    item_name: '폐기 구매품',
    supplier: 'S-044',
    quantity: 1,
    unit: '건',
    status: 'excluded_error',
    candidates: [],
    findings: [{
      rule_id: 'Q01_missing_quantity',
      severity: 'error',
      message: '필수 수량 정보가 없어 제외된 행입니다.',
    }],
    calculation: null,
  },
]

const linesByBatch = new Map([[1, sampleLines]])
let confirmation = null
const handlers = [
  ['get', /^\/batches$/, listBatches],
  ['post', /^\/batches\/upload$/, uploadBatch],
  ['post', /^\/batches\/(\d+)\/run$/, runBatch],
  ['get', /^\/batches\/(\d+)\/lines$/, listLines],
  ['get', /^\/lines\/(\d+)\/form-options$/, formOptions],
  ['post', /^\/lines\/(\d+)\/form$/, chooseForm],
  ['get', /^\/naics\/search$/, searchNaics],
  ['post', /^\/lines\/(\d+)\/naics$/, chooseNaics],
  ['post', /^\/lines\/(\d+)\/supplier-input$/, saveSupplier],
  ['post', /^\/lines\/(\d+)\/review$/, markReviewed],
  ['post', /^\/lines\/(\d+)\/ack$/, acknowledge],
  ['get', /^\/batches\/(\d+)\/blockers$/, getBlockers],
  ['post', /^\/batches\/(\d+)\/confirm$/, confirmBatch],
  ['get', /^\/batches\/(\d+)\/confirmation$/, getConfirmation],
  ['get', /^\/eval\/runs$/, listRuns],
  ['get', /^\/eval\/runs\/(\d+)$/, getRun],
]

async function listBatches() {
  return [200, batches]
}

async function uploadBatch(_params, body, config) {
  const file = config?.data?.get?.('file')
  const id = Math.max(0, ...batches.map((batch) => batch.id)) + 1
  const copied = structuredClone(sampleLines).map((line, index) => ({
    ...line,
    id: id * 1000 + index + 1,
  }))
  linesByBatch.set(id, copied)
  const batch = makeBatch(id, file, config.data.get('report_year'))
  batches = [batch, ...batches]
  return [200, { batch_id: id, line_count: copied.length }]
}

function makeBatch(id, file, reportYear) {
  return {
    id,
    category: 'cat1',
    report_year: Number(reportYear),
    source_name: file?.name || 'upload.csv',
    created_at: new Date().toISOString(),
    line_count: sampleLines.length,
    status_counts: {},
    confirmed: false,
  }
}

async function runBatch(_params, id) {
  return [200, { batch_id: Number(id), confirmed: false }]
}

async function listLines(params, id) {
  const lines = linesByBatch.get(Number(id)) || []
  const result = lines.filter((line) => !params.status || line.status === params.status)
  return [200, { confirmed: Boolean(confirmation?.confirmed), lines: result }]
}

async function formOptions(_params, id) {
  const line = findLine(id)
  const candidate = line?.candidates?.[0]
  if (!candidate) return [400, { detail: '형태 후보를 찾을 수 없습니다.' }]
  return [200, {
    needs_form: true,
    options: candidate.variants,
    price_range: candidate.price_range,
  }]
}

async function chooseForm(_params, id, body) {
  const line = findLine(id)
  if (!line) return missingLine()
  if (body.free_text) {
    line.form_text = body.free_text
    line.status = 'needs_naics'
    line.candidates = []
  } else {
    line.selected_factor_id = body.factor_id
    line.status = 'needs_review'
  }
  return [200, { status: line.status }]
}

async function searchNaics(params) {
  const codes = ['334413', '325180']
  const matches = codes.filter((code) => (
    !params.q || code.includes(params.q) || '반도체 화학제품'.includes(params.q)
  ))
  const results = matches.map((naics_code, index) => ({
    naics_code,
    title: index ? '기초 화학물질 제조업' : '반도체 및 관련 장치 제조업',
  }))
  return [200, results]
}

async function chooseNaics(_params, id, body) {
  const line = findLine(id)
  if (!line) return missingLine()
  line.naics_code = body.naics_code
  line.status = 'needs_review'
  return [200, { status: line.status }]
}

async function saveSupplier(_params, id, body) {
  const line = findLine(id)
  if (!line) return missingLine()
  line.supplier_input = body
  return [200, { saved: true }]
}

async function markReviewed(_params, id, body) {
  const line = findLine(id)
  if (!line || ['needs_form', 'needs_naics'].includes(line.status)) {
    return [400, { detail: '형태·업종을 먼저 선택하세요.' }]
  }
  line.status = 'reviewed'
  line.reviewed_by = body.user
  return [200, { status: line.status }]
}

async function acknowledge(_params, id, body) {
  const line = findLine(id)
  if (!line) return missingLine()
  if (!body.reason?.trim()) return [400, { detail: '예외 승인 사유가 필요합니다.' }]
  line.acknowledged = { ...body }
  line.findings = line.findings.filter((finding) => finding.rule_id !== body.rule_id)
  return [200, { acknowledged: true }]
}

async function getBlockers(_params, id) {
  const lines = linesByBatch.get(Number(id)) || []
  const counts = Object.fromEntries(
    ['needs_form', 'needs_naics', 'needs_review', 'excluded_error'].map((status) => [
      status,
      lines.filter((line) => line.status === status).length,
    ]),
  )
  const unresolvedErrors = lines.flatMap((line) => unresolvedFindings(line))
  return [200, { counts, unresolved_errors: unresolvedErrors }]
}

function unresolvedFindings(line) {
  return line.findings
    .filter((finding) => finding.severity === 'error' && !line.acknowledged)
    .map((finding) => ({ line_id: line.id, rule_id: finding.rule_id }))
}

async function confirmBatch(_params, id, body) {
  const lines = linesByBatch.get(Number(id)) || []
  if (hasBlockers(lines)) return [409, { detail: '확정 차단 항목이 남아 있습니다.' }]
  confirmation = { confirmed: true, user: body.user, changed_line_ids: [] }
  batches = batches.map((batch) => (
    batch.id === Number(id) ? { ...batch, confirmed: true } : batch
  ))
  return [200, { confirmed: true }]
}

function hasBlockers(lines) {
  const unfinished = lines.some((line) => line.status !== 'reviewed')
  const unresolved = lines.some((line) => line.findings.some(
    (finding) => finding.severity === 'error' && !line.acknowledged,
  ))
  return unfinished || unresolved
}

async function getConfirmation() {
  return [200, confirmation || { confirmed: false, changed_line_ids: [] }]
}

async function listRuns() {
  return [200, [sampleRun()]]
}

async function getRun() {
  return [200, { ...sampleRun(), report: evaluationReport }]
}

function sampleRun() {
  return {
    id: 1,
    created_at: '2026-10-27',
    label: '실측 seed 1~3',
    seeds: [1, 2, 3],
    b1_seeds: [1],
    basis: '합성 데이터 기준',
    summary: {},
  }
}

function findLine(id) {
  return [...linesByBatch.values()].flat().find((line) => line.id === Number(id))
}

function missingLine() {
  return [404, { detail: '행을 찾을 수 없습니다.' }]
}

export default async function mockAdapter(config) {
  const method = config.method
  const path = config.url.split('?')[0]
  await new Promise((resolve) => setTimeout(resolve, 200))
  let status = 404
  let data = { detail: '예시 데이터에 없는 경로입니다.' }

  for (const [handlerMethod, pattern, handler] of handlers) {
    const found = method === handlerMethod && path.match(pattern)
    if (!found) continue
    const body = parseBody(config.data)
    const args = found.slice(1).map(decodeURIComponent)
    const result = await handler(config.params ?? {}, ...args, body, config)
    ;[status, data] = result
    break
  }

  const response = makeResponse(config, status, data)
  if (status >= 400) throw mockError(config, response)
  return response
}

function parseBody(data) {
  if (typeof data !== 'string') return data
  return JSON.parse(data)
}

function makeResponse(config, status, data) {
  return {
    data,
    status,
    statusText: String(status),
    headers: {},
    config,
    request: {},
  }
}

function mockError(config, response) {
  return new AxiosError(
    `Request failed with status code ${response.status}`,
    String(response.status),
    config,
    null,
    response,
  )
}
