// Component logic check with simulated hooks. This does not test browser layout/DOM.
// Run from frontend: node ../backend/tests/confirm_modal_checks.mjs
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import vm from 'node:vm'
import assert from 'node:assert/strict'
const require = createRequire(resolve('package.json'))
const { transformSync } = require('esbuild')
const source = readFileSync('src/components/ConfirmModal.jsx', 'utf8')
const compiled = transformSync(source, { loader: 'jsx', jsx: 'automatic', format: 'cjs' }).code
const jsx = (type, props) => ({ type, props: props ?? {} })
const walk = (n) => Array.isArray(n) ? n.flatMap(walk) : n && typeof n === 'object'
  ? [n, ...walk(n.props?.children), ...walk(n.props?.footer)] : []
const text = (v) => Array.isArray(v) ? v.map(text).join('') : typeof v === 'string' ? v : ''
const button = (tree, label) => walk(tree).find(n => n.type === 'button' && text(n.props.children).includes(label))

async function scenario(notices, action, blocked = false) {
  const slots = []
  let cursor = 0, effect = false, posts = 0, done = 0
  const state = { counts: { needs_form: blocked ? 1 : 0 }, unresolved_errors: [], notices }
  const api = {
    get: async (url) => ({ data: url.endsWith('/blockers') ? state : { confirmed: false } }),
    post: async (url, body) => {
      assert.equal(url, '/batches/1/confirm'); assert.equal(body.user, 'tester')
      posts++; return { data: { confirmed: true } }
    },
  }
  const hooks = {
    useState: (initial) => {
      const i = cursor++; if (!(i in slots)) slots[i] = initial
      return [slots[i], value => { slots[i] = value }]
    },
    useEffect: (fn) => { if (!effect) { effect = true; fn() } },
  }
  const mod = { exports: {} }
  vm.runInNewContext(compiled, { module: mod, exports: mod.exports, require: (name) => {
    if (name === 'react') return hooks
    if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx, Fragment: 'fragment' }
    if (name === '@/api/client') return { default: api, __esModule: true }
    if (name === '@/components/ui') return { Modal: 'Modal', Notice: 'Notice', ErrorNotice: 'ErrorNotice', Icon: 'Icon' }
    if (name === '@/lib/format') return { num: String, tonnes: String }
    throw Error(name)
  } })
  const props = { batch: { id: 1, report_year: 2024 }, lines: [], totalKg: 0, user: 'tester',
    onDone: async () => { done++ }, onView: () => {}, close: () => {} }
  const render = () => { cursor = 0; return mod.exports.default(props) }
  render(); await Promise.resolve(); await Promise.resolve()
  let tree = render()
  if (blocked) { assert.equal(button(tree, '확정').props.disabled, true); return }
  await button(tree, '확정').props.onClick(); tree = render()
  if (notices.undecided || notices.cost_payer_missing) {
    assert.equal(tree.props.title, '분류 상태 안내'); assert.equal(posts, 0)
    assert(button(tree, '돌아가기')); assert(button(tree, '그래도 확정'))
    if (action === 'back') {
      button(tree, '돌아가기').props.onClick(); tree = render()
      assert.notEqual(tree.props.title, '분류 상태 안내')
      await button(tree, '확정').props.onClick()
      assert.notEqual(render().props.title, '분류 상태 안내')
    } else await button(tree, '그래도 확정').props.onClick()
  }
  assert.equal(posts, 1); assert.equal(done, 1)
}
await scenario({ undecided: 2, cost_payer_missing: 3 }, 'continue')
await scenario({ undecided: 2, cost_payer_missing: 3 }, 'back')
await scenario({ undecided: 0, cost_payer_missing: 3 }, 'continue')
await scenario({ undecided: 0, cost_payer_missing: 0 }, 'direct')
await scenario({ undecided: 2, cost_payer_missing: 0 }, 'blocked', true)
console.log('ConfirmModal behavior: 5 scenarios passed (simulated hooks; no browser DOM)')
