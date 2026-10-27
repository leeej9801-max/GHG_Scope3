import { useState } from 'react'
import { useNavigate } from 'react-router'
import api from '@/api/client'
import MockNotice from '@/components/MockNotice'
import { ErrorLine, Heading } from '@/components/PageChrome'
import { asLines } from '@/lib/format'
import { labels } from '@/lib/status'

export default function UploadPage() {
  const navigate = useNavigate()
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)

  async function submit(event) {
    event.preventDefault()
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const body = new FormData()
      body.append('file', file)
      body.append('category', 'cat1')
      body.append('report_year', String(event.currentTarget.report_year.value))
      const response = await api.post('/batches/upload', body)
      await api.post(`/batches/${response.data.batch_id}/run`)
      const lines = await api.get(`/batches/${response.data.batch_id}/lines`)
      const counts = countStatuses(asLines(lines.data))
      setResult({ ...response.data, counts })
      setTimeout(() => navigate(`/scope3/batches/${response.data.batch_id}/review`), 900)
    } catch (requestError) {
      setError(requestError)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Heading title="구매 데이터 업로드" />
      <MockNotice path="/batches/upload" />
      <form className="u7-card form-card" onSubmit={submit}>
        <label className="lb">
          CSV 파일
          <input
            className="inp"
            type="file"
            accept=".csv,text/csv"
            required
            onChange={(event) => setFile(event.target.files?.[0])}
          />
        </label>
        <label className="lb">
          카테고리
          <input className="inp" value="cat1 · 구매한 상품과 서비스" disabled />
        </label>
        <label className="lb">
          보고 연도
          <input
            className="inp"
            name="report_year"
            type="number"
            min="2000"
            max="2100"
            defaultValue="2024"
            required
          />
        </label>
        <button className="btn pri" disabled={!file || busy}>
          {busy ? '업로드·계산 중…' : '업로드하고 계산'}
        </button>
        <ErrorLine error={error} />
        {result && <UploadSummary result={result} />}
      </form>
    </>
  )
}

function countStatuses(lines) {
  return lines.reduce((counts, line) => {
    counts[line.status] = (counts[line.status] || 0) + 1
    return counts
  }, {})
}

function UploadSummary({ result }) {
  const counts = Object.entries(result.counts)
    .map(([status, count]) => `${labels[status] || status} ${count}`)
    .join(' · ')
  return (
    <div className="banner">
      배치 #{result.batch_id} · 총 {result.line_count}행 · {counts}
      <br />검토 화면으로 이동합니다.
    </div>
  )
}
