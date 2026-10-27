import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import api from '@/api/client'
import MockNotice from '@/components/MockNotice'
import { ErrorLine } from '@/components/PageChrome'

// 구성은 LCI-Match 업로드 화면(UploadPage.jsx, u7 클래스)을 따른다
const READ_COLS = ['행 ID', '품목명', '수량', '단위', '금액', '통화', '공급사', '거래 기간']
const STEPS = ['파일 읽기', '배출계수 찾기', '계산·입력 점검']

export default function UploadPage() {
  const navigate = useNavigate()
  const inputRef = useRef(null)
  const [file, setFile] = useState(null)
  const [year, setYear] = useState('2024')
  const [over, setOver] = useState(false)
  const [step, setStep] = useState(-1) // 진행 중인 단계 번호. -1 = 시작 전
  const [error, setError] = useState(null)
  const busy = step >= 0 && step < STEPS.length

  async function start() {
    setError(null)
    try {
      setStep(0)
      const body = new FormData()
      body.append('file', file)
      body.append('category', 'cat1')
      body.append('report_year', year)
      const { data } = await api.post('/batches/upload', body)
      setStep(1)
      await api.post(`/batches/${data.batch_id}/run`)
      setStep(STEPS.length)
      navigate(`/scope3/batches/${data.batch_id}/review`)
    } catch (requestError) {
      setStep(-1)
      setError(requestError)
    }
  }

  function pick(picked) {
    if (!picked || busy) return
    setFile(picked)
    setError(null)
  }

  return (
    <div className="u7">
      <div className="u7-title">
        <h1>구매 데이터 업로드</h1>
        <p>구매 내역을 올리면 품목마다 국내 배출계수를 찾아 배출량을 계산하고, 입력 오류를 점검합니다.</p>
      </div>

      <ol className="u7-steps" aria-label="사용 순서">
        <li className="now" aria-current="step"><span className="n">1</span>파일 올리기</li>
        <li className="bar" aria-hidden="true" />
        <li><span className="n">2</span>품목 확인·검토</li>
        <li className="bar" aria-hidden="true" />
        <li><span className="n">3</span>확정·내보내기</li>
      </ol>

      <MockNotice path="/batches/upload" />

      <div className="u7-cols">
        <section className="u7-card u7-main" aria-label="파일 올리기">
          <div
            className={over ? 'u7-drop over' : 'u7-drop'}
            onDragOver={(e) => { e.preventDefault(); setOver(true) }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]) }}
          >
            <p className="big">구매 내역 CSV를 여기에 끌어 놓으세요</p>
            <p className="or">
              또는
              <button type="button" className="btn" disabled={busy} onClick={() => inputRef.current.click()}>
                파일 선택
              </button>
            </p>
            <input
              ref={inputRef} type="file" className="visually-hidden" accept=".csv,text/csv"
              aria-label="구매 내역 파일" tabIndex={-1}
              onChange={(e) => { pick(e.target.files[0]); e.target.value = '' }}
            />
            <p className="limit">csv · UTF-8 · 최대 5MB</p>
            {file && <p className="limit">선택한 파일: {file.name}</p>}
          </div>
          <h2 className="cols-h">읽는 열</h2>
          <div className="cols">
            {READ_COLS.map((name) => (
              <span key={name} className="col-chip">{name}<span className="req">필수</span></span>
            ))}
          </div>
          <p className="hint">수량이 비어 있는 행은 구매 금액으로 계산하고, 그것도 없으면 제외 행으로 표시합니다.</p>
        </section>

        <div className="u7-side">
          <section className="u7-card" aria-label="보고 범위">
            <h2>보고 범위</h2>
            <div className="field">
              <span className="lb">카테고리</span>
              <p className="val">구매한 상품과 서비스</p>
            </div>
            <div className="field">
              <label className="lb" htmlFor="report-year">보고 연도</label>
              <input
                id="report-year" className="inp" type="number" min="2000" max="2100"
                value={year} onChange={(e) => setYear(e.target.value)} disabled={busy}
              />
            </div>
            <button type="button" className="btn pri" disabled={!file || !year || busy} onClick={start}>
              업로드하고 계산
            </button>
          </section>

          <section className="u7-card" aria-label="처리 현황" aria-live="polite">
            <h2>처리 현황</h2>
            <ol className="rail" style={{ '--filled': Math.max(0, step) / (STEPS.length - 1) }}>
              {STEPS.map((label, i) => {
                const state = step > i ? 'done' : step === i ? 'now' : 'wait'
                return (
                  <li key={label} className={state}>
                    <span className="dot" aria-hidden="true">{state === 'now' && <i />}</span>
                    <span className="name">{label}</span>
                    <span className="cnt">{state === 'done' ? '완료' : state === 'now' ? '진행 중' : '대기'}</span>
                  </li>
                )
              })}
            </ol>
            <p className="hint">{busy ? '끝나면 검토 화면으로 넘어갑니다.' : '파일을 올리면 여기에 진행 상황이 나옵니다.'}</p>
          </section>
        </div>
      </div>
      <ErrorLine error={error} />
    </div>
  )
}
