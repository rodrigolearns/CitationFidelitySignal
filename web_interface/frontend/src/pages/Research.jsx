import { ArrowUpRight, ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Title, label, repo, number } from '../ui'
import stats from '../../../../backups/run_1_baseline_20260115_224903/results/pipeline_stats.json'

const archivePath = 'backups/run_1_baseline_20260115_224903/results/pipeline_stats.json'
const total = stats.second_round_total
const percent = (count) => ((100 * count) / total).toFixed(1) + '%'

function Distribution({ heading, description, values }) {
  return (
    <section className="card chart">
      <h2>{heading}</h2>
      <p>{description}</p>
      <ul>
        {Object.entries(values)
          .sort((a, b) => b[1] - a[1])
          .map(([key, count]) => (
            <li key={key}>
              <span>{label(key)}</span>
              <div className="bar">
                <i style={{ width: percent(count) }} />
              </div>
              <strong>{number(count)}</strong>
              <span>{percent(count)}</span>
            </li>
          ))}
      </ul>
    </section>
  )
}

export function Archive() {
  return (
    <>
      <Title heading="Run data">
        January 2026 · Archived eLife graph · Model outputs without human validation
      </Title>
      <div className="stats">
        {[
          [stats.total_articles, 'Articles'],
          [stats.total_citations, 'Citation links'],
          [stats.total_contexts, 'In-text contexts'],
          [total, 'Second-pass records'],
        ].map(([value, name]) => (
          <div key={name}>
            <strong>{number(value)}</strong>
            {name}
          </div>
        ))}
      </div>
      <div className="research">
        <div>
          <Distribution
            heading="Did the assessment change?"
            description="How the model described its second assessment relative to its first."
            values={stats.determination_distribution}
          />
          <div className="note">
            <h3>{percent(stats.determination_distribution.CORRECTED)} marked as revisions</h3>
            <p>
              Any category can change. A model could revise “contradict” to “oversimplify” and still flag
              the passage. The aggregate does not say how many revisions ended in support.
            </p>
          </div>
        </div>
        <Distribution
          heading="What label did it assign?"
          description="Final categories for the same set of records."
          values={stats.second_round_categories}
        />
      </div>
      <div className="caveat">
        <h2>How to read this snapshot</h2>
        <p>
          One citation link can contain several contexts. The first-pass categories cover{' '}
          {number(Object.values(stats.classification_distribution).reduce((a, b) => a + b, 0))} contexts.
          Only selected cases went to a second pass. Earlier code could record failed checks as
          confirmed, and this file has no failure history. Neither chart measures accuracy or the
          prevalence of citation errors.
        </p>
        <a href={repo + '/blob/main/' + archivePath} target="_blank" rel="noreferrer">
          View archived JSON <ArrowUpRight size={16} />
        </a>
      </div>
    </>
  )
}

const steps = [
  [
    'Build the citation graph',
    'Parse eLife XML, match references between articles and preserve each place where a reference appears. One paper can cite the same source several times.',
  ],
  [
    'Retrieve and screen',
    'Rank passages in the cited paper using keyword overlap and semantic similarity. A first model reads the citing context alongside retrieved evidence and assigns a label. A high retrieval score can also surface a contradiction.',
  ],
  [
    'Check flagged passages',
    'A second pass can read additional evidence and revise the initial decision. A failed check stays separate and can be retried. Agreement between models still needs scrutiny.',
  ],
  [
    'Inspect the distribution',
    'Count completed judgments separately from failed and skipped checks. Report how often the model changed its mind. Measuring accuracy would require independent human labels.',
  ],
  [
    'Review the paper',
    'Read across flagged contexts or group them by reference. Inspect the sources, record your own classification and leave notes for the next reviewer.',
  ],
]

export function Method() {
  return (
    <>
      <Title heading="Method">
        How the research pipeline follows an in-text citation back to its source.
      </Title>
      <div className="research method">
        <ol className="card">
          {steps.map(([name, text], i) => (
            <li key={name}>
              <span className="eyebrow">0{i + 1}</span>
              <div>
                <h2>{name}</h2>
                <p>{text}</p>
              </div>
            </li>
          ))}
        </ol>
        <div>
          <section className="note">
            <h2>What would count as support?</h2>
            <p>
              First identify what the author is citing. A methods citation needs a matching procedure. A
              causal claim needs evidence that goes beyond an association.
            </p>
            <p>
              Check who was studied, what was measured and which qualifications survived the paraphrase.
            </p>
            <Link to="/">
              Try five fictional examples <ArrowRight size={16} />
            </Link>
          </section>
          <div className="caveat">
            <h2>Where it can go wrong</h2>
            <p>
              Matching can miss a reference. Retrieval can leave out decisive evidence. Both model passes
              can share a mistake. Check the original papers before drawing conclusions about the
              research or its authors.
            </p>
            <Link to="/archive">
              Explore the archived run <ArrowRight size={16} />
            </Link>
          </div>
        </div>
      </div>
    </>
  )
}
