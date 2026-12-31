import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Loading, Pager, Title, label, number } from '../ui'
import { put, query, useGraph } from '../api'

function ReviewStatus({ item, reviewed, onChange }) {
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  async function change() {
    setSaving(true)
    setError('')
    try {
      await put(
        `citations/${item.source_id}/${item.target_id}/review-status` +
          query({ reviewed: !reviewed, reference_id: item.reference_id }),
      )
      onChange(!reviewed)
    } catch (e) {
      setError(e.message)
    } finally {
      setSaving(false)
    }
  }
  return (
    <div>
      <label className="check">
        <input type="checkbox" checked={!!reviewed} disabled={saving} onChange={change} /> Reviewed
      </label>
      {error && <span role="alert">{error}</span>}
    </div>
  )
}

function SecondPass({ summary }) {
  if (!summary) return <span>No check</span>
  return (
    <div className="outcomes">
      {summary.has_second_round && (
        <>
          <Badge type={summary.worst_category} />
          <small>
            {summary.contexts_with_second_round} of {summary.total_contexts} completed
          </small>
        </>
      )}
      {summary.failed_count > 0 && <Badge type="FAILED">Check failed ({summary.failed_count})</Badge>}
      {summary.skipped_count > 0 && <Badge>Skipped ({summary.skipped_count})</Badge>}
    </div>
  )
}

