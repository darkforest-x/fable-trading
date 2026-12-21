import { useEffect, useLayoutEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowUpRight01Icon, Sun03Icon, Moon02Icon } from '@hugeicons/core-free-icons'
import './index.css'
import './playbook.css'
import { BlueprintStage } from '@/components/BlueprintStage'
import { Action, Segments } from '@/components/StudyControls'
import type { LangMode, PlaybookModel, ThemeMode } from '@/types/playbook'

declare const __JOURNAL_MODELS__: PlaybookModel[]
const models = __JOURNAL_MODELS__
const options = models.map(({id, code}) => ({value:id, label:code}))
const route = () => location.hash.slice(1).toLowerCase()

function Journal() {
  const [{view,key}, setView] = useState(() => ({view:route(), key:0}))
  const [mode, setMode] = useState<LangMode>('cn')
  const [theme, setTheme] = useState<ThemeMode>(() =>
    document.documentElement.classList.contains('dark') ? 'dark' : 'light')
  const model = models.find(m => m.id === view || m.scenarios.some(s => s.id === view)) ?? models[0]
  const t = (cn: string, en: string) => mode === 'en' ? en : cn

  useEffect(() => {
    const change = () => setView(previous => ({view:route(), key:previous.key+1}))
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  useLayoutEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
    document.documentElement.style.colorScheme = theme
    try { localStorage.setItem('spike-theme', theme) } catch {}
  }, [theme])
  useLayoutEffect(() => {
    document.querySelector('.pb-models')?.scrollTo(0,0)
  }, [key])

  return <div className="pb-app" data-view={model.id}>
    <header className="pb-header">
      <a className="pb-brand" href="#m1" aria-label="Spike Playbook">
        <svg viewBox="0 0 32 32" aria-hidden="true">
          <rect width="32" height="32" rx="10" fill="currentColor"/>
          <path d="M3 18L10 17L15 5L19 20L22 14L29 15L23 17L18 27L14 14L11 20Z" fill="var(--paper)"/>
        </svg>Spike Playbook
      </a>
      <Segments className="pb-navigation" aria-label={t('主导航视图','Main Navigation')}
        value={model.id} options={options} onValueChange={id => { location.hash = id }}/>
      <div className="pb-header-actions">
        <Segments<LangMode> className="pb-language" aria-label={t('语言与标注模式','Language Mode')}
          value={mode} onValueChange={setMode} options={[
            {value:'cn',label:'中文'}, {value:'en',label:'EN'}, {value:'pure',label:t('纯图','Pure')},
          ]}/>
        <Action className="pb-round" aria-label={theme === 'dark' ? t('切换浅色模式','Switch to light mode') : t('切换深色模式','Switch to dark mode')}
          onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
          <HugeiconsIcon icon={theme === 'dark' ? Sun03Icon : Moon02Icon} size={17}/>
        </Action>
        <a className="pb-monitor" href="/" aria-label={t('手记首页','Journal home')}>
          <span>{t('手记首页','Journal')}</span><HugeiconsIcon icon={ArrowUpRight01Icon} size={15}/>
        </a>
      </div>
    </header>
    <main className="pb-main has-model">
      <div className="pb-models is-wide">
        <BlueprintStage key={key} model={model} mode={mode} theme={theme} wideMode
          initialScenario={view} onScenarioChange={id => history.replaceState(null,'','#'+id)}/>
      </div>
    </main>
  </div>
}

createRoot(document.getElementById('root')!).render(<Journal/>)
