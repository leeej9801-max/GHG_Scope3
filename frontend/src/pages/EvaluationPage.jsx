import { useEffect, useState } from 'react'
import api from '@/api/client'
import MockNotice from '@/components/MockNotice'
import LineChart from '@/components/LineChart'
import { ErrorLine, Heading } from '@/components/PageChrome'
import { kg } from '@/lib/format'
import reportSample from '@/api/mock/data/eval_report_sample.json'

export default function EvaluationPage() {
  const [runs, setRuns] = useState([])
  const [run, setRun] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    api.get('/eval/runs')
      .then((response) => loadInitialRun(response.data, setRuns, setRun, setError))
      .catch(setError)
  }, [])

  const report = run?.report || reportSample
  const metrics = readMetrics(report)

  function selectRun(id) {
    api.get(`/eval/runs/${id}`)
      .then((response) => setRun(response.data))
      .catch(setError)
  }

  return (
    <>
      <Heading title="성능 · 실험 대시보드" />
      <MockNotice path="/eval/runs" />
      <ErrorLine error={error} />
      <p className="hint">
        모든 수치는 합성 데이터 기준이며 각 카드에 분모 n을 표시합니다.
      </p>
      <RunList runs={runs} selectRun={selectRun} />
      <MetricGrid metrics={metrics} />
      <FactorRanges
        values={metrics.b1?.allowed_only_factor_error_by_family}
        outOfListCount={Object.keys(metrics.noFactor?.out_of_list_item_counts || {}).length}
      />
      <FalsePositives values={metrics.b5Seed?.false_positives} />
      <PriorityCharts scenarios={metrics.scenarios} />
    </>
  )
}

function loadInitialRun(runs, setRuns, setRun, setError) {
  setRuns(runs)
  if (!runs[0]) return
  api.get(`/eval/runs/${runs[0].id}`)
    .then((response) => setRun(response.data))
    .catch(setError)
}

function readMetrics(report) {
  const seed = report.b1_by_seed?.[String(report.b1_seeds?.[0])]
    || Object.values(report.b1_by_seed || {})[0]
  const b1 = seed?.b1
  const noFactor = b1?.no_factor
  const b5Seed = Object.values(report.b5_by_seed || {})[0] || {}
  const scenarios = Object.entries(
    Object.values(report.priority_by_seed || {})[0]?.scenarios || {},
  ).slice(0, 2)
  return { b1, noFactor, b5Seed, scenarios }
}

function RunList({ runs, selectRun }) {
  return (
    <div className="run-list">
      {runs.map((run) => (
        <button className="run-card" key={run.id} onClick={() => selectRun(run.id)}>
          #{run.id} {run.label || '실험'} · {run.created_at} · seed {run.seeds?.join(', ')}
        </button>
      ))}
      {!runs.length && (
        <p className="hint">저장된 실행 이력이 없습니다. 제공된 실측 seed 1~3 보고서를 표시합니다.</p>
      )}
    </div>
  )
}

function MetricGrid({ metrics }) {
  const b1 = metrics.b1
  const noFactor = metrics.noFactor
  const b5 = metrics.b5Seed?.error_detection || {}
  return (
    <div className="metric-grid">
      <NumberCard
        label="B1 동일 계수 상위 3개"
        metric={b1?.strict_top3}
      />
      <NumberCard
        label="B1 허용 계수 상위 3개"
        metric={b1?.allowed_top3}
      />
      <NumberCard
        label="국내 계수 없음 규칙 목록 재현율"
        metric={noFactor?.rule_list_recall}
      />
      <NumberCard label="국내 계수 없음 전체 재현율" metric={noFactor?.overall_recall} />
      <NumberCard label="국내 계수 없음 전체 정밀도" metric={noFactor?.overall_precision} />
      {Object.entries(b5).map(([rule, metric]) => (
        <NumberCard key={rule} label={`B5 ${rule}`} metric={metric} />
      ))}
    </div>
  )
}

function NumberCard({ label, metric }) {
  const value = metric?.rate == null ? '정보 없음' : `${(metric.rate * 100).toFixed(1)}%`
  const sample = metric?.small_sample ? ' · small_sample' : ''
  return (
    <article className="metric">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>합성 데이터 기준 · n={metric?.n ?? '—'}{sample}</small>
    </article>
  )
}

function FactorRanges({ values = {}, outOfListCount }) {
  return (
    <section className="u7-card pad">
      <h2>B1 소재별 허용 계수 범위와 차이</h2>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>소재</th>
              <th>허용 계수 수</th>
              <th>계수 범위 kgCO2e</th>
              <th>허용만 적중한 오차</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(values || {}).map(([name, value]) => (
              <FactorRangeRow key={name} name={name} value={value} />
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint">
        목록 밖 품목 수: {outOfListCount}종 (개수 기준)
      </p>
    </section>
  )
}

function FactorRangeRow({ name, value }) {
  const range = value.factor_value_range_kgco2e || []
  const error = value.allowed_only_error || {}
  return (
    <tr className={name === 'aluminum' ? 'highlight' : ''}>
      <td>{name === 'aluminum' ? '알루미늄' : name}</td>
      <td className="num">{value.allowed_factor_count}</td>
      <td className="num">{kg(range[0])} ~ {kg(range[1])}</td>
      <td className="num">
        n={error.n} · 평균 {error.mean == null ? '—' : kg(error.mean)}
      </td>
    </tr>
  )
}

function FalsePositives({ values = {} }) {
  return (
    <section className="u7-card pad">
      <h2>B5 오탐 · 미측정 항목</h2>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>규칙</th>
              <th>오탐</th>
              <th>정상 행 수</th>
              <th>행당 비율</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(values || {}).map(([rule, value]) => (
              <tr key={rule}>
                <td>{rule}</td>
                <td className="num">{value.findings}</td>
                <td className="num">{value.clean_row_count}</td>
                <td className="num">{formatRate(value.rate_per_clean_row)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint">
        미측정: Q06~Q08 · 형태 확인 필요 비율은 평가 보고서에 값이 없어 표시하지 않음.
      </p>
    </section>
  )
}

function formatRate(value) {
  if (value == null) return '—'
  return `${(value * 100).toFixed(2)}%`
}

function PriorityCharts({ scenarios }) {
  return (
    <section className="u7-card pad">
      <h2>우선순위별 순오차율 · 시나리오 가·나</h2>
      <p className="hint">
        시나리오 나는 고배출 소재 배수 2~5배, 나머지 0.5~2배라는 가정입니다.
        합성 데이터 기준.
      </p>
      <div className="chart-grid">
        {scenarios.map(([name, scenario]) => (
          <LineChart key={name} name={name} points={scenario.k_curve || []} />
        ))}
      </div>
    </section>
  )
}
