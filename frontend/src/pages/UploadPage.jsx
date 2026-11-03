import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import api from '@/api/client'
import { Toolbar } from '@/components/Shell'
import TransportModal from '@/components/TransportModal'
import { ErrorNotice, Icon, Panel } from '@/components/ui'
import { useApp } from '@/lib/useApp'
import { dateText, errText, num, saveBlob } from '@/lib/format'

// 서버가 읽는 열. key는 파일 머리글에 그대로 있어야 한다
const COLUMNS = [
  ['line_id', '행 번호', true], ['item_name', '품목명', true], ['quantity', '수량', true], ['unit', '단위', true],
  ['amount', '금액', true], ['currency', '통화', true], ['supplier_id', '협력사 번호', true], ['period', '구매 기간', true],
  ['supplier_part_no', '협력사 품번', false],
  ['fixed_asset', '고정자산 여부 (Y/N)', false],
]
const BOM = String.fromCharCode(0xfeff)
const BOM_RE = new RegExp('^' + BOM)
const TEMPLATE = `${COLUMNS.map(([k]) => k).join(',')}\n`

// 전체 흐름 안내. 누가 하는지(AI 후보·코드 계산·사람 결정)를 같이 보인다
// 설명은 줄을 미리 나눠 둔다(줄마다 짧게). 화면 폭과 상관없이 같은 모양으로 보이게 하려는 것
const FLOW = [
  ['upload', '구매 내역 올리기', '사람', ['품목·수량·금액이 든', '구매 파일을 올립니다'], '행 목록'],
  ['search', '운송 확인·분류·계산', '사람 체크 · 코드 계산', ['협력사 운송 정보를 확인하면', '카테고리를 분류하고', 'Cat.1·2·4·5·6을 계산합니다'], '분류·배출량·계산 방법'],
  ['table', '검토', '사람', ['후보·형태를 고르고', '경고를 확인해', '검토 완료로 바꿉니다'], '검토 완료 행'],
  ['building', '협력사 자료', '사람 · 코드 연결', ['요청 우선도 순으로', '협력사 자료를 받으면', '그 행을 다시 계산합니다'], '더 정확한 계산 방법'],
  ['lock', '확정·내보내기', '사람', ['남은 문제를 확인하고', '확정합니다.', '확정 뒤에는 잠깁니다'], '엑셀·JSON 보고 자료'],
]

// 간단한 CSV 읽기(따옴표 처리 포함). 미리보기와 열 확인에만 쓴다
function parseCsv(text) {
  const rows = []
  let row = [], cell = '', quoted = false
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i]
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i += 1 } else if (ch === '"') quoted = false
      else cell += ch
    } else if (ch === '"') quoted = true
    else if (ch === ',') { row.push(cell); cell = '' }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i += 1
      row.push(cell); cell = ''
      if (row.some((c) => c !== '')) rows.push(row)
      row = []
    } else cell += ch
  }
  if (cell !== '' || row.length) { row.push(cell); if (row.some((c) => c !== '')) rows.push(row) }
  return rows
}

