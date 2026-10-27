import { useEffect, useState } from 'react'
import api from '@/api/client'
import MockNotice from '@/components/MockNotice'
import LineChart from '@/components/LineChart'
import { ErrorLine } from '@/components/PageChrome'
import { ERRORS, MATERIALS, RULES, term } from '@/lib/terms'
import reportSample from '@/api/mock/data/eval_report_sample.json'

// 구성·스타일은 LCI-Match 성능 확인 화면(EvalDashboard.jsx, pf 클래스)을 따른다
const pct = (v, digits = 1) => (v == null ? '—' : `${(v * 100).toFixed(digits)}%`)
const range = (ci) => (ci ? `${pct(ci[0])} ~ ${pct(ci[1])}` : '—')
const SCENARIOS = {
  a: ['소재별 배출 배수를 무작위로 둔 경우', ''],
  b: ['가스·특수 재료가 2~5배 더 배출한다고 가정한 경우', '이 가정이 맞을 때의 결과입니다.'],
}

export default function EvaluationPage() {
  const [runs, setRuns] = useState([])
  const [run, setRun] = useState(null)
  const [error, setError] = useState(null)

  const open = (id) => api.get(`/eval/runs/${id}`).then((r) => setRun(r.data)).catch(setError)

  useEffect(() => {
    api.get('/eval/runs')
      .then((r) => {
        setRuns(r.data)
        if (r.data[0]) open(r.data[0].id)
      })
      .catch(setError)
  }, [])

  const report = run?.report || reportSample
  const b1 = Object.values(report.b1_by_seed || {})[0]?.b1 || {}
  const none = b1.no_factor || {}
  const b5 = Object.values(report.b5_by_seed || {})[0] || {}
  const seedCount = report.seeds?.length ?? 0

  return (
    <div className="pf">
      <div className="pf-head">
        <div>
          <h1>성능 확인</h1>
          <p>정답을 알고 만든 합성 구매 데이터(1,000행)로 이 도구의 판단이 얼마나 맞는지 잰 결과입니다.</p>
        </div>
        {runs.length > 0 && (
          <label className="pf-dim">
            평가 실행{' '}
            <select className="inp" value={run?.id ?? ''} onChange={(e) => open(e.target.value)}>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {String(r.created_at).slice(0, 10)} · 데이터 {r.seeds?.length ?? 0}세트{r.label ? ` · ${r.label}` : ''}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <MockNotice path="/eval/runs" />
      <ErrorLine error={error} />

      <div className="pf-kpis">
        <Kpi
          tone="a" title="맞는 배출계수를 후보 3개 안에 찾음" metric={b1.allowed_top3}
          note="같은 소재의 다른 형태(예: 알루미늄 판·박)도 맞은 것으로 셈"
        />
        <Kpi tone="b" title="정확히 같은 배출계수를 후보 3개 안에 찾음" metric={b1.strict_top3} />
        <Kpi tone="a" title="국내 계수가 없다고 알려진 품목을 걸러냄" metric={none.rule_list_recall} />
        <Kpi tone="b" title="국내 계수가 없는 품목 전체를 걸러냄" metric={none.overall_recall} />
      </div>

      <FamilyCard values={b1.allowed_only_factor_error_by_family} />
      <OutOfListCard values={none.out_of_list_item_counts} />
      <ErrorCard b5={b5} />
      <PriorityCard summary={report.priority_seed_summary} seedCount={seedCount} />
      <p className="pf-source">모든 숫자는 합성 데이터 기준입니다. 실제 구매 데이터에서는 달라질 수 있습니다.</p>
    </div>
  )
}

function Kpi({ tone, title, metric, note }) {
  const hasGoal = metric?.threshold != null
  const badge = hasGoal && (
    <span className={`pf-badge ${metric.status === 'pass' ? 'ok' : 'bad'}`}>
      목표 {pct(metric.threshold, 0)} {metric.status === 'pass' ? '달성' : '미달'}
    </span>
  )
  return (
    <div className={`pf-kpi pf-kpi-${tone}`}>
      <h3>{title}</h3>
      <p className="pf-kpi-v"><span className="num">{pct(metric?.rate)}</span>{badge}</p>
      <p className="pf-kpi-n">{metric?.n ?? '—'}행 중 {metric?.hits ?? '—'}행</p>
      <p className="pf-kpi-ci">95% 신뢰구간 {range(metric?.wilson_95)}</p>
      {note && <p className="pf-kpi-c">{note}</p>}
    </div>
  )
}

function FamilyCard({ values = {} }) {
  return (
    <section className="pf-card" aria-label="같은 소재로 맞힌 경우의 계수 차이">
      <h2>같은 소재로 맞힌 경우, 계수는 얼마나 다른가</h2>
      <p className="pf-card-sub">
        형태를 모르면 같은 소재라도 계수가 크게 다릅니다. 그래서 형태가 없는 품목은 사람이 형태를 고르게 합니다.
      </p>
      <div className="table-scroll">
        <table className="pf-tbl">
          <thead>
            <tr>
              <th>소재</th><th className="r">형태 수</th><th className="r">계수 범위 (kgCO2e/kg)</th>
              <th className="r">형태만 다르게 맞힌 행</th><th className="r">정답 계수와 평균 차이</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(values).map(([key, v]) => {
              const [lo, hi] = v.factor_value_range_kgco2e || []
              const err = v.allowed_only_error || {}
              return (
                <tr key={key} className={err.n ? 'hl' : ''}>
                  <td>{term(MATERIALS, key)}</td>
                  <td className="r num">{v.allowed_factor_count}</td>
                  <td className="r num">{lo == null ? '—' : `${+lo.toPrecision(3)} ~ ${+hi.toPrecision(3)}`}</td>
                  <td className="r num">{err.n || '—'}</td>
                  <td className="r num">{err.mean == null ? '—' : pct(err.mean, 0)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function OutOfListCard({ values = {} }) {
  return (
    <section className="pf-card" aria-label="목록에 없던 품목">
      <h2>미리 알지 못한 &quot;국내 계수 없음&quot; 품목</h2>
      <p className="pf-card-sub">
        국내 계수가 없다는 목록에 넣지 않은 품목입니다. 표본이 작아 비율 대신 개수만 보입니다.
      </p>
      <table className="pf-tbl">
        <thead><tr><th>품목</th><th className="r">&quot;없음&quot;으로 걸러낸 행 / 전체 행</th></tr></thead>
        <tbody>
          {Object.values(values).map((v) => (
            <tr key={v.item_name}><td>{v.item_name}</td><td className="r num">{v.none} / {v.n}</td></tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

function ErrorCard({ b5 }) {
  const detection = b5.error_detection || {}
  const falsePositives = b5.false_positives || {}
  const unmeasured = (b5.unmeasured_rules || []).map((id) => term(RULES, id))
  return (
    <section className="pf-card" aria-label="입력 오류 찾기">
      <h2>입력 오류를 얼마나 찾는가</h2>
      <p className="pf-card-sub">데이터에 일부러 넣은 오류(종류별 25건)를 점검이 찾아낸 비율입니다.</p>
      <div className="pf-two">
        <table className="pf-tbl">
          <thead><tr><th>오류 종류</th><th className="r">찾은 비율</th><th className="r">95% 신뢰구간</th></tr></thead>
          <tbody>
            {Object.entries(detection).map(([key, v]) => (
              <tr key={key}>
                <td>{term(ERRORS, key)}</td>
                <td className="r num">{pct(v.rate, 0)} <span className="pf-dim">({v.detected}/{v.n})</span></td>
                <td className="r num">{range(v.wilson_95)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <table className="pf-tbl">
          <thead><tr><th>점검</th><th className="r">오류 없는 행에 잘못 경고</th></tr></thead>
          <tbody>
            {Object.entries(falsePositives).map(([id, v]) => (
              <tr key={id}>
                <td>{term(RULES, id)}</td>
                <td className="r num">{v.findings}건 <span className="pf-dim">/ {v.clean_row_count}행</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {unmeasured.length > 0 && (
        <p className="pf-note">이 데이터에 해당 오류가 없어 재지 않은 점검: {unmeasured.join(', ')}</p>
      )}
    </section>
  )
}

function PriorityCard({ summary = {}, seedCount }) {
  return (
    <section className="pf-card" aria-label="공급사 지원 순서">
      <h2>데이터를 받을 공급사를 어떤 순서로 고를까</h2>
      <p className="pf-card-sub">
        데이터를 보내지 않은 공급사 중 몇 곳을 지원해 실제 데이터를 받았을 때, 총배출량 추정 오차가 얼마나 남는지 비교했습니다.
        합성 데이터 {seedCount}세트의 평균입니다.
      </p>
      <p className="pf-legend">
        <span><i className="pf-dot pf-dot-a" aria-hidden="true" />이 도구가 정한 순서</span>
        <span><i className="pf-dot pf-dot-b" aria-hidden="true" />구매 금액이 큰 순서</span>
      </p>
      <div className="pf-two">
        {Object.entries(SCENARIOS).map(([key, [title, note]]) => (
          <div key={key}>
            <h3 className="pf-sub-h">{title}</h3>
            <LineChart points={summary[key] || {}} />
            {note && <p className="pf-note">{note}</p>}
          </div>
        ))}
      </div>
    </section>
  )
}
