import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'

export default defineConfig({
  plugins: [vue(), {
    name: 'local-diagnosis-handoff',
    apply: 'serve',
    configureServer(server) {
      const file = resolve(server.config.root, '../.tools/b-handoff.json')
      server.middlewares.use('/__local/b-handoff', async (req, res) => {
        res.setHeader('Cache-Control', 'no-store')
        if (req.method !== 'GET' || req.headers['sec-fetch-site'] !== 'same-origin' ||
          !['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(req.socket.remoteAddress ?? '')) {
          res.writeHead(403).end()
          return
        }
        try {
          const data = await readFile(file)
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
