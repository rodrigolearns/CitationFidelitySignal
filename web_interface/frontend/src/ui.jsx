import { useEffect, useRef } from 'react'
import { ArrowLeft, ChevronLeft, ChevronRight, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Signal } from './Artwork'

export const repo = 'https://github.com/rodrigolearns/CitationFidelitySignal'
export const label = (value) =>
  value
    ? value
        .replaceAll('_', ' ')
        .toLowerCase()
        .replace(/^./, (c) => c.toUpperCase())
    : 'Unclassified'
export const number = (value) => value.toLocaleString('en-US')

export function Title({ heading, children }) {
  return (
    <div className="hero">
      <div>
        <h1>{heading}</h1>
        <p>{children}</p>
      </div>
      <Signal />
    </div>
  )
}

export function Back({ to = '/graph', children = 'Local graph' }) {
  return (
    <Link className="back" to={to}>
      <ArrowLeft size={16} /> {children}
    </Link>
  )
}

export function Modal({ title, children, close }) {
  const dialog = useRef()
  useEffect(() => {
    const node = dialog.current
    node.showModal()
    return () => node.close()
  }, [])
  return (
    <dialog
      ref={dialog}
      aria-label={title}
      onCancel={close}
      onClick={(e) => {
        if (e.target === e.currentTarget) close()
      }}
    >
      <article>
        <button className="icon close" aria-label="Close" onClick={close}>
          <X size={20} />
        </button>
        <h2>{title}</h2>
        {children}
      </article>
    </dialog>
  )
}

export function Pager({ index, total, onChange, item }) {
  return (
    <div className="pager">
      <button
        className="icon"
        aria-label={'Previous ' + item}
        disabled={index === 0}
        onClick={() => onChange(index - 1)}
      >
        <ChevronLeft size={19} />
      </button>
      <span>
        {index + 1} <span>/</span> {total}
      </span>
      <button
        className="icon"
        aria-label={'Next ' + item}
        disabled={index === total - 1}
        onClick={() => onChange(index + 1)}
      >
        <ChevronRight size={19} />
      </button>
    </div>
  )
}

export function Badge({ type, children }) {
  const tone =
    {
      SUPPORT: 'green',
      FALSE_ALARM: 'green',
      CONTRADICT: 'red',
      MISQUOTE: 'red',
      CRITICAL_CONCERN: 'red',
      FAILED: 'red',
      EVAL_FAILED: 'red',
      NOT_SUBSTANTIATE: 'amber',
      OVERSIMPLIFY: 'amber',
    }[type] || ''
  return <span className={'badge ' + tone}>{children || label(type)}</span>
}

export function Loading({ error, retry }) {
  return (
    <section className="card box">
      {error ? (
        <>
          <h2>Couldn’t load the graph</h2>
          <p role="alert">{error.message}</p>
          <div className="line start">
            <button onClick={retry}>Try again</button>
            <Link to="/">Open the examples</Link>
          </div>
        </>
      ) : (
        <span role="status">Reading the local graph…</span>
      )}
    </section>
  )
}

export function Article({ item }) {
  return (
    <>
      <a
        target="_blank"
        rel="noreferrer"
        href={'https://elifesciences.org/articles/' + encodeURIComponent(item.id)}
      >
        {item.title || 'Untitled article'} ↗
      </a>
      <p>
        {item.authors?.length > 0 && (
          <>
            {item.authors.slice(0, 3).join(', ')}
            {item.authors.length > 3 && ' et al.'} ·{' '}
          </>
        )}
        eLife.{item.id} {item.year && ' · ' + item.year}
        {item.doi && <small>DOI {item.doi}</small>}
      </p>
    </>
  )
}