export default function UploadPage() {
  const nav = useNavigate()
  const { batches, batch, setBatchId, reload, notify } = useApp()
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null) // { headers, rows, total } | { skipped: true }
  const [year, setYear] = useState(new Date().getFullYear() - 1)
  const [stage, setStage] = useState('idle') // idle | upload | run | done | error
  const [error, setError] = useState(null)
  const [over, setOver] = useState(false)
  const [uploaded, setUploaded] = useState(null)
  const input = useRef(null)

  const pick = async (f) => {
    if (!f) return
    setFile(f); setError(null); setStage('idle'); setPreview(null)
    if (f.name.toLowerCase().endsWith('.csv')) {
      const rows = parseCsv((await f.text()).replace(BOM_RE, ""))
      setPreview({ headers: rows[0] ?? [], rows: rows.slice(1, 11), total: Math.max(0, rows.length - 1) })
    } else setPreview({ skipped: true })
  }

  const loadSample = async () => {
    try {
      const res = await fetch('/sample-purchases.csv')
      pick(new File([await res.blob()], 'sample-purchases.csv', { type: 'text/csv' }))
    } catch (e) { setError(e); setStage('error') }
  }

  const headers = preview?.headers ?? []
  const missing = preview?.headers ? COLUMNS.filter(([k, , req]) => req && !headers.includes(k)) : []
  const busy = stage === 'upload' || stage === 'run'
  const canStart = file && !busy && missing.length === 0

  const start = async () => {
    setError(null); setStage('upload')
    try {
      const form = new FormData()
      form.append('file', file); form.append('category', 'cat1'); form.append('report_year', String(year))
      const { data } = await api.post('/batches/upload', form)
      setUploaded(data); setBatchId(data.batch_id); await reload(); setStage('idle')
    } catch (e) { setError(e); setStage('error') }
  }

  const steps = [
    { key: 'read', title: '파일 읽기', done: !!file, text: file ? (preview?.total != null ? `${num(preview.total)}행` : file.name) : '파일을 고르세요' },
    { key: 'cols', title: '필수 열 확인', done: !!preview && missing.length === 0 && !preview.skipped, bad: missing.length > 0,
      text: preview?.skipped ? '엑셀은 올린 뒤 서버가 확인합니다' : missing.length ? `'${missing.map((m) => m[1]).join("', '")}' 열 없음` : preview ? '필수 열 모두 찾음' : '대기' },
    { key: 'calc', title: '운송 확인·분류·계산', done: stage === 'done', now: busy, bad: stage === 'error',
      text: { upload: '파일을 올리는 중', run: '계산 중입니다. 몇 분 걸릴 수 있습니다', done: '완료', error: errText(error) }[stage] ?? '업로드 후 운송 정보를 확인합니다' },
  ]
  const doneCount = steps.filter((s) => s.done).length

  return (
    <>
      <Toolbar title="구매 내역 올리기" sub={<div className="steps"><span className="on"><b>1</b>구매 내역 올리기</span><Icon name="chevR" size={14} /><span><b>2</b>검토</span><Icon name="chevR" size={14} /><span><b>3</b>확정·내보내기</span></div>}>
        <button type="button" className={`btn pri${canStart ? '' : ' off'}`} disabled={!canStart} onClick={start}>
          {busy ? '올리는 중…' : <>올리고 운송 정보 확인<Icon name="arrow" /></>}
        </button>
      </Toolbar>
      <div className="body">
        <ErrorNotice error={stage === 'error' ? error : null} />
        <div className="cols up" style={{ flex: 'none' }}>
          <Panel title="파일 올리기" meta={<span className="sm subtle" style={{ marginLeft: 'auto' }}>xlsx · csv · 최대 5MB</span>}>
            <div className="pb">
              <div className={`drop${over ? ' over' : ''}`}
                onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
                onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]) }}>
                {!file ? (
                  <div className="drop-empty">
                    <Icon name="upload" size={24} />
                    <span>엑셀·CSV 파일을 끌어 놓으세요</span>
                    <button type="button" className="btn" onClick={() => input.current?.click()}>파일 고르기</button>
                  </div>
                ) : (
                  <>
                    <div className="row" style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)', background: 'var(--surface)' }}>
                      <Icon name="file" size={20} />
                      <div style={{ flex: 1, minWidth: 0 }}><b>{file.name}</b><div className="sm muted">{(file.size / 1024).toFixed(0)}KB{preview?.total != null && ` · ${num(preview.total)}행`}</div></div>
                      <button type="button" className="btn sm" onClick={() => input.current?.click()}><Icon name="upload" size={14} />다른 파일로 바꾸기</button>
                    </div>
                    {preview?.headers && (
                      <div style={{ background: 'var(--surface)', overflow: 'auto', maxHeight: 190 }}>
                        <table className="dense">
                          <thead><tr>{preview.headers.map((h) => <th key={h}>{h}</th>)}</tr></thead>
                          <tbody>{preview.rows.map((r, i) => <tr key={i}>{preview.headers.map((h, j) => <td key={h} className={['quantity', 'amount'].includes(h) ? 'num' : ''}>{r[j]}</td>)}</tr>)}</tbody>
                        </table>
                      </div>
                    )}
                    {preview?.skipped && <div className="sm muted" style={{ padding: 16, background: 'var(--surface)' }}>엑셀 파일은 미리보기를 지원하지 않습니다. 올리면 서버가 첫 시트를 읽습니다.</div>}
                    {preview?.rows && <div className="row sm muted" style={{ height: 36, padding: '0 16px', borderTop: '1px solid var(--border)', justifyContent: 'space-between', background: 'var(--surface)' }}><span>미리보기</span><span>{preview.rows.length} / {num(preview.total)}행</span></div>}
                  </>
                )}
                <input ref={input} type="file" accept=".csv,.xlsx" hidden onChange={(e) => { pick(e.target.files[0]); e.target.value = '' }} />
              </div>
              <div>
                <div className="sm muted" style={{ marginBottom: 8 }}>읽는 열 <span className="subtle">· 마우스를 올리면 파일에 써야 할 영문 머리글이 보입니다</span></div>
                <div className="row" style={{ flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                  {COLUMNS.map(([k, label, req]) => {
                    const miss = preview?.headers && req && !headers.includes(k)
                    return <span key={k} className={`chip${miss ? ' miss' : ''}`} title={k}>{miss && <Icon name="warn" size={12} />}{label}{!req && <em>선택</em>}{miss && <em>찾지 못함</em>}</span>
                  })}
                  <label className="row sm" style={{ gap: 8, marginLeft: 12 }}>
                    <span className="muted">보고 연도</span>
                    <span className="input" style={{ width: 84 }}><input type="number" value={year} onChange={(e) => setYear(Number(e.target.value))} aria-label="보고 연도" /></span>
                  </label>
                </div>
              </div>
            </div>
          </Panel>
          <div className="stack">
            <Panel title="양식 내려받기">
              <div style={{ padding: '4px 16px' }}>
                <div className="dl">
                  <span className="ic"><Icon name="file" size={18} /></span>
                  <div style={{ flex: 1 }}><b className="sm">빈 양식</b><div className="cap12 muted">필수 열 이름이 들어 있는 CSV</div></div>
                  <button type="button" className="btn sm" onClick={() => saveBlob(new Blob([BOM + TEMPLATE], { type: 'text/csv' }), 'purchase-template.csv')}><Icon name="download" size={14} />받기</button>
                </div>
                <div className="dl">
                  <span className="ic"><Icon name="flask" size={18} /></span>
                  <div style={{ flex: 1 }}><b className="sm">샘플로 바로 해 보기</b><div className="cap12 muted">반도체 공정 가상 구매 13행</div></div>
                  <button type="button" className="btn sm" disabled={busy} onClick={loadSample}>샘플로 시작</button>
                </div>
              </div>
            </Panel>
            <Panel title="최근 업로드" grow meta={<span className="sm muted" style={{ marginLeft: 'auto' }}>{batches.length}건</span>}>
              <div style={{ padding: '4px 16px 8px' }}>
                {batches.length === 0 && <div className="sm subtle" style={{ padding: '8px 0' }}>아직 올린 파일이 없습니다</div>}
                {batches.slice(0, 4).map((b) => (
                  <button type="button" key={b.id} className="link" style={{ display: 'block', width: '100%', padding: '6px 0', textAlign: 'left', fontWeight: b.id === batch?.id ? 600 : 400 }}
                    onClick={() => { setBatchId(b.id); nav('/review') }}>
                    <div className="ell sm" style={{ color: 'var(--text)' }}>{b.source_name}</div>
                    <div className="cap12 muted" style={{ fontWeight: 400 }}>{num(b.line_count)}행 · {dateText(b.created_at)}</div>
                  </button>
                ))}
              </div>
            </Panel>
          </div>
          <Panel title="처리 현황" meta={<span className="sm muted" style={{ marginLeft: 'auto' }}>{Math.round((doneCount / steps.length) * 100)}%</span>}>
              <div className="pb" style={{ gap: 20 }}>
                <div className="prog"><i style={{ width: `${(doneCount / steps.length) * 100}%`, background: stage === 'error' ? 'var(--danger)' : undefined }} /></div>
                <div className="rail">
                  {steps.map((s) => (
                    <div key={s.key} className={`rs${s.done ? ' done' : s.bad ? ' bad' : s.now ? ' now' : ''}`}>
                      <span className="dot">{s.done && <Icon name="check" size={12} />}{s.bad && <Icon name="x" size={12} />}</span>
                      <div><b className="sm">{s.title}</b><div className="sm muted">{s.text}</div></div>
                    </div>
                  ))}
                </div>
              </div>
            </Panel>
        </div>
        <div style={{ flex: 'none' }}><Panel>
          <div className="ph" style={{ borderBottom: 0 }}><h2 className="h3">전체 흐름</h2></div>
          <ol className="flow">
            {FLOW.map(([icon, title, who, text, out], i) => (
              <li key={title} className={i === 0 ? 'on' : ''}>
                <div className="flow-top"><span className="flow-ic"><Icon name={icon} size={28} /></span>{i < FLOW.length - 1 && <span className="flow-line" />}</div>
                <b>{i + 1}. {title}</b>
                <span className="flow-who">{who}</span>
                <p>{text.map((t) => <span key={t}>{t}</span>)}</p>
                <div className="flow-out"><Icon name="arrow" size={12} />{out}</div>
              </li>
            ))}
          </ol>
        </Panel></div>
      </div>
      {uploaded && <TransportModal batchId={uploaded.batch_id} close={() => { setUploaded(null); nav('/suppliers') }}
        onDone={async () => { await reload(); setStage('done'); notify('카테고리 분류와 계산을 마쳤습니다'); setUploaded(null); nav('/review') }} />}
    </>
  )
}
