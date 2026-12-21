// Build an isolated static reader. Never publish the monitor's asset directory.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'

const root = dirname(fileURLToPath(import.meta.url))
const source = resolve(root, '../../docs/playbook')
assert(process.argv[2], 'Pass a new staging directory')
const outDir = resolve(process.argv[2])
await mkdir(dirname(outDir), { recursive:true })
await mkdir(outDir)
const sha = bytes => createHash('sha256').update(bytes).digest('hex')
const cases = 'history_v3/curated_cases.json'
const studyDir = 'assets/paths-okx26-v1/'
const study = studyDir + 'study.json'
// Changes to public datasets need a scope review before another manual release.
const datasets = new Map()
for (const [name, digest] of [
  ['data.js', '8fcc372c8548f90e2409cb21cfddbeba257b1664c6dd203ceaa5417705d47bf7'],
  [cases, '2d8eb176182935a66688947ff5b706fc9a5787a9ca92d713f6aeed69e0f66801'],
  [study, '18c111ad03bb0b7d7fc6de32e736a55b6fb209f0cc5e70051e28c9338449a794'],
]) {
  const bytes = await readFile(join(source, name))
  assert.equal(sha(bytes), digest, name)
  datasets.set(name, bytes)
}
const scope = {}
Function('window', datasets.get('data.js').toString())(scope)
datasets.delete('data.js')
const {models} = scope.SPIKE_PLAYBOOK_DATA
assert.deepEqual(models.map(m => m.id), ['m1','m2','m3','m4'])
const ids = models.flatMap(m => m.scenarios.map(s => s.id)).sort()
assert.deepEqual(ids, models.flatMap(m => ['a','b','c','d'].map(s => m.id+'-'+s)))
const {scenarios} = JSON.parse(datasets.get(cases))
assert.deepEqual(Object.keys(scenarios).sort(), ids)
for (const group of Object.values(scenarios)) {
  assert.equal(group.length, 5)
  for (const c of group) {
    assert(ids.includes(c.kind.toLowerCase()))
    assert(c.weekDetail.anns.every(a => ids.includes(a.kind.toLowerCase())))
  }
}
const {charts} = JSON.parse(datasets.get(study))
assert.equal(new Set(charts.map(c => c.file)).size, 20)
const digest = createHash('sha256')
for (const {file} of charts) {
  assert.match(file, /^M[1-4]-[ABCD]-[A-Z0-9]+-\d{13}\.png$/)
  const bytes = await readFile(join(source, studyDir, file))
  digest.update(bytes)
  datasets.set(studyDir+file, bytes)
}
assert.equal(digest.digest('hex'), 'c86524fb405dc09ac2dedd816e4d951d31e7b9fe9dd649a2eee215022a978363')

const allowed = new Set([
  'journal.tsx','index.css','playbook.css',
  ...['BlueprintStage.tsx','BlueprintSvg.tsx','CuratedRealCases.tsx','StudyControls.tsx',
      'StudyEvidence.tsx','V3CandleCanvas.tsx','bencho/StepPlayer.tsx','bencho/StepPlayer.css',
      'tradeReviewModel.ts','tradeMarkers.ts'].map(name => 'components/'+name),
])
await build({
  root, publicDir:false,
  define:{__JOURNAL_MODELS__:JSON.stringify(models)},
  build:{outDir, emptyOutDir:false, sourcemap:false},
  plugins:[{
    name:'journal-reader',
    transformIndexHtml:{order:'pre', handler(html) {
      return html.replace('/src/main.tsx','/src/journal.tsx')
        .replace(/<script vite-ignore src="\/playbook\/data\.js[^"]*"><\/script>/,'')
        .replace('spike:playbook:theme:v1','spike-theme')
    }},
    generateBundle(_, bundle) {
      for (const chunk of Object.values(bundle)) {
        if (chunk.type !== 'chunk') continue
        for (const id of Object.keys(chunk.modules)) {
          if (id.startsWith(root+'/src/')) assert(allowed.has(id.slice(root.length+5)), id)
        }
        assert.doesNotMatch(chunk.code, /\/api\/|\/static\/|127\.0\.0\.1|localhost|监控台|useTradeLedger|history_v3\/index/)
      }
    },
  }],
})
assert.deepEqual((await readdir(outDir)).sort(), ['dist_assets','index.html'])
const assets = await readdir(join(outDir,'dist_assets'))
assert.deepEqual(assets.map(file => file.split('.').pop()).sort(), ['css','js'])
const html = await readFile(join(outDir,'index.html'),'utf8')
assert(!html.includes('data.js') && assets.every(file => html.includes('/playbook/dist_assets/'+file)))
for (const [name, bytes] of datasets) {
  await mkdir(dirname(join(outDir,name)),{recursive:true})
  await writeFile(join(outDir,name),bytes,{flag:'wx'})
}
console.log('Validated static reader: 16 scenarios, 80 cases, 20 charts.')
