import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'

// The local manifest explicitly approves each exported file by name and
// checksum. Never enumerate the archive or serve the directory itself.
async function historyBatch(root: string, backend: string, ids: string[]) {
  const dir = resolve(root, '../.tools/result-history')
  const manifest = JSON.parse(await readFile(resolve(dir, 'history.local.json'), 'utf8'))
  if (manifest.backend !== backend) return
  const records = await Promise.all(Object.entries(manifest.files).map(async ([name, checksum]) => {
    if (!/^[a-zA-Z0-9_-]+\.json$/.test(name)) throw Error('Invalid result filename')
    const file = await readFile(resolve(dir, 'saved-results', name))
    if (createHash('sha256').update(file).digest('hex') !== checksum) throw Error('Result checksum mismatch')
    const record = JSON.parse(file.toString('utf8'))
    if (!ids.includes(record.target.datasetId)) throw Error('Unexpected dataset')
    return record
  }))
  if (!records.length) return
  const source = JSON.stringify({ backend, records })
  const digest = createHash('sha256').update(source).digest('hex')
  return { fileName: 'assets/da-history-' + digest + '.json', source }
}

// Pin the exact B summary (b9a03c3). Expose only aggregate decisions and
// stable local aliases. No original IDs, requests, costs or judge logs.
function localBaseline(): Plugin {
  let payload = ''
  return {
    name: 'local-dca-baseline',
    apply: (_, env) => !env.isPreview,
    async configResolved(config) {
      if (config.command === 'build' && (config.build.write || process.env.DA_LAN_HISTORY !== '1')) return
      if (config.command === 'serve' && config.server.host &&
        !['localhost', '127.0.0.1', '::1'].includes(String(config.server.host))) return
      try {
        const file = await readFile(resolve(config.root, '../.tools/b-full117-eval.local.json'))
        if (createHash('sha256').update(file).digest('hex') !== '93be01abedd1f07735f8498bd89a5c6d168ee525c32e1316316c7b4dbc9395df') {
          throw Error('Unexpected baseline')
        }
        const { by_case, by_hint, by_platform, by_platform_hint, overall, generated_at, stamp, test_stamp,
          test_model_id, judge_model, total_units, expected_units, completed_units, missing_units } = JSON.parse(file.toString('utf8'))
        const rows = Object.keys(by_case).sort().map((id, i) => {
          const { platform, hints } = by_case[id]
          return ['B-' + String(i + 1).padStart(3, '0'), { platform, hints }]
        })
        payload = JSON.stringify({ by_case: Object.fromEntries(rows), by_hint, by_platform, by_platform_hint, overall,
          generated_at, stamp, test_stamp, test_model_id, judge_model, total_units, expected_units, completed_units,
          missing_units }).replaceAll('<', '\\u003c')
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') config.logger.warn('基线汇总校验失败，未载入该批次。')
      }
    },
    transformIndexHtml() {
      if (payload) return [{ tag: 'script', attrs: { id: 'da-benchmark', type: 'application/json' }, children: payload }]
    },
  }
}

// Only the local dev server and the temporary in-memory LAN site get the
// uploaded sample IDs. Keep normal builds, Pages and the offline file portable.
function uploadedSamples(): Plugin {
  let ids: string[] = []
  let lanBuild = false
  let batch: Awaited<ReturnType<typeof historyBatch>>
  return {
    name: 'uploaded-dca-samples',
    apply: (_, env) => !env.isPreview,
    async configResolved(config) {
      if (config.command === 'build' && config.build.write) return
      const backend = config.env.VITE_API_BASE_URL
      if (!backend) return
      try {
        const file = resolve(config.root, '../.tools/dca-bench.local.json')
        const data = JSON.parse(await readFile(file, 'utf8'))
        if (data.backend !== backend.replace(/\/+$/, '')) return
        const values = [data.water, data.A, data.AAL]
        if (new Set(values).size === 3 && values.every(v => typeof v === 'string' && /^ds_[a-f0-9]{32}$/.test(v))) {
          ids = values
        }
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') config.logger.warn('无法读取 DCA-Bench 样例目录。')
      }
      lanBuild = config.command === 'build' && process.env.DA_LAN_HISTORY === '1'
      if (!ids.length || (config.command === 'build' && !lanBuild)) return
      try {
        batch = await historyBatch(config.root, backend.replace(/\/+$/, ''), ids)
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') config.logger.warn('历史结果校验失败，未载入该批文件。')
      }
    },
    configureServer(server) {
      if (!batch) return
      const { fileName, source } = batch
      server.middlewares.use((req, res, next) => {
        if (req.url !== '/' + fileName) return next()
        res.setHeader('Cache-Control', 'private, no-store')
        res.setHeader('Cross-Origin-Resource-Policy', 'same-origin')
        if (req.method !== 'GET' || req.headers['sec-fetch-site'] !== 'same-origin' ||
          !['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(req.socket.remoteAddress ?? '')) {
          res.writeHead(403).end()
          return
        }
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' }).end(source)
      })
    },
    buildStart() {
      if (lanBuild && batch) this.emitFile({ type: 'asset', ...batch })
    },
    transformIndexHtml() {
      if (!ids.length) return
      const tags = [{ tag: 'meta', attrs: { name: 'da-dca-samples', content: ids.join(',') } }]
      if (batch) tags.push({ tag: 'meta', attrs: { name: 'da-history', content: '/' + batch.fileName } })
      return tags
    },
  }
}

export default defineConfig({
  plugins: [vue(), uploadedSamples(), localBaseline(), {
    name: 'local-handoffs',
    apply: 'serve',
    configureServer(server) {
      const files = new Map([
        ['/b-handoff', 'b-handoff.json'],
        ['/dca-tasks', 'dca-tasks.local.json'],
      ])
      server.middlewares.use('/__local', async (req, res) => {
        const name = files.get(req.url ?? '')
        if (!name) return res.writeHead(404).end()
        res.setHeader('Cache-Control', 'no-store')
        if (req.method !== 'GET' || req.headers['sec-fetch-site'] !== 'same-origin' ||
          !['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(req.socket.remoteAddress ?? '')) {
          res.writeHead(403).end()
          return
        }
        try {
          const data = await readFile(resolve(server.config.root, '../.tools', name))
          res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' }).end(data)
        } catch { res.writeHead(404).end() }
      })
    },
  }],
  server: { port: 5173, strictPort: true },
  optimizeDeps: {
    include: ['echarts/core', 'echarts/charts', 'echarts/components', 'echarts/renderers'],
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [{ name: 'chart-renderer', test: /[\\/]node_modules[\\/]zrender[\\/]/ }],
        },
      },
    },
  },
})
