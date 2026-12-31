import { useEffect, useState } from 'react'

export const categories = [
  'SUPPORT',
  'CONTRADICT',
  'NOT_SUBSTANTIATE',
  'OVERSIMPLIFY',
  'IRRELEVANT',
  'MISQUOTE',
  'INDIRECT',
  'ETIQUETTE',
]
export const query = (fields) => {
  const values = Object.entries(fields).filter(([, v]) => v != null)
  return values.length ? '?' + new URLSearchParams(values) : ''
}

export async function api(endpoint, options = {}) {
  const response = await fetch('http://127.0.0.1:8000/api/' + endpoint, options).catch((error) => {
    if (error.name === 'AbortError') throw error
    throw new Error(
      'Can’t reach the local API. Start Neo4j and run ./web_interface/start_backend.sh, then try again.',
    )
  })
  const data = await response.json()
  if (!response.ok)
    throw new Error(
      typeof data.detail === 'string' ? data.detail : 'Check your local graph and try again.',
    )
  return data
}

export function put(endpoint, body) {
  return api(endpoint, {
    method: 'PUT',
    ...(body && {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  })
}

// Abort outdated reads when changing references. Updates are always explicit.
export function useGraph(...endpoints) {
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState({})
  const key = JSON.stringify(endpoints)
  useEffect(() => {
    const controller = new AbortController()
    setState({})
    Promise.all(JSON.parse(key).map((path) => api(path, { signal: controller.signal })))
      .then((data) => setState({ data, key }))
      .catch((error) => {
        if (!controller.signal.aborted) setState({ error, key })
      })
    return () => controller.abort()
  }, [key, attempt])
  return {
    ...(key === state.key ? state : {}),
    retry: () => setAttempt((n) => n + 1),
  }
}
