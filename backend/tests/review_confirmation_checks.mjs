// Simulated hooks check; browser layout is checked separately.
// Run from frontend: node ../backend/tests/review_confirmation_checks.mjs
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import vm from 'node:vm'
import assert from 'node:assert/strict'
const require = createRequire(resolve('package.json'))
const { transformSync } = require('esbuild')
const code = transformSync(readFileSync('src/pages/ReviewPage.jsx', 'utf8'), { loader: 'jsx', jsx: 'automatic', format: 'cjs' }).code
const jsx = (type, props) => ({ type, props: props ?? {} })
const walk = n => Array.isArray(n) ? n.flatMap(walk) : n && typeof n === 'object' ? [n, ...walk(n.props?.children)] : []
const text = n => Array.isArray(n) ? n.map(text).join('') : typeof n === 'string' ? n : ''
const button = (tree, label) => walk(tree).find(n => n.type === 'button' && text(n.props.children) === label)
const slots = [], effects = [], queue = []
let cursor = 0, pending
const hooks = {
  useState(initial) {
    const i = cursor++
    if (!(i in slots)) slots[i] = typeof initial === 'function' ? initial() : initial
    return [slots[i], value => { slots[i] = typeof value === 'function' ? value(slots[i]) : value }]
  },
  useMemo: fn => fn(), useCallback: fn => fn,
  useEffect(fn, deps) {
    const i = cursor++
    if (!effects[i] || deps.some((value, j) => value !== effects[i].deps[j])) {
      queue.push(() => { effects[i]?.cleanup?.(); effects[i] = { deps, cleanup: fn() } })
    }
  },
}
const api = { get: url => {
  assert.equal(url, '/batches/1/lines')
  return new Promise((resolve, reject) => { pending = { resolve, reject } })
} }
const mod = { exports: {} }
vm.runInNewContext(code, { module: mod, exports: mod.exports, require: name => {
  if (name === 'react') return hooks
  if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx, Fragment: 'fragment' }
  if (name === '@/api/client') return { default: api, __esModule: true }
  if (name === '@/lib/useApp') return { useApp: () => ({ batch: { id: 1, report_year: 2024 }, loaded: true, user: 'tester', reload() {}, notify() {} }) }
  if (name === '@/lib/format') return { asLines: data => data.lines, num: String, tonnes: String, calcOf: line => line.calculation }
  if (name === '@/lib/terms') return { METHOD_ORDER: [], CATEGORIES: {}, METHODS: {}, STATUS: {}, RULES: {}, term: String }
  if (name.startsWith('@/components/') || name === 'react-router') return new Proxy({}, { get: (_target, key) => key === '__esModule' ? true : String(key) })
  throw Error(name)
} })
const outer = mod.exports.default()
const render = () => { cursor = 0; const tree = outer.type(outer.props); queue.splice(0).forEach(fn => fn()); return tree }
const respond = async confirmed => { pending.resolve({ data: { lines: [], confirmed } }); await Promise.resolve(); await Promise.resolve(); return render() }
let tree = render()
assert(!button(tree, '확정 완료'))
tree = await respond(true)
assert(button(tree, '확정 완료'), 'Confirmed batch must stay visible after loading')
async function refresh() {
  const control = button(tree, '확정 완료') ?? button(tree, '확정')
  control.props.onClick(); tree = render()
  const modal = walk(tree).find(n => n.props.onDone)
  assert(modal, 'Confirmation details must remain accessible')
  modal.props.onDone(); render(); tree = render()
  assert(!button(tree, '확정 완료'), 'Do not retain confirmation while refreshing')
}
await refresh(); tree = await respond(false)
assert(button(tree, '확정') && !button(tree, '확정 완료'), 'Invalidated batch must lose confirmed label')
await refresh(); tree = await respond(true)
assert(button(tree, '확정 완료'), 'New confirmation must update label')
await refresh(); pending.reject({ detail: '조회 실패' }); await Promise.resolve(); await Promise.resolve(); tree = render()
assert(!button(tree, '확정 완료'), 'Failed request must not retain stale confirmation')
console.log('Review confirmation: load, invalidation, reconfirmation and request failure passed (simulated hooks)')