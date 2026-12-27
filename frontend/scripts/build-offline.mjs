import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'

// Only ship the three synthetic fixtures. Never pick up other files from the workspace.
const samples = {}
for (const name of ['cases', 'orders', 'air', 'retail']) {
  samples[name] = JSON.parse(await readFile('public/samples/' + name + '.json', 'utf8'))
}
if (samples.cases.some(item => !Object.hasOwn(samples, item.id))) throw new Error('Missing offline sample')
const logo = 'data:image/svg+xml;base64,' + (await readFile('public/brand.svg')).toString('base64')
const { output } = await build({
  configFile: false,
  envDir: false,
  envPrefix: [],
  define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('') },
  mode: 'offline',
  plugins: [vue()],
  build: {
    write: false,
    copyPublicDir: false,
    cssCodeSplit: false,
    modulePreload: false,
    license: { fileName: 'notices.md' },
    assetsInlineLimit: 30000,
    rolldownOptions: { output: { codeSplitting: false } },
  },
})

function asset(filename) {
  const item = output.find(file => file.fileName === filename && file.type === 'asset')
  if (!item) throw new Error('Missing asset ' + filename)
  return Buffer.from(item.source).toString('utf8')
}
const chunks = output.filter(item => item.type === 'chunk')
const styles = output.filter(item => item.fileName.endsWith('.css'))
if (chunks.length !== 1 || styles.length !== 1) throw new Error('Offline output must be self-contained')

const css = asset(styles[0].fileName)
const js = chunks[0].code.replaceAll('</script', '<\\/script')
const markup = asset('index.html')
  .replace(/<script type="module"[^>]+><\/script>/, '')
  .replace(/<link rel="stylesheet"[^>]*>/, () => '<style>' + css + '</style>')
  .replace('</body>', () => [
    '<script type="application/json" id="da-samples">' + JSON.stringify(samples).replaceAll('<', '\\u003c') + '</script>',
    '<script type="module">' + js + '</script>',
    '<template id="third-party-licenses">' + asset('notices.md').replaceAll('&', '&amp;').replaceAll('<', '&lt;') + '</template>',
    '</body>',
  ].join('\n'))
  .replaceAll('/brand.svg', logo)

if (!markup.includes('<style>') || /(?:src|href)="\/assets\//.test(markup)) {
  throw new Error('Unexpected external assets in offline HTML')
}
await mkdir('offline', { recursive: true })
await writeFile('offline/DA-Agent.html', markup)
console.log('Generated offline/DA-Agent.html (' + Buffer.byteLength(markup) + ' bytes)')
