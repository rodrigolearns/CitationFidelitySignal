import { useState, useRef } from 'react'
import {
  ArrowRight,
  ArrowUpRight,
  Bird,
  BookOpen,
  Brain,
  Check,
  ChevronRight,
  CircleCheck,
  CircleMinus,
  CircleX,
  Eye,
  FileText,
  Fish,
  Highlighter,
  Info,
  Microscope,
  Quote,
  RotateCcw,
  Scale,
  Sprout,
} from 'lucide-react'
import { cases } from '../examples'
import { Badge, Modal, Pager, Title } from '../ui'

const subjects = [Brain, Sprout, Fish, Microscope, Bird]
const choices = [
  ['SUPPORT', 'Supported', CircleCheck],
  ['OVERSIMPLIFY', 'Oversimplified', Scale],
  ['NOT_SUBSTANTIATE', 'Unsupported', CircleMinus],
  ['CONTRADICT', 'Contradicted', CircleX],
]
const name = (code) => choices.find(([key]) => key === code)?.[1]

function Passage({ paper, highlights, isSource }) {
  const [open, setOpen] = useState(false)
  const Icon = isSource ? BookOpen : Quote
  const label = isSource ? 'Source evidence' : 'Citing claim'
  const text = paper.text
    .replace(/\((\w+ et al\., \d+)\)/g, (part) => part.replaceAll(' ', '\u00a0'))
    .split(/\[|\]/)
    .map((part, i) => (highlights && i % 2 ? <mark key={i}>{part}</mark> : part))
  return (
    <section className={isSource ? 'passage source' : 'passage'}>
      <h3>
        <Icon size={20} />
        {label}
      </h3>
      <blockquote>{text}</blockquote>
      <button className="paper" onClick={() => setOpen(true)}>
        <FileText size={17} />
        {paper.by} <span>·</span> {paper.section} <ArrowUpRight size={16} />
      </button>
      {open && (
        <Modal title={paper.paper} close={() => setOpen(false)}>
          <p>
            {paper.by} · {paper.section} · Fictional paper
          </p>
          <blockquote>{text}</blockquote>
          <p>{paper.context}</p>
        </Modal>
      )}
    </section>
  )
}

function Analysis({ example, choice, next, count }) {
  return (
    <div className="analysis" role="region" aria-label="Model review" tabIndex="-1">
      <div className="line">
        <h3>Illustrative model review</h3>
        {choice && (
          <span>
            Your call · <strong>{name(choice)}</strong>
          </span>
        )}
      </div>
      <div className="line start">
        <span>
          First pass <Badge type={example.first}>{name(example.first)}</Badge>
        </span>
        {example.second && (
          <>
            <ArrowRight size={16} />{' '}
            <span>
              Second pass <Badge type={example.second}>{name(example.second)}</Badge>
            </span>
          </>
        )}
      </div>
      <p>{example.reason}</p>
      <div className="reading">
        <strong>{example.mistake ? 'Where the model went wrong' : 'A closer reading'}</strong>
        <p>{example.reading}</p>
        <strong>One way to write it</strong>
        <p>{example.rewrite}</p>
      </div>
      {count === cases.length ? (
        <strong>All five examples explored. Revisit any case or reset your reviews.</strong>
      ) : (
        <button className="primary" onClick={next}>
          Next example <ArrowRight size={17} />
        </button>
      )}
    </div>
  )
}

