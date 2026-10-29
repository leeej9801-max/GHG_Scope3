import { useEffect } from 'react'

// 선 아이콘 1.5px. 경로는 시안(preview.html)의 것을 그대로 쓴다
const PATHS = {
  check: 'm5 12.5 4.5 4.5L19 7.5',
  chevR: 'm9 6 6 6-6 6',
  chevL: 'm15 6-6 6 6 6',
  chevD: 'm6 9 6 6 6-6',
  arrow: 'M5 12h14M13 6l6 6-6 6',
  x: 'M6 6l12 12M18 6 6 18',
  upload: 'M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3',
  download: 'M12 4v11M7.5 10.5 12 15l4.5-4.5M4 19.5h16',
  table: ['rect:3.5,4.5,17,15,1.5', 'M3.5 9.5h17M3.5 14.5h17M9 9.5v10'],
  building: 'M4 20V5.5L12 3v17M12 9l8 2.5V20M2.5 20h19M7 8h2M7 12h2M7 16h2M15 14h2M15 17h2',
  flask: 'M9.5 3.5h5M10.5 3.5v6L5 19a1 1 0 0 0 .9 1.5h12.2A1 1 0 0 0 19 19l-5.5-9.5v-6M7.5 15h9',
  warn: ['M12 4 2.8 19.5h18.4L12 4z', 'M12 10v4.5M12 17v.5'],
  info: ['circle:12,12,8.5', 'M12 11v5.5M12 7.5v.5'],
  lock: ['rect:5,10.5,14,9.5,1.5', 'M8 10.5V7.5a4 4 0 0 1 8 0v3'],
  search: ['circle:11,11,6.5', 'm16 16 4 4'],
  file: ['M6 3.5h8l4 4v13H6z', 'M14 3.5v4h4M9 13h6M9 16.5h6'],
  sort: 'm8 10 4-4 4 4M8 14l4 4 4-4',
}

export function Icon({ name, size = 16 }) {
  const parts = [].concat(PATHS[name])
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {parts.map((d, i) => {
        if (d.startsWith('rect:')) {
          const [x, y, w, h, r] = d.slice(5).split(',')
          return <rect key={i} x={x} y={y} width={w} height={h} rx={r} />
        }
        if (d.startsWith('circle:')) {
          const [cx, cy, r] = d.slice(7).split(',')
          return <circle key={i} cx={cx} cy={cy} r={r} />
        }
        return <path key={i} d={d} />
      })}
    </svg>
  )
}

export function Tag({ tone = 'neu', children }) {
  return <span className={`tag t-${tone}`}>{children}</span>
}

export function Cb({ on, onClick, label }) {
  return (
    <span className={`cb${on ? ' on' : ''}`} role="checkbox" aria-checked={!!on} aria-label={label} tabIndex={0}
      onClick={(e) => { e.stopPropagation(); onClick?.() }}
      onKeyDown={(e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); onClick?.() } }}>
      {on && <Icon name="check" size={12} />}
    </span>
  )
}

// 짧은 선택 버튼 묶음. items = [{ key, label, count }]
export function Seg({ items, value, onChange, small }) {
  return (
    <div className="seg" style={small ? { height: 28 } : undefined}>
      {items.map((it) => (
        <button key={it.key} type="button" className={value === it.key ? 'on' : ''} onClick={() => onChange(it.key)}>
          {it.label}{it.count != null && <span className="c">{it.count}</span>}
        </button>
      ))}
    </div>
  )
}

export function Notice({ tone, children }) {
  const cls = tone === 'dan' ? 'dan' : tone === 'warn' ? 'warn-n' : ''
  return (
    <div className={`notice ${cls}`}>
      <Icon name={tone ? 'warn' : 'info'} size={18} />
      <div className="sm">{children}</div>
    </div>
  )
}

// 가운데 모달. Esc와 뒷배경 클릭으로 닫는다
export function Modal({ title, sub, onClose, children, footer, width, compact, head }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <>
      <div className="dim" onClick={onClose} />
      <div className="modal" style={width ? { width } : undefined} role="dialog" aria-modal="true" aria-label={title}>
        <div className={`mh${compact ? ' compact' : ''}`}>
          {head ?? (
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <h2>{title}</h2>
              <button type="button" className="btn ghost sm" onClick={onClose} aria-label="닫기"><Icon name="x" /></button>
            </div>
          )}
          {sub && <div className="sub">{sub}</div>}
        </div>
        <div className="mb">{children}</div>
        {footer && <div className="mf">{footer}</div>}
      </div>
    </>
  )
}

export function Panel({ title, meta, actions, children, footer, grow, tall }) {
  return (
    <section className={`panel${grow ? ' grow' : ''}`}>
      {(title || actions) && (
        <div className={`ph${tall ? ' tall' : ''}`}>
          {title && <h2 className="h3">{title}</h2>}
          {meta}
          {actions && <div style={{ marginLeft: 'auto' }}>{actions}</div>}
        </div>
      )}
      {children}
      {footer && <div className="pf">{footer}</div>}
    </section>
  )
}

// 머리글 옆 (i) 아이콘. 마우스를 올리면 설명이 뜬다
export function Hint({ children }) {
  return (
    <span className="hint" tabIndex={0} aria-label="설명 보기">
      <Icon name="info" size={14} />
      <span className="hint-tip" role="tooltip">{children}</span>
    </span>
  )
}

export function Empty({ title, children }) {
  return (
    <div className="empty">
      <Icon name="search" size={20} />
      <b>{title}</b>
      {children && <span className="sm muted">{children}</span>}
    </div>
  )
}

export function ErrorNotice({ error }) {
  return error ? <Notice tone="dan"><b>{error.detail ?? String(error)}</b></Notice> : null
}
