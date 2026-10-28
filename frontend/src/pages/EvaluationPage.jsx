import { useEffect, useState } from 'react'
import api from '@/api/client'
import { Toolbar } from '@/components/Shell'
import { Empty, ErrorNotice, Icon, Seg, Tag } from '@/components/ui'
import { num, pct } from '@/lib/format'
import { ERRORS, term } from '@/lib/terms'

const SCENARIOS = [
  { key: 'a', label: '시나리오 가 · 소재별 배출 배수를 무작위로 둔 경우' },
  { key: 'b', label: '나 · 가스·특수 재료가 2~5배 더 배출한다고 가정한 경우' },
]
const range = (ci) => (ci?.[0] == null ? '—' : `${pct(ci[0])} ~ ${pct(ci[1])}`)

// 실험 결과는 읽기 전용이다. 서버에 저장된 평가 실행 중 하나를 골라 보여 준다
function Kpi({ title, meta, metric, foot }) {
  const goal = metric?.threshold
  return (
    <div className="tile">
      <div className="tt">{title}</div><div className="tm">{meta}</div>
      <div className="tv">
        <div className={`kpi${metric?.rate == null ? ' pre' : ''}`}>{metric?.rate == null ? '측정 전' : pct(metric.rate)}</div>
        {goal != null && <div className="sm muted">합격선 {pct(goal, 0)} · <Tag tone={metric.status === 'pass' ? 'ok' : 'warn'}>{metric.status === 'pass' ? '달성' : '미달'}</Tag></div>}
        {metric?.rate != null && <div className="cap12 subtle">95% 신뢰구간 {range(metric.wilson_95)}</div>}
      </div>
      <div className="tf">{foot ?? (metric?.n != null ? `표본 ${num(metric.n)}행 중 ${num(metric.hits)}행` : '표본 없음')}</div>
    </div>
  )
}

export default function EvaluationPage() {
  const [runs, setRuns] = useState(null)
  const [run, setRun] = useState(null)
  const [error, setError] = useState(null)
  const [scenario, setScenario] = useState('a')

  const open = (id) => api.get(`/eval/runs/${id}`).then((r) => setRun(r.data)).catch(setError)
  useEffect(() => {
    api.get('/eval/runs').then((r) => { setRuns(r.data); if (r.data[0]) open(r.data[0].id) }).catch(setError)
  }, [])

  const report = run?.report
  const b1 = Object.values(report?.b1_by_seed ?? {})[0]?.b1 ?? {}
  const none = b1.no_factor ?? {}
  const b5 = Object.values(report?.b5_by_seed ?? {})[0] ?? {}
  const detection = Object.entries(b5.error_detection ?? {})
  const prio = report?.priority_seed_summary?.[scenario] ?? {}
  const ks = Object.keys(prio).map(Number).sort((x, y) => x - y)
  const seeds = report?.seeds?.length ?? 0

  return (
    <>
      <Toolbar title="실험 결과" sub={<Tag tone="neu"><Icon name="flask" size={14} />{report?.basis ?? '합성 데이터 기준'}{seeds ? ` · 데이터 ${seeds}세트` : ''}</Tag>}>
        {runs?.length > 1 && (
          <label className="input"><select value={run?.id ?? ''} onChange={(e) => open(e.target.value)} aria-label="평가 실행">
            {runs.map((r) => <option key={r.id} value={r.id}>{String(r.created_at).slice(0, 10)}{r.label ? ` · ${r.label}` : ''}</option>)}
          </select></label>
        )}
        <span className="sm muted">실제 회사 데이터 결과가 아닙니다</span>
      </Toolbar>
      <div className="body">
        <ErrorNotice error={error} />
        {runs && runs.length === 0 && <Empty title="아직 실행 기록이 없습니다">실험을 돌리면 날짜와 데이터 버전이 여기에 쌓입니다.</Empty>}
        {report && (
          <div className="tiles">
            <Kpi title="계수 후보 정답률" meta="상위 3개 후보 안 · 정답 하나만 인정" metric={b1.strict_top3} />
            <Kpi title="계수 후보 정답률" meta="상위 3개 후보 안 · 같은 소재면 인정" metric={b1.allowed_top3} />
            <div className="tile" style={{ gridColumn: 'span 2' }}>
              <div className="tt">데이터 오류 탐지</div><div className="tm">일부러 넣은 오류 중 찾은 비율 · 합격선 없음, 기록만</div>
              <div className="tv">
                {detection.map(([key, v]) => (
                  <div key={key} className="hb"><div className="l"><b>{pct(v.rate, 0)}</b><span className="muted">{term(ERRORS, key)} ({v.detected}/{v.n})</span></div>
                    <div className="t" style={{ width: `${(v.rate ?? 0) * 100}%`, background: 'var(--primary)' }} /></div>
                ))}
              </div>
              <div className="tf">종류별 {detection[0]?.[1]?.n ?? '—'}건씩 · 95% 신뢰구간은 보고서에 있음</div>
            </div>
            <Kpi title="'국내 계수 없음' 판정" meta="목록 안 품목을 없음으로 판정한 비율" metric={none.rule_list_recall} />
            <div className="tile">
              <div className="tt">전체 판정 정확도</div><div className="tm">'국내 계수 없음' 재현율 · 정밀도</div>
              <div className="tv"><div className="row" style={{ gap: 24 }}>
                <div><div className={`kpi${none.overall_recall?.rate == null ? ' pre' : ''}`}>{pct(none.overall_recall?.rate, 0)}</div><div className="sm muted">재현율</div></div>
                <div><div className={`kpi${none.overall_precision?.rate == null ? ' pre' : ''}`}>{pct(none.overall_precision?.rate, 0)}</div><div className="sm muted">정밀도</div></div>
              </div></div>
              <div className="tf">표본 {num(none.overall_recall?.n)}행</div>
            </div>
            <div className="tile" style={{ gridColumn: 'span 2', gridRow: 'span 2' }}>
              <div className="tt">요청 순서 효과</div><div className="tm">자료 받을 협력사 수별 총량 오차 · 작을수록 좋음</div>
              <div className="tv" style={{ justifyContent: 'flex-start', paddingTop: 16 }}>
                <Seg small value={scenario} onChange={setScenario} items={SCENARIOS} />
                <table style={{ marginTop: 4 }}>
                  <thead><tr><th className="num" style={{ paddingLeft: 0 }}>자료 받을 협력사 수</th><th className="num">구매액 큰 순 오차</th><th className="num hl">이 도구 순서 오차</th></tr></thead>
                  <tbody>{ks.map((k) => (
                    <tr key={k}><td className="num" style={{ paddingLeft: 0 }}>{k}곳</td>
                      <td className="num">{pct(prio[k].spend_net_error_distribution?.mean)}</td>
                      <td className="num hl"><b>{pct(prio[k].tool_net_error_distribution?.mean)}</b></td></tr>))}</tbody>
                </table>
              </div>
              <div className="tf">같은 수의 협력사에게 받을 때 어느 순서가 총량에 더 가까운지 비교 · 데이터 {seeds}세트 평균</div>
            </div>
            <div className="tile">
              <div className="tt">실행 이력</div><div className="tm">언제 · 어떤 데이터 버전</div>
              <div className="tv">{(runs ?? []).slice(0, 4).map((r) => <div key={r.id} className="sm muted">{String(r.created_at).slice(0, 10)} · 데이터 {r.seeds?.length ?? 0}세트{r.label ? ` · ${r.label}` : ''}</div>)}</div>
              <div className="tf">{runs?.length ?? 0}회 실행</div>
            </div>
          </div>
        )}
      </div>
    </>
  )
}
