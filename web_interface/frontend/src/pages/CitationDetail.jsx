import { useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { Article, Back, Badge, Loading, label } from '../ui'
import { categories, put, query, useGraph } from '../api'

function Annotation({ context, endpoint, reference_id }) {
  const saved = context.classification || {}
  const [category, setCategory] = useState(saved.user_classification || '')
  const [comment, setComment] = useState(saved.user_comment || '')
  const [status, setStatus] = useState('')
  const [saving, setSaving] = useState(false)
  const id = { instance_id: context.instance_id, reference_id }
  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setStatus('')
    try {
      await put(endpoint + '/review' + query(id), { classification: category, comment })
      setStatus('Review saved')
    } catch (error) {
      setStatus('Could not confirm save. ' + error.message)
    } finally {
      setSaving(false)
    }
  }
  return (
    <form onSubmit={save} onChange={() => setStatus('Unsaved changes')}>
      <label>
        Your classification
        <select disabled={saving} value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">No override</option>
          {categories.map((c) => (
            <option value={c} key={c}>
              {label(c)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Reviewer notes
        <textarea
          disabled={saving}
          rows={3}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </label>
      <div className="line start">
        <button className="primary" disabled={saving || id.instance_id == null}>
          {saving ? 'Saving…' : 'Save review'}
        </button>
        <span role="status">{status}</span>
      </div>
    </form>
  )
}

function Evidence({ segments = [] }) {
  if (!segments?.length) return <p>No passages retrieved.</p>
  return segments.map((segment, i) => (
    <details key={i} open={i === 0}>
      <summary>
        {segment.section || 'Unknown section'}{' '}
        {Number.isFinite(segment.similarity_score) &&
          ' · Similarity ' + segment.similarity_score.toFixed(3)}
      </summary>
      <p>{segment.text || (typeof segment === 'string' && segment)}</p>
      {segment.paragraph_context && segment.paragraph_context !== segment.text && (
        <p>{segment.paragraph_context}</p>
      )}
    </details>
  ))
}

function Claim({ context }) {
  const { context_text: text, in_text_citation: anchor, citation_sentence: sentence } = context
  // Only emphasize a unique match in the focal sentence. Two mentions can
  // have the same author and year but be used to support different claims.
  const focus = sentence && text?.includes(sentence) ? sentence : text
  if (
    !anchor ||
    !focus ||
    text.indexOf(focus) !== text.lastIndexOf(focus) ||
    !focus.includes(anchor) ||
    focus.indexOf(anchor) !== focus.lastIndexOf(anchor)
  )
    return <blockquote>{text}</blockquote>
  const start = text.indexOf(focus) + focus.indexOf(anchor)
  return (
    <blockquote>
      {text.slice(0, start)}
      <mark>{anchor}</mark>
      {text.slice(start + anchor.length)}
    </blockquote>
  )
}

function Assessment({ check, second }) {
  const failed =
    ['FAILED', 'SKIPPED'].includes(check?.determination) || check?.category === 'EVAL_FAILED'
  const history = check?.failure_history || []
  return (
    <div>
      <h3>{second ? 'Second pass' : 'First pass'}</h3>
      {failed ? (
        <p>
          <Badge type={check.determination || 'FAILED'}>
            {check.determination === 'SKIPPED' ? 'Skipped' : 'Check failed'}
          </Badge>
          {second && ' Eligible for retry. No second-pass judgment.'}
        </p>
      ) : !check?.category ? (
        <p>No judgment recorded.</p>
      ) : (
        <>
          <div className="line start">
            <Badge type={check.category} />
            {check.determination && (
              <Badge>
                {check.determination === 'CORRECTED' ? 'Revised' : label(check.determination)}
              </Badge>
            )}
            {Number.isFinite(check.confidence) && (
              <small>Model confidence {Math.round(check.confidence * 100)}%</small>
            )}
          </div>
          {check.recommendation && <p>{label(check.recommendation)}</p>}
          <p>{check.user_overview || check.justification}</p>
          {check.model_used && <small>Model · {check.model_used}</small>}
          {check.key_findings?.length > 0 && (
            <ul>
              {check.key_findings.map((item, i) => (
                <li key={i}>{item}</li>
              ))}
            </ul>
          )}
          {check.detailed_explanation && (
            <details>
              <summary>Detailed analysis</summary>
              <p>{check.detailed_explanation}</p>
            </details>
          )}
          {check.evidence_quality && (
            <p>
              Evidence score {check.evidence_quality.quality_score} ·{' '}
              {check.evidence_quality.section_diversity} sections ·{' '}
              {check.evidence_quality.high_priority_segments} methods/results passages
            </p>
          )}
        </>
      )}
      {history.length > 0 && (
        <p>
          {history.length} earlier failed {history.length === 1 ? 'attempt' : 'attempts'}
        </p>
      )}
    </div>
  )
}

export default function CitationDetail() {
  const { sourceId, targetId } = useParams()
  const [params] = useSearchParams()
  const reference_id = params.get('reference_id')
  const endpoint = `citations/${encodeURIComponent(sourceId)}/${encodeURIComponent(targetId)}`
  const { data, ...load } = useGraph(endpoint + query({ reference_id }))
  if (!data)
    return (
      <>
        <Back />
        <Loading {...load} />
      </>
    )
  const [{ source, target, contexts, second_round_summary: summary }] = data
  return (
    <>
      <Back />
      <h1>Citation detail</h1>
      <div className="card box pair">
        <div>
          <h3>Citing paper</h3>
          <Article item={source} />
        </div>
        <div>
          <h3>Cited paper</h3>
          <Article item={target} />
        </div>
      </div>
      {summary && (
        <div className="note">
          <h3>
            {summary.contexts_with_second_round} of {summary.total_contexts} second-pass checks completed
          </h3>
          <p>
            {summary.confirmed_count} confirmed · {summary.corrected_count} revised ·{' '}
            {summary.failed_count} failed · {summary.skipped_count} skipped
          </p>
          <p>
            Model recommendations · {summary.accurate_count} accurate · {summary.needs_review_count} need
            review · {summary.misrepresentation_count} misrepresentation
          </p>
        </div>
      )}
      {!contexts.length && <p>No contexts recorded.</p>}
      {contexts.map((context, i) => (
        <section key={reference_id + ':' + i} className="card box context">
          <h2>
            Context {context.instance_id ?? i + 1} · {context.section || 'Unknown section'}
          </h2>
          <div className="pair">
            <div>
              <h3 className="claim-title">Citing passage</h3>
              <Claim context={context} />
            </div>
            <div>
              <h3 className="evidence-title">Source evidence</h3>
              <Evidence segments={context.evidence_segments} />
              {!!context.second_round?.enhanced_evidence?.length && (
                <details>
                  <summary>Expanded evidence</summary>
                  <Evidence segments={context.second_round.enhanced_evidence} />
                </details>
              )}
            </div>
          </div>
          <div className="pair">
            <Assessment check={context.classification} />
            <Assessment check={context.second_round} second />
          </div>
          <Annotation {...{ context, endpoint, reference_id }} />
        </section>
      ))}
    </>
  )
}
