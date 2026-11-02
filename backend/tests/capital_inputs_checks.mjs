// Simulated component interaction and mock API checks; no browser layout claim.
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import vm from 'node:vm'
import assert from 'node:assert/strict'
const require = createRequire(resolve('package.json'))
const { transformSync } = require('esbuild')
const compile = path => transformSync(readFileSync(path, 'utf8'), { loader: 'jsx', jsx: 'automatic', format: 'cjs' }).code
const jsx = (type, props) => ({ type, props: props ?? {} })
const walk = n => Array.isArray(n) ? n.flatMap(walk) : n && typeof n === 'object' ? [n, ...walk(n.props?.children)] : []
const text = n => Array.isArray(n) ? n.map(text).join('') : typeof n === 'string' ? n : ''
const slots = []
let cursor = 0, saved
const mod = { exports: {} }
vm.runInNewContext(compile('src/components/CapitalInputs.jsx'), { module: mod, exports: mod.exports,
  setTimeout: fn => { fn(); return 1 }, clearTimeout() {}, require: name => {
    if (name === 'react') return { useState(initial) { const i = cursor++; if (!(i in slots)) slots[i] = initial; return [slots[i], v => { slots[i] = v }] }, useEffect: fn => fn() }
    if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx, Fragment: 'Fragment' }
    if (name === '@/api/client') return { __esModule: true, default: { get: async url => {
      if (url.endsWith('/capital-factor-confirmation')) return { data: null }
      assert.equal(url, '/factors/search'); return { data: [{ id: 100, name: '장비 평균', kgco2e: 7, unit: '개', source: 'synthetic', version: 'v1' }] }
    } } }
    if (name === '@/components/ui') return { Notice: 'Notice' }
    throw Error(name)
  } })
const props = { line: { id: 1, unit: '개', period: '2024-01', capital: { input: {} } }, year: 2024, user: 'tester', busy: false, save: p => { saved = p } }
const render = () => { cursor = 0; return mod.exports.default(props) }
let tree = render()
const field = label => walk(walk(tree).find(n => n.type === 'label' && text(n.props.children).startsWith(label))).find(n => n.type === 'input' || n.type === 'select')
field('취득연도').props.onChange({ target: { value: '2024' } })
field('계산 자료').props.onChange({ target: { value: 'average_data' } })
tree = render()
field('평균 제품 계수 검색').props.onChange({ target: { value: '장비' } })
tree = render(); await Promise.resolve(); tree = render()
field('제품 계수').props.onChange({ target: { value: '100' } })
field('적용 경계').props.onChange({ target: { value: 'cradle_to_gate' } })
field('확인한 문서').props.onChange({ target: { value: 'product v1 document' } })
tree = render()
walk(tree).find(n => n.type === 'button').props.onClick()
assert.equal(saved.method, 'average_data'); assert.equal(saved.factor_id, 100)
assert.equal(saved.acquisition_year, 2024); assert.equal(saved.boundary, 'cradle_to_gate')
assert.equal(saved.source, 'product v1 document'); assert.equal(saved.user, 'tester')
assert.equal(walk(tree).some(n => n.type === 'option' && n.props.value === 'hybrid'), false)

const mockModule = { exports: {} }
const mockRequire = createRequire(resolve('src/api/mock/index.js'))
vm.runInNewContext(compile('src/api/mock/index.js'), { module: mockModule, exports: mockModule.exports,
  require: mockRequire, structuredClone, setTimeout, Blob })
const adapter = mockModule.exports.default
const response = await adapter({ method: 'get', url: '/batches/1/lines' })
const capital = response.data.lines.find(l => l.classification.category === 'cat2')
assert(capital)
await adapter({ method: 'post', url: `/lines/${capital.id}/capital-input`, data: saved })
const result = await adapter({ method: 'get', url: '/batches/1/lines' })
assert.equal(result.data.lines.find(l => l.id === capital.id).calculation.method, 'average_data')
console.log('Capital inputs: UI selection/save and mock calculation passed (simulated hooks; no browser DOM)')
const cat4 = result.data.lines.find(l => l.classification.category === 'cat4' && !l.transport.storage)
const storage = result.data.lines.find(l => l.transport?.storage)
const post = (id, data) => adapter({ method: 'post', url: `/lines/${id}/transport-input`, data }).catch(e => e.response ?? e)
await post(cat4.id, { method: 'distance_based', mass_t: 10, distance_km: 250, factor_id: 200, user: 'tester' })
const after = await adapter({ method: 'get', url: '/batches/1/lines' })
assert(Math.abs(after.data.lines.find(l => l.id === cat4.id).calculation.kgco2e - 481.0490625) < 1e-9)
assert.notEqual((await post(storage.id, { method: 'distance_based', mass_t: 1, distance_km: 1, factor_id: 200, user: 'tester' })).status, 200)
console.log('Transport inputs: mock distance_based save and storage rejection passed')
