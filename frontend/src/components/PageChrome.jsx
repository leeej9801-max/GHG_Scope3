import { errText } from '@/lib/format'

export function ErrorLine({ error }) {
  if (!error) return null
  return <p className="err" role="alert">{errText(error)}</p>
}

export function Unconfirmed({ confirmed }) {
  if (confirmed) return null
  return <span className="chip wait">미확정</span>
}

export function Heading({ title, batch, confirmed, children }) {
  return (
    <div className="head">
      <h1>{title}</h1>
      {batch && (
        <>
          <span className="meta">
            배치 {batch.id} · {batch.category === 'cat1' ? '구매한 상품과 서비스' : batch.category} · {batch.report_year}년
          </span>
          <Unconfirmed confirmed={confirmed} />
        </>
      )}
      {children}
    </div>
  )
}


