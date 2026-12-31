import {
  BrowserRouter,
  HashRouter,
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom'
import { useEffect, useState } from 'react'
import { BookOpen, ChartColumn, Database, PanelsTopLeft } from 'lucide-react'
import { Mark } from './Artwork'
import { repo } from './ui'
import Review from './pages/Review'
import { Archive, Method } from './pages/Research'
import CitationList from './pages/CitationList'
import CitationDetail from './pages/CitationDetail'
import ProblematicPaperDetail from './pages/ProblematicPaperDetail'
import './styles.css'

const offline = import.meta.env.MODE === 'offline'
const Router = offline ? HashRouter : BrowserRouter

function Workspace() {
  const { pathname } = useLocation()
  const [reviews, setReviews] = useState({})
  const [index, setIndex] = useState(0)
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])
  return (
    <>
      <a
        className="skip"
        href="#content"
        onClick={(event) => {
          event.preventDefault()
          document.getElementById('content').focus()
        }}
      >
        Skip to content
      </a>
      <header>
        <div className="wrap">
          <Link className="brand" to="/">
            <Mark />
            Citation Fidelity Signal
          </Link>
          <nav aria-label="Main">
            <NavLink to="/">
              <PanelsTopLeft />
              Review
            </NavLink>
            <NavLink to="/archive">
              <ChartColumn />
              Run data
            </NavLink>
            <NavLink to="/method">
              <BookOpen />
              Method
            </NavLink>
          </nav>
          <div className="tools">
            {!offline && (
              <NavLink to="/graph" className="graph-link">
                <Database /> Local graph
              </NavLink>
            )}
            <a
              className="github"
              href={repo}
              target="_blank"
              rel="noreferrer"
              aria-label="View on GitHub"
            >
              <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M12 .7A11.55 11.55 0 0 0 8.35 23.2c.58.1.79-.25.79-.56v-2.15c-3.23.7-3.91-1.37-3.91-1.37-.52-1.35-1.29-1.71-1.29-1.71-1.05-.72.08-.71.08-.71 1.16.08 1.78 1.19 1.78 1.19 1.03 1.77 2.71 1.26 3.37.97.1-.75.4-1.26.74-1.55-2.59-.29-5.3-1.29-5.3-5.73 0-1.27.45-2.3 1.19-3.12-.12-.29-.52-1.48.11-3.08 0 0 .98-.31 3.19 1.19a11 11 0 0 1 5.82 0C17.14 5.07 18.1 5.38 18.1 5.38c.64 1.6.24 2.79.12 3.08.74.82 1.19 1.85 1.19 3.12 0 4.46-2.72 5.43-5.31 5.72.42.36.79 1.07.79 2.16v3.18c0 .31.21.67.8.56A11.55 11.55 0 0 0 12 .7Z" />
              </svg>
            </a>
          </div>
        </div>
      </header>
      <main className="wrap" id="content" tabIndex="-1">
        <Routes>
          <Route path="/" element={<Review {...{ reviews, setReviews, index, setIndex }} />} />
          <Route path="/archive" element={<Archive />} />
          <Route path="/method" element={<Method />} />
          {!offline && (
            <>
              <Route path="/graph" element={<CitationList />} />
              <Route path="/citation/:sourceId/:targetId" element={<CitationDetail key={pathname} />} />
              <Route
                path="/problematic-paper/:article_id"
                element={<ProblematicPaperDetail key={pathname} />}
              />
            </>
          )}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  )
}

export default function App() {
  return (
    <Router future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Workspace />
    </Router>
  )
}
