import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { viteSingleFile } from 'vite-plugin-singlefile'
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'

// The download includes only the example routes and the archived summary.
// Bundle the font and runtime licenses with the file, even when copied alone.
function exportExplorer() {
  const sources = [
    '@fontsource-variable/dm-sans',
    '@fontsource-variable/source-serif-4',
    'lucide-react',
    'react',
    'react-dom',
    'scheduler',
    'react-router',
    'react-router-dom',
    '@remix-run/router',
  ]
  return {
    name: 'export-explorer',
    apply: 'build',
    writeBundle({ dir }) {
      const notices = sources.map((name) => {
        const ext = name.includes('router') ? '.md' : ''
        return name + '\n' + readFileSync('node_modules/' + name + '/LICENSE' + ext, 'utf8')
      })
      const html = readFileSync(dir + '/index.html', 'utf8')
      mkdirSync('../../docs', { recursive: true })
      writeFileSync('../../docs/explorer.html', html + '\n<!--\n' + notices.join('\n') + '\n-->\n')
    },
  }
}

export default defineConfig(({ mode }) => ({
  plugins: [react(), ...(mode === 'offline' ? [viteSingleFile(), exportExplorer()] : [])],
  build: { outDir: mode === 'offline' ? 'dist/offline' : 'dist' },
  server: { port: 3000, strictPort: true },
}))
