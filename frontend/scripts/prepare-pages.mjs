import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { lstat, mkdir, readFile, readdir, writeFile } from 'node:fs/promises'

// GitHub Pages gets one self-contained file. Never copy dist/, public/ or the repository.
const source = (await readFile('offline/DA-Agent.html', 'utf8')).replaceAll('\r\n', '\n')
const backendReference = /X-Admin-Token|api[_-]?key|VITE_API_BASE_URL|\/api\/(?:model-configs|models|cases|tasks)|https?:\/\/(?:localhost|127\.|10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)/i
assert.ok(!backendReference.test(source), 'Found a backend reference in the public demo.')
const samples = JSON.parse(source.match(/<script type="application\/json" id="da-samples">([^<]+)<\/script>/)?.[1] ?? 'null')
assert.deepEqual(Object.keys(samples).sort(), ['air', 'cases', 'orders', 'retail'])
assert.deepEqual(samples.cases.map(item => item.id).sort(), ['air', 'orders', 'retail'])

const scripts = [...source.matchAll(/<script type="module">([\s\S]*?)<\/script>/g)]
assert.equal(scripts.length, 1, 'Expected one inline application module')
const hash = createHash('sha256').update(scripts[0][1]).digest('base64')
const policy = [
  "default-src 'none'", "connect-src 'none'", "base-uri 'none'", "form-action 'none'",
  "img-src data: blob:", "font-src data:", "style-src 'unsafe-inline'", "script-src 'sha256-" + hash + "'",
].join('; ')
const head = '<meta http-equiv="Content-Security-Policy" content="' + policy + '">'
const html = source.replace('<head>', '<head>\n    ' + head)
assert.ok(html.includes(head))
await mkdir('pages', { recursive: true })
assert.ok((await lstat('pages')).isDirectory(), 'Expected a regular directory for Pages')
for (const file of await readdir('pages', { withFileTypes: true })) {
  assert.ok(file.name === 'index.html' && file.isFile(), 'Unexpected file in the Pages output directory')
}
await writeFile('pages/index.html', html)
console.log('Public demo ready in pages/index.html (' + Buffer.byteLength(html) + ' bytes)')