export default function Review({ index, setIndex, reviews, setReviews }) {
  const [highlights, setHighlights] = useState(true)
  const [reset, setReset] = useState(false)
  const panel = useRef()
  const example = cases[index]
  const { choice, revealed } = reviews[example.id] || {}
  const count = Object.values(reviews).filter((review) => review.revealed).length
  const update = (change) => setReviews({ ...reviews, [example.id]: { choice, revealed, ...change } })
  function goTo(i) {
    setIndex(i)
    if (panel.current.getBoundingClientRect().top < 0) panel.current.scrollIntoView()
  }
  function advance() {
    const remaining = cases.map((_, n) => (index + n + 1) % cases.length)
    goTo(remaining.find((i) => !reviews[cases[i].id]?.revealed))
  }
  function reveal() {
    update({ revealed: true })
    requestAnimationFrame(() => {
      const analysis = panel.current?.querySelector('.analysis')
      analysis?.focus({ preventScroll: true })
      analysis?.scrollIntoView({ block: 'nearest' })
    })
  }
  return (
    <>
      <Title heading="Citation review">
        Read both fictional passages, then compare your judgment with the model’s.
      </Title>
      <div className="workspace">
        <aside className="queue card">
          <div className="line">
            <h2>Examples</h2>
            <span className="count">
              {count} / {cases.length} reviewed
            </span>
          </div>
          <div className="progress" aria-hidden="true">
            {cases.map(({ id }) => (
              <i key={id} className={reviews[id]?.revealed ? 'done' : ''} />
            ))}
          </div>
          <div className="case-list">
            {cases.map(({ title, field, id }, i) => {
              const Icon = subjects[i]
              return (
                <button key={id} aria-current={index === i ? 'true' : undefined} onClick={() => goTo(i)}>
                  <span className={'subject ' + id}>
                    <Icon size={23} />
                  </span>
                  <span>
                    <strong>{title}</strong>
                    <small>{field}</small>
                  </span>
                  {reviews[id]?.revealed ? (
                    <Check className="done" aria-label="Reviewed" />
                  ) : index === i ? (
                    <ChevronRight />
                  ) : null}
                </button>
              )
            })}
          </div>
          <button
            className="text-button"
            disabled={!Object.keys(reviews).length}
            onClick={() => setReset(true)}
          >
            <RotateCcw size={15} /> Reset reviews
          </button>
        </aside>

        <div className="viewer" ref={panel}>
          <div className="toolbar" aria-live="polite">
            <div className="line start">
              <span className="eyebrow">Case 0{index + 1}</span>
              <h2>{example.title}</h2>
              <select
                className="compact-queue"
                value={index}
                aria-label="Choose an example"
                onChange={(e) => goTo(Number(e.target.value))}
              >
                {cases.map(({ id, title }, i) => (
                  <option key={id} value={i}>
                    {reviews[id]?.revealed ? '✓ ' : ''}
                    {title}
                  </option>
                ))}
              </select>
            </div>
            <div className="line">
              <button
                className="toggle"
                aria-pressed={highlights}
                aria-label="Highlights"
                onClick={() => setHighlights(!highlights)}
              >
                <Highlighter size={16} />
                <span>Highlights</span>
                <i />
              </button>
              <Pager index={index} total={cases.length} onChange={goTo} item="case" />
            </div>
          </div>
          <article className="card comparison" key={example.id} aria-label={example.title}>
            <div className="passages">
              <Passage paper={example.claim} highlights={highlights} />
              <div className="bridge">
                <ArrowRight size={19} />
              </div>
              <Passage paper={example.source} highlights={highlights} isSource />
            </div>
            <section className="verdict">
              <h3>How well does the source support the claim?</h3>
              <div className="choices" role="group" aria-label="Your assessment">
                {choices.map(([code, title, Icon]) => (
                  <button
                    key={code}
                    aria-pressed={choice === code}
                    disabled={revealed}
                    onClick={() => update({ choice: choice === code ? undefined : code })}
                  >
                    <Icon size={18} />
                    {title}
                  </button>
                ))}
              </div>
              {!revealed && (
                <div className="line actions">
                  <span>
                    {choice ? 'Your call is ready to compare.' : 'You can also reveal without choosing.'}
                  </span>
                  <button className="primary" onClick={reveal}>
                    <Eye size={18} /> Reveal model review
                  </button>
                </div>
              )}
            </section>
            {revealed && <Analysis example={example} choice={choice} count={count} next={advance} />}
          </article>
          <div className="fineprint">
            <Info size={16} /> Illustrative data. Papers, passages and model responses are fictional.
            Reviews last until reload.
          </div>
          <button
            className="compact-reset text-button"
            onClick={() => setReset(true)}
            disabled={!Object.keys(reviews).length}
          >
            <RotateCcw size={15} /> Reset reviews ({count}/{cases.length})
          </button>
        </div>
      </div>
      {reset && (
        <Modal title="Reset all five examples?" close={() => setReset(false)}>
          <p>This clears your choices and hides the model reviews for this session.</p>
          <div className="line start">
            <button onClick={() => setReset(false)}>Cancel</button>
            <button
              className="primary"
              onClick={() => {
                setReviews({})
                goTo(0)
                setReset(false)
              }}
            >
              Reset all
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
