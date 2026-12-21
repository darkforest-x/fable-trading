import { useState } from 'react'
import type { LangMode } from '@/types/playbook'

const root = '/playbook/assets/paths-okx26-v1/'
type Stats = {
  n: number; paths: number; win: number; pf: number | null; payoff: number | null
  net: number; mfe: number | null; mae: number | null; up: number; first: number; red: number | null
}
type Sample = {
  all: Stats; paired: Stats; random: Stats; path_paired: Stats; path_random: Stats
  account: Record<string, number>
}
type Chart = { code: string; stage: string; file: string; symbol: string; date: string; net: number }
type Study = { summary: Record<string, Sample>; charts: Chart[] }

let cache: Study | undefined
const pct = (v: number | null, places = 2) => v == null ? '—' : (v * 100).toFixed(places) + '%'
const ratio = (v: number | null) => v == null ? '—' : v.toFixed(2)
const path = (v: Stats) => pct(v.mfe) + ' / ' + pct(v.mae)

export function hasStudy(code: string, mode: LangMode) {
  return mode !== 'pure' && ['M1-A','M1-B','M1-C','M1-D','M2-A','M3-A','M3-B','M3-C','M4-A'].includes(code)
}

export function StudyEvidence({code, mode}: {code: string; mode: LangMode}) {
  const [study, setStudy] = useState(cache)
  const [failed, setFailed] = useState(false)
  const t = (cn: string, en: string) => mode === 'en' ? en : cn
  const m3 = code.startsWith('M3-')
  if (!hasStudy(code,mode)) return null
  async function load() {
    if (study) return
    setFailed(false)
    try {
      if (!cache) {
        const res = await fetch(root + 'study.json')
        if (!res.ok) throw new Error('Study unavailable')
        const json = await res.json() as Study
        if (!json.summary || !Array.isArray(json.charts)) throw new Error('Invalid study')
        cache = json
      }
      setStudy(cache)
    } catch { setFailed(true) }
  }
  const first = code === 'M3-C' ? 'pullback' : 'break'
  const source = m3 ? code + '/structure/' + first : code + '/V4.2/plan'
  const comparison = m3 && code !== 'M3-C'
    ? (code === 'M3-A' ? 'long' : 'short') + '/structure/pullback'
    : m3 ? 'long/structure/pullback' : code + '/V3/plan'
  const title = (stage: string) => stage === 'break' ? t('直接突破','Breakout')
    : stage === 'pullback' ? t('首次回踩','First retest') : t('原生计划','Native plan')
  const heading = code === 'M3-C' ? t('首回时标为 M3-C','Tagged M3-C at contact')
    : m3 ? title('break') : t('单边结构区间','Single-retest range')
  const other = !m3 ? t('纽约周一区间','NY Monday range')
    : code === 'M3-B' ? t('首次回踩做空','First short retest') : t('首次回踩做多 · 含 C','First long retest incl. C')
  const arms = [source,comparison]
  const ready = study && arms.every(k => ['year','low','high','preceding','primary'].every(p => study.summary[k+'/'+p]))
  const reading: Record<string,string> = {
    'M1-A': t('下沿扫损后做多。两种来源全年净均值都为负，先对照盈利和亏损案例中的回踩位置。','Long after a lower sweep. Both sources have negative yearly means. Compare where the retests took place.'),
    'M1-B': t('上沿扫损后做空。结构区间前半年盈利，后半年亏损，分开看两段结果。','Short after an upper sweep. Structure plans gained in the first half and lost in the second.'),
    'M1-C': t('底部反转。结构区间的前后半年结果方向相反，先区分触及扩展位和确认收回。','Bottom reversal. Half-year results changed sign. Separate an extension touch from a confirmed reclaim.'),
    'M1-D': t('顶部反转。周一和结构区间的全年结果方向相反，两组信号不能互换。','Top reversal. Monday and structure returns differ in sign. Their signal sets differ.'),
    'M2-A': t('单边结构只有 26 笔，两个半年各 13 笔。这组仅覆盖上破，不能推算反向做空。','Only 26 structure plans, 13 per half. These upside breaks do not measure short signals.'),
    'M3-A': t('看 BNB 的盈利回吐。334 笔曾浮盈 2%，其中 126 笔更早触及 −1%，1 笔同根。首回多单的 ETH 正反例见 M3-C。','See BNB give back its gains. Of 334 reaching +2%, 126 hit −1% earlier and one touched both on the same bar. See M3-C for ETH retests.'),
    'M3-B': t('看 SOL 的两次入场。500 笔突破空单曾浮盈 2%，其中 222 笔先浮亏 1%。首回空单中，113 笔的回踩高点仍高于报价，88 笔先碰高点。','Compare the two SOL examples. Of 500 short breaks reaching +2%, 222 saw −1% earlier. The retest high was above 113 short quotes and was touched first in 88.'),
    'M3-C': t('左列是右列的子集。95 笔的回踩低点仍低于入场价，其中 74 笔在浮盈 2% 之前先碰低点。对照两次 ETH 的颈线位置。','The first group is part of the second. For 95 entries above the retest low, 74 touched the low before +2%. Compare the ETH necklines.'),
    'M4-A': t('龙头率先企稳做多。单边结构两个半年都亏损，周一区间还要区分同币占用和满仓。','Long leader recovery. Structure results were negative in both halves. Distinguish symbol conflicts from full slots for Monday ranges.'),
  }
  return <details className="mb-5 text-[13px] leading-relaxed" onToggle={e => { if (e.currentTarget.open) void load() }}>
    <summary className="cursor-pointer font-semibold">{code} · {t('研究记录　入场后 24h 浮盈浮亏与 K 线案例','Study notes · 24h price paths and examples')}</summary>
    {failed || (study && !ready) ? <p role="status">{t('研究数据暂不可用，请刷新重试。','Study unavailable. Reload to retry.')}</p>
      : !ready ? <p role="status">{t('正在读取历史样本…','Loading historical samples…')}</p>
      : <>
        <p className="mt-3 font-medium">{reading[code]}</p>
        <p className="mt-2 text-[var(--muted)]">OKX · 2025-12-01 – 2026-12-01 UTC · {t('25 个永续合约，BTC 作参考。历史研究，执行规则未变。','25 swaps, BTC as reference. Historical study. Execution rules unchanged.')}</p>
        <p className="mt-2">{m3 ? t('结构单边和双边按成交时刻去重。两种提前入场均按确认后 5 分钟报价，持有 24h。严格二次回踩没有合格结构单。','Single and double ranges deduplicated per fill. Early quotes are 5 minutes after confirmation with a 24h exit. No strict second retest qualified.')
          : t('两种区间分开统计，机会可重合。净收益沿用各笔原计划的止盈、止损与到期。24h 价格路径可延续到出场之后。','Range sources overlap. Returns use the original targets, stops and expiry. The 24h price window can extend past the exit.')}</p>
        {(code === 'M3-A' || code === 'M3-C') && <p className="mt-2">{t('121 次多头首回中，117 次触及时已扫过内部低点，改标 M3-C，仅 4 次仍为 M3-A。触及并不代表已完成后续确认。','117 of 121 first long retests were tagged M3-C after sweeping an internal low. Four stayed M3-A. Contact alone does not confirm entry.')}</p>}
        <div className="pb-rules" style={{marginTop:16}}>
          {arms.map((key,i) => {
            const get = (k: string) => study.summary[key+'/'+k]
            const {all:s,paired,random,path_paired:pp,path_random:pr,account} = get('year')
            const contrast = (k:string) => {
              const a = get(k)
              return a.paired.n ? a.paired.n+' · '+pct(a.paired.net,3)+' / '+pct(a.random.net,3) : '—'
            }
            return <div key={key}>
              <h2>{i ? other : heading} · {s.n} {t('笔','trades')}</h2>
              <p className="mt-2 font-medium">{t('浮盈 / 浮亏中位数','Median MFE / MAE')}　{path(s)}</p>
              <p>{t('胜率','Win')} {pct(s.win)}　{t('盈亏比','Payoff')} {ratio(s.payoff)}　PF {ratio(s.pf)}</p>
              <p>{t('每笔净期望','Mean net')} {pct(s.net,3)}</p>
              {m3 ? <p>{t('曾浮盈 2%','Reached +2%')} {s.up} · {t('其中到期净亏','ended negative')} {s.red} · {t('先到 +2%','+2% first')} {s.first}</p>
                : <p>{t('原两席模拟账户选入','Simulated two-slot fills')} {account.accepted||0} · {t('满仓','Full')} {account.capacity||0} · {t('同币占用','Busy')} {account.busy||0}</p>}
              <p className="mt-2 text-[var(--muted)]">{t('配对笔数 · 模型 / 随机净期望','Pairs · signal / random mean net')}</p>
              <p>{t('全期','Year')}　{contrast('year')}</p>
              <p>{t('前半年','First half')}　{contrast('preceding')}</p>
              <p>{t('后半年','Second half')}　{contrast('primary')}</p>
              <p>{t('低波动','Low volatility')}　{contrast('low')}</p>
              <p>{t('高波动','High volatility')}　{contrast('high')}</p>
              <p className="mt-2 text-[var(--muted)]">{t('完整路径','Full paths')} {s.paths} · {t('配对','Matched')} {pp.n}</p>
              <p>{t('配对浮盈 / 浮亏','Matched MFE / MAE')}　{path(pp)}</p>
              <p>{t('随机浮盈 / 浮亏','Random MFE / MAE')}　{path(pr)}</p>
              {m3 && <p>{t('先到 +2% · 配对 / 随机','+2% first · matched / random')}　{pct(paired.first/paired.n)} / {pct(random.first/random.n)}</p>}
            </div>
          })}
        </div>
        <p className="mt-3 text-[var(--muted)]">{t('浮盈浮亏取入场后 288 根 5m 最高价和最低价，浮亏列绝对值。净收益按等名义计，扣手续费、滑点及资金费。过去 24h 已实现波动率达到 4% 归入高波动。同币同向匹配两个相近时段和波动水平的对照。','Excursions use the next 288 five-minute bars. MAE is absolute. Equal-notional returns include fees, slippage and funding. High volatility means trailing 24h realized volatility of at least 4%. Two controls per matched trade share symbol, side, time block and volatility bucket.')}</p>
        {m3 && <p className="text-[var(--muted)]">{t('先到指 +2% 早于 −1%，同根不判顺序。两个价位仅作观察，未模拟止盈止损成交。','First means +2% before −1%. Same-bar order remains unknown. No orders at these landmarks.')}</p>}
        <p className="mt-3 font-semibold">{t('真实 K 线 · 事后选例，点击查看大图','Historical candles · selected examples, open for detail')}</p>
        {study.charts.filter(c => c.code===code).map(c =>
          <a key={c.file} className="pb-related" href={root+c.file} target="_blank" rel="noopener noreferrer">
            <span>{c.symbol}</span><div>{title(c.stage)} · {c.date} UTC+8</div><b>{pct(c.net)} ↗</b>
          </a>)}
      </>}
  </details>
}