function Results({ citations, papers }) {
  const [tab, setTab] = useState('citations')
  const [search, setSearch] = useState('')
  const [categories, setCategories] = useState([])
  const [stage, setStage] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(0)
  const [size, setSize] = useState(25)
  const [sort, setSort] = useState('')
  const [reviews, setReviews] = useState({})
  const links = tab === 'citations'
  const options = [...new Set(citations.map((c) => c.classification || 'UNCLASSIFIED'))].sort()
  const items = (links ? citations : papers).filter((c) => {
    const fields = links
      ? [c.source_title, c.target_title, c.source_id, c.target_id, c.source_doi, c.target_doi]
      : [c.title, c.article_id, c.doi, ...(c.authors || [])]
    if (!fields.join(' ').toLowerCase().includes(search.trim().toLowerCase())) return false
    if (!links) return true
    if (categories.length && !categories.includes(c.classification || 'UNCLASSIFIED')) return false
    const reviewed = reviews[refKey(c)] ?? c.manually_reviewed
    if (status && !!reviewed !== (status === 'reviewed')) return false
    return !stage || c.second_round_summary?.[stage] > 0
  })
  if (links && sort)
    items.sort((a, b) =>
      sort === 'context_count' ? b[sort] - a[sort] : (a[sort] || '').localeCompare(b[sort] || ''),
    )
  const pages = Math.ceil(items.length / size)
  const current = Math.max(0, Math.min(page, pages - 1))
  const visible = items.slice(current * size, (current + 1) * size)
  function refKey(c) {
    return JSON.stringify([c.source_id, c.target_id, c.reference_id])
  }
  function change(setter, value) {
    setPage(0)
    setter(value)
  }
  function clear() {
    setSearch('')
    setCategories([])
    setStage('')
    setStatus('')
    setPage(0)
  }
  return (
    <section className="card box">
      <div className="line start">
        <button
          aria-pressed={links}
          onClick={() => {
            clear()
            setTab('citations')
          }}
        >
          Citations ({number(citations.length)})
        </button>
        <button
          aria-pressed={!links}
          onClick={() => {
            clear()
            setTab('papers')
          }}
        >
          Flagged papers ({number(papers.length)})
        </button>
      </div>
      <p>
        {links
          ? 'First pass shows the first context. Second pass shows the highest-priority completed label and any unresolved checks.'
          : 'At least two flagged contexts in one paper. These model labels need human review.'}
      </p>
      <div className="filters">
        <input
          type="search"
          placeholder="Search title, DOI or ID"
          aria-label="Search"
          value={search}
          onChange={(e) => change(setSearch, e.target.value)}
        />
        {links && (
          <>
            <details>
              <summary>First pass ({categories.length || 'all'})</summary>
              <div className="card">
                {options.map((c) => (
                  <label key={c} className="check">
                    <input
                      type="checkbox"
                      checked={categories.includes(c)}
                      onChange={(e) =>
                        change(
                          setCategories,
                          e.target.checked ? [...categories, c] : categories.filter((k) => k !== c),
                        )
                      }
                    />
                    {label(c)}
                  </label>
                ))}
              </div>
            </details>
            <select
              aria-label="Second pass"
              value={stage}
              onChange={(e) => change(setStage, e.target.value)}
            >
              <option value="">All checks</option>
              <option value="has_second_round">Completed</option>
              <option value="failed_count">Check failed</option>
              <option value="skipped_count">Skipped</option>
            </select>
            <select
              aria-label="Review status"
              value={status}
              onChange={(e) => change(setStatus, e.target.value)}
            >
              <option value="">All reviews</option>
              <option value="reviewed">Reviewed</option>
              <option value="open">Unreviewed</option>
            </select>
            <select aria-label="Sort by" value={sort} onChange={(e) => change(setSort, e.target.value)}>
              <option value="">Newest first</option>
              <option value="context_count">Most contexts</option>
              <option value="source_title">Citing title</option>
              <option value="target_title">Reference title</option>
              <option value="classification">First pass</option>
            </select>
          </>
        )}
        <button onClick={clear}>Clear filters</button>
      </div>
      <div className="line pagination">
        {number(items.length)} results{' '}
        {links && (
          <>
            {' '}
            · {new Set(items.map((c) => c.source_id)).size} citing papers ·{' '}
            {new Set(items.map((c) => c.target_id)).size} cited papers
          </>
        )}
        <div className="line">
          <select
            aria-label="Page size"
            value={size}
            onChange={(e) => change(setSize, Number(e.target.value))}
          >
            {[10, 25, 50].map((n) => (
              <option value={n} key={n}>
                {n} per page
              </option>
            ))}
          </select>
          {pages > 1 && <Pager index={current} total={pages} onChange={setPage} item="page" />}
        </div>
      </div>
      {!visible.length && (
        <p>
          {citations.length
            ? 'No matches. Try clearing filters or switching views.'
            : 'No qualified citations yet. Run graph construction and retrieve evidence first.'}
        </p>
      )}
      {links
        ? visible.map((c) => (
            <div className="result" key={refKey(c)}>
              <Link
                to={`/citation/${c.source_id}/${c.target_id}` + query({ reference_id: c.reference_id })}
              >
                <small>
                  Citing · eLife.{c.source_id} · {c.source_year} · {c.context_count}{' '}
                  {c.context_count === 1 ? 'context' : 'contexts'}
                </small>
                {c.source_title || 'Untitled'}
                <small>
                  Cited · eLife.{c.target_id} · {c.target_year}
                </small>
                {c.target_title || 'Untitled'}
              </Link>
              <div>
                <small>First pass</small>
                {c.data_error ? (
                  <Badge type="FAILED">Unreadable data</Badge>
                ) : (
                  <Badge type={c.classification} />
                )}
              </div>
              <div>
                <small>Second pass</small>
                <SecondPass summary={c.second_round_summary} />
              </div>
              {!c.data_error && (
                <ReviewStatus
                  item={c}
                  onChange={(value) => setReviews((prev) => ({ ...prev, [refKey(c)]: value }))}
                  reviewed={reviews[refKey(c)] ?? c.manually_reviewed}
                />
              )}
            </div>
          ))
        : visible.map((p) => (
            <div className="result paper-result" key={p.article_id}>
              <Link to={'/problematic-paper/' + p.article_id}>
                {p.title || 'Untitled'}
                <small>
                  eLife.{p.article_id} · {p.authors?.join(', ')}
                </small>
              </Link>
              <span>{p.problematic_count} flags</span>
              <Badge type={p.impact_assessment} />
            </div>
          ))}
    </section>
  )
}

export default function CitationList() {
  const { data, ...load } = useGraph('citations', 'stats', 'problematic-papers')
  return (
    <>
      <Title heading="Local graph">
        {data
          ? `${number(data[1].qualified_citations)} qualified citations · ${number(data[1].classified_citations)} classified · ${number(data[1].total_contexts)} contexts`
          : 'Review your local eLife citation graph.'}
      </Title>
      {data ? <Results citations={data[0].citations} papers={data[2]} /> : <Loading {...load} />}
    </>
  )
}
