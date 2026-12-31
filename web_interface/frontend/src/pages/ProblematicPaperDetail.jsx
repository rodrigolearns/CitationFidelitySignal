import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Article, Back, Badge, Loading, Modal, label } from '../ui'
import { api, put, query, useGraph } from '../api'

// Classic and reference-centric reports evolved different nested schemas.
// Show the complete saved report, including fields added by later model runs.
function Report({ value }) {
  if (value == null || value === '') return null
  if (Array.isArray(value))
    return value.map((item, i) => (
      <div key={i} className="report-item">
        <Report value={item} />
      </div>
    ))
  if (typeof value !== 'object') return <p>{String(value)}</p>
  return Object.entries(value).map(([field, content]) => {
    if (content == null || content === '' || content.length === 0) return null
    if (typeof content !== 'object')
      return (
        <div key={field}>
          <strong>{label(field)}</strong>
          <Report value={content} />
        </div>
      )
    return (
      <details key={field} open={['synthesis', 'phase_b_analysis'].includes(field)}>
        <summary>{label(field)}</summary>
        <Report value={content} />
      </details>
    )
  })
}

function PaperNotes({ saved, endpoint, draft, setDraft }) {
  const notes = draft ?? saved
  const [saving, setSaving] = useState(false)
  const [status, setStatus] = useState('')
  async function save() {
    setSaving(true)
    try {
      await put(endpoint + '/neo-notes', { notes })
      setStatus('Notes saved')
    } catch (e) {
      setStatus(e.message)
    } finally {
      setSaving(false)
    }
  }
  return (
    <div className="box card">
      <label>
        Reference review notes
        <textarea
          disabled={saving}
          rows={3}
          value={notes}
          onChange={(e) => {
            setDraft(e.target.value)
            setStatus('Unsaved changes')
          }}
        />
      </label>
      <div className="line start">
        <button onClick={save} disabled={saving}>
          Save notes
        </button>
        <span role="status">
          {status || (draft != null && draft !== saved ? 'Unsaved changes' : '')}
        </span>
      </div>
    </div>
  )
}

export default function ProblematicPaperDetail() {
  const { article_id } = useParams()
  const endpoint = 'problematic-paper/' + encodeURIComponent(article_id)
  const { data, ...load } = useGraph(endpoint, 'health')
  const [neo, setNeo] = useState(false)
  const [draft, setDraft] = useState(null)
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (!data)
    return (
      <>
        <Back />
        <Loading {...load} />
      </>
    )
  const [paper, health] = data
  const report = neo ? paper.neo_impact_analysis : paper.impact_analysis
  const scope = neo ? 'reference' : 'citation'

  async function run() {
    setConfirm(false)
    setBusy(true)
    setError('')
    try {
      await api(endpoint + (neo ? '/neo-analyze' : '/analyze'), {
        method: 'POST',
        headers: { 'X-Confirm-Provider-Use': 'true' },
      })
      load.retry()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <Back />
      <h1>Paper review</h1>
      <div className="box card">
        <Article item={{ ...paper, id: article_id, year: paper.pub_year }} />
      </div>
      <section className="box card">
        <h2>Impact assessment</h2>
        <div className="line start">
          <button aria-pressed={!neo} disabled={busy} onClick={() => setNeo(false)}>
            By citation
          </button>
          <button aria-pressed={neo} disabled={busy} onClick={() => setNeo(true)}>
            By reference
          </button>
        </div>
        {report ? (
          <div className="report">
            <p>Saved {neo ? paper.neo_analyzed_at : paper.analyzed_at}</p>
            <Report value={report} />
          </div>
        ) : (
          <p>No {scope} analysis saved.</p>
        )}
        {busy ? (
          <p role="status">
            Waiting for the provider. This can take several minutes. Leaving the page won’t cancel the
            request.
          </p>
        ) : health.provider_configured ? (
          <button className="primary" onClick={() => setConfirm(true)}>
            Run {scope} analysis…
          </button>
        ) : (
          <p>To run a new analysis, configure the {health.provider} key in .env and restart the API.</p>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
      <PaperNotes
        draft={draft}
        setDraft={setDraft}
        saved={paper.neo_reviewer_notes || ''}
        endpoint={endpoint}
      />
      <section className="box card">
        <h2>Flagged contexts ({paper.problematic_citations.length})</h2>
        {paper.problematic_citations.map((c, i) => (
          <details key={i}>
            <summary>
              {c.target_title || 'eLife.' + c.target_id} · {label(c.classification)}
            </summary>
            <Article
              item={{
                id: c.target_id,
                title: c.target_title,
                authors: c.target_authors,
                year: c.target_year,
                doi: c.target_doi,
              }}
            />
            <blockquote>{c.context}</blockquote>
            <p>{c.justification}</p>
            <Link
              to={`/citation/${article_id}/${c.target_id}` + query({ reference_id: c.reference_id })}
            >
              Compare passages →
            </Link>
          </details>
        ))}
      </section>
      {confirm && (
        <Modal title={'Run paid ' + scope + ' analysis?'} close={() => setConfirm(false)}>
          <p>
            This sends article text and citation data to {health.provider}, can incur API charges and
            replaces the previous {scope} report on success.
          </p>
          <div className="line start">
            <button onClick={() => setConfirm(false)}>Cancel</button>
            <button className="primary" onClick={run}>
              Confirm paid analysis
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
