import { Fragment, useEffect, useMemo, useState } from 'react'
import {
  CITIES, FAMILY, GOAL, REPO, SOURCE, STATUS, SUBMIT, TIER, cityOf, daysSince, daysUntil, domainOf, fresh, groupCompanies,
  money, siteUrl, store, tierLabel,
} from './lib'

/* ---------- 小组件 ---------- */

function Icon({ d, className = 'h-4 w-4' }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">{d}</svg>
}
const I = {
  search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  ext: <><path d="M14 4h6v6" /><path d="M20 4 10 14" /><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5" /></>,
  x: <><path d="M18 6 6 18" /><path d="m6 6 12 12" /></>,
  star: <path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z" />,
  plus: <><path d="M12 5v14" /><path d="M5 12h14" /></>,
  globe: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18" /><path d="M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18" /></>,
  pin: <><path d="M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z" /><circle cx="12" cy="10" r="2.5" /></>,
  check: <path d="m5 12 5 5 9-10" />,
  users: <><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20a6.5 6.5 0 0 1 13 0" /><path d="M16 4.5a3.5 3.5 0 0 1 0 7" /><path d="M21.5 20a6.5 6.5 0 0 0-4-6" /></>,
}

function Logo({ c, size = 44 }) {
  const [err, setErr] = useState(false)
  const dom = domainOf(c.site)
  const letter = (c.name || '?').replace(/[（(].*$/, '').trim().slice(0, 1).toUpperCase()
  const hue = [...(c.name || '')].reduce((a, ch) => a + ch.charCodeAt(0), 0) % 360
  const style = { width: size, height: size }
  if (dom && !err) {
    return (
      <div style={style} className="shrink-0 overflow-hidden rounded-xl border border-ink-700 bg-white/95 p-1.5">
        <img src={`https://www.google.com/s2/favicons?domain=${dom}&sz=128`} alt="" className="h-full w-full object-contain" onError={() => setErr(true)} />
      </div>
    )
  }
  return (
    <div style={{ ...style, background: `hsl(${hue} 45% 22%)`, color: `hsl(${hue} 80% 82%)` }}
      className="flex shrink-0 items-center justify-center rounded-xl border border-ink-700 text-base font-semibold">{letter}</div>
  )
}

function Pill({ className = '', children, title }) {
  return <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-md border px-1.5 py-0.5 text-[11px] font-medium ${className}`}>{children}</span>
}

function Seg({ value, onChange, options }) {
  return (
    <div className="inline-flex rounded-lg border border-ink-700 bg-ink-900 p-0.5">
      {options.map(([v, label]) => (
        <button key={v} onClick={() => onChange(v)}
          className={`rounded-md px-3 py-1.5 text-sm transition ${value === v ? 'bg-ink-700 text-ink-50 shadow-sm' : 'text-ink-300 hover:text-ink-50'}`}>{label}</button>
      ))}
    </div>
  )
}

function Toggle({ on, onClick, children }) {
  return (
    <button onClick={onClick}
      className={`shrink-0 whitespace-nowrap rounded-full border px-3 py-1 text-[13px] transition ${on ? 'border-brand/60 bg-brand-soft text-ink-50' : 'border-ink-700 text-ink-300 hover:border-ink-600 hover:text-ink-50'}`}>{children}</button>
  )
}

function FundingLine({ c }) {
  const f = c.funding || {}
  const parts = [f.round, money(f), f.lead && `领投 ${f.lead}`].filter(Boolean)
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs text-ink-300">
      <Pill className={tierLabel(c).cls}>{tierLabel(c).label}</Pill>
      {parts.length > 0 && <span>{parts.join(' · ')}</span>}
      {c.team_size && <span className="inline-flex items-center gap-1"><Icon d={I.users} className="h-3.5 w-3.5" />{c.team_size} 人</span>}
      {f.source_url && <a href={f.source_url} target="_blank" rel="noreferrer" className="text-brand hover:underline">融资来源</a>}
    </div>
  )
}

function laneLabel(j) {
  if (j.lane === 'overseas_onsite') return { text: `${(j.location || '海外').slice(0, 24)} 线下 · 需当地工作许可`, cls: 'text-red-700 border-red-500/30 bg-red-500/10' }
  if (j.lane === 'remote') return { text: j.remote === 'remote_ok' ? '远程' : '远程待确认', cls: 'text-mint border-mint/30 bg-mint/10' }
  const cities = [cityOf(j), ...(j.also_cities || [])].filter(Boolean).join(' / ')
  return { text: cities || '线下', cls: 'text-amber border-amber/30 bg-amber/10' }
}

/* ---------- 岗位 ---------- */

function JobRow({ j, mine, setMine, showCompany, onCompany }) {
  const [open, setOpen] = useState(false)
  const [vet, setVet] = useState(false)
  const m = mine[j.id]
  const lane = laneLabel(j)
  const fr = fresh(j)
  const dl = daysUntil(j.deadline)
  const setStatus = (status) => {
    const next = { ...mine }
    if (!status) delete next[j.id]
    else next[j.id] = { status, title: j.title, company: j.company.name, url: j.apply_url, deadline: j.deadline, at: new Date().toISOString().slice(0, 10) }
    setMine(next)
  }
  const hasDetail = j.description || j.company_intro || j.duties_zh?.length || j.requirements_zh?.length
  return (
    <div className={`group rounded-2xl border bg-ink-900 shadow-[0_1px_2px_#0f1a2e0a] transition hover:border-ink-600 hover:shadow-[0_6px_20px_-8px_#0f1a2e26] ${m ? 'border-brand/50' : 'border-ink-800'}`}>
      <div className="flex flex-wrap items-start gap-3 p-3.5 sm:flex-nowrap">
        {showCompany && <button onClick={() => onCompany?.(j.company.name)}><Logo c={j.company} size={40} /></button>}
        <div className="min-w-0 flex-1">
          {showCompany && <button onClick={() => onCompany?.(j.company.name)} className="text-xs text-ink-300 hover:text-ink-50">{j.company.name}</button>}
          <div className="font-medium leading-snug text-ink-50">{j.title}</div>
          {j.pick_reasons?.length > 0 && <div className="mt-1 text-xs text-brand">推荐理由：{j.pick_reasons.join(' · ')}</div>}
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <Pill className={lane.cls}><Icon d={j.lane === 'remote' ? I.globe : I.pin} className="h-3 w-3" />{lane.text}</Pill>
            {j.remote_scope === 'global' && <Pill className="border-mint/30 bg-mint/10 text-mint" title="JD 明确写了全球 / 不限地区可远程">全球远程</Pill>}
            <Pill className="border-ink-700 bg-ink-800 text-ink-300">{FAMILY[j.role_family] || j.role_family}</Pill>
            {j.pay?.text && <Pill className="border-ink-700 bg-ink-800 text-ink-100">{j.pay.text}</Pill>}
            {(j.days_text || j.days_per_week) && <Pill className="border-ink-700 bg-ink-800 text-ink-300">{j.days_text || `${j.days_per_week}天/周`}</Pill>}
            {(j.months_text || j.duration_months) && <Pill className="border-ink-700 bg-ink-800 text-ink-300">{j.months_text || `${j.duration_months}个月`}</Pill>}
            {dl !== null && dl >= 0 && <Pill className={dl <= 3 ? 'border-red-500/40 bg-red-500/10 text-red-700' : 'border-ink-700 bg-ink-800 text-ink-300'}>{dl <= 7 ? `${dl} 天后截止` : `截止 ${j.deadline.slice(5)}`}</Pill>}
            {j.portfolio_required && <Pill className="border-ink-700 bg-ink-800 text-ink-300">需作品集</Pill>}
            {j.sector === 'ai' && <Pill className="border-sky-500/30 bg-sky-500/10 text-sky-700">AI 公司</Pill>}
            {j.sector === 'web3' && <Pill className="border-violet-500/30 bg-violet-500/10 text-violet-700">Web3</Pill>}
            {j.entry_level && <Pill className="border-amber/30 bg-amber/10 text-amber" title="平台标注为兼职">兼职</Pill>}
            {j.company.big_tech && <Pill className="border-ink-700 bg-ink-800 text-ink-300">大厂</Pill>}
            {j.older && <Pill className="border-amber/30 bg-amber/10 text-amber" title="发布超过 14 天，因为公司或方向质量高而保留">较早发布</Pill>}
            <CompanyFacts c={j.company} />
            {(j.views != null || j.applicants != null) && <Pill className="border-ink-700 bg-ink-800 text-ink-300" title="渠道公开的数据，可参考竞争程度">{[j.views != null && `${j.views} 浏览`, j.applicants != null && `${j.applicants} 人投递`].filter(Boolean).join(' · ')}</Pill>}
          </div>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-ink-400">
            <span className={fr.cls}>● {fr.text}</span>
            <span>来源 {SOURCE[j.source] || j.source}</span>
            {j.skills?.length > 0 && <span>能力：{j.skills.join(' · ')}</span>}
            {j.contact_email && <a href={`mailto:${j.contact_email}`} className="text-brand hover:underline">{j.contact_email}</a>}
            {hasDetail ? <button onClick={() => setOpen(!open)} className="text-brand hover:underline">{open ? '收起' : '查看 JD 原文'}</button> : null}
            <button onClick={() => setVet(!vet)} className="text-brand hover:underline">{vet ? '收起背景核查' : j.company.trust?.contacts?.length ? `公司背景核查 · 外联渠道 ${j.company.trust.contacts.length} 个` : '公司背景核查'}</button>
          </div>
          {j.outreach?.length > 0 && (
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
              <span className="text-ink-400">外联：</span>
              {j.outreach.map((o, i) => (
                <a key={i} href={/@/.test(o.value) && !/^https?:/.test(o.value) ? `mailto:${o.value}` : o.value} target="_blank" rel="noreferrer"
                  title={[o.note, o.source && `出处 ${o.source}`].filter(Boolean).join(' · ')} className="text-brand hover:underline">
                  {/@/.test(o.value) && !/^https?:/.test(o.value) ? `${o.type} ${o.value}` : o.type}</a>))}
            </div>
          )}
          {vet && <Vetting t={j.company.trust} />}
          {open && (
            <div className="mt-3 space-y-3 rounded-lg border border-ink-800 bg-ink-950/60 p-3 text-sm leading-relaxed text-ink-100">
              {j.company_intro && <div><div className="mb-1 text-xs text-ink-400">公司介绍（原文）</div><p className="whitespace-pre-wrap">{j.company_intro}</p></div>}
              {j.description
                ? <div><div className="mb-1 text-xs text-ink-400">岗位描述（原文，未删减）</div><p className="whitespace-pre-wrap">{j.description}</p></div>
                : <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div><div className="mb-1 text-xs text-ink-400">做什么</div><ul className="space-y-1">{(j.duties_zh || []).map((x, i) => <li key={i}>· {x}</li>)}</ul></div>
                    <div><div className="mb-1 text-xs text-ink-400">要什么人</div><ul className="space-y-1">{(j.requirements_zh || []).map((x, i) => <li key={i}>· {x}</li>)}</ul></div>
                  </div>}
            </div>
          )}
        </div>
        <div className="flex w-full shrink-0 items-center gap-2 sm:w-auto sm:flex-col sm:items-end">
          <a href={j.apply_url} target="_blank" rel="noreferrer"
            className="inline-flex items-center gap-1 rounded-lg bg-brand px-3 py-1.5 text-sm font-medium text-white hover:brightness-110">去投递<Icon d={I.ext} className="h-3.5 w-3.5" /></a>
          <select value={m?.status || ''} onChange={e => setStatus(e.target.value)}
            className="rounded-lg border border-ink-700 bg-ink-850 px-2 py-1 text-xs text-ink-100 outline-none focus:border-brand">
            <option value="">＋ 加入投递</option>
            {STATUS.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
      </div>
    </div>
  )
}

/* ---------- 公司 ---------- */

function CompanyCard({ c, onOpen, mine }) {
  const shown = c.jobs.slice(0, 3)
  const tracked = c.jobs.filter(j => mine[j.id]).length
  return (
    <button onClick={() => onOpen(c.name)}
      className="group flex h-full flex-col rounded-2xl border border-ink-800 bg-ink-900/70 p-4 text-left transition hover:-translate-y-0.5 hover:border-brand/50 hover:bg-ink-900">
      <div className="flex items-start gap-3">
        <Logo c={c} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-[15px] font-semibold text-ink-50">{c.name}</span>
            {c.chinese_team && !c.big_tech && <Pill className="border-rose-500/30 bg-rose-500/10 text-rose-700">华人团队</Pill>}
          </div>
          {c.one_liner && <p className="mt-0.5 line-clamp-2 text-[13px] leading-relaxed text-ink-300">{c.one_liner}</p>}
        </div>
      </div>
      <div className="mt-3"><FundingLine c={c} /></div>
      <div className="mt-3 flex-1 space-y-1.5 border-t border-ink-800 pt-3">
        {shown.map(j => {
          const l = laneLabel(j); const f = fresh(j)
          return (
            <div key={j.id} className="flex items-center gap-2 text-[13px]">
              <span className="min-w-0 flex-1 truncate text-ink-100">{j.title}</span>
              <span className={`shrink-0 text-[11px] ${l.cls.split(' ')[0]}`}>{l.text}</span>
              <span className={`shrink-0 text-[11px] ${f.cls}`}>{f.text.split(' · ')[0]}</span>
            </div>
          )
        })}
      </div>
      <div className="mt-3 flex items-center justify-between text-xs text-ink-400">
        <span>{c.jobs.length} 个在招实习{tracked ? ` · 已加入 ${tracked}` : ''}</span>
        <span className="text-brand opacity-0 transition group-hover:opacity-100">查看全部 →</span>
      </div>
    </button>
  )
}

function CompanyPanel({ c, onClose, mine, setMine }) {
  useEffect(() => {
    const k = e => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    document.body.style.overflow = 'hidden'
    return () => { window.removeEventListener('keydown', k); document.body.style.overflow = '' }
  }, [onClose])
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-ink-50/30 backdrop-blur-sm" onClick={onClose}>
      <div onClick={e => e.stopPropagation()} className="scroll-thin h-full w-full max-w-2xl overflow-y-auto border-l border-ink-800 bg-ink-950 p-5 sm:p-7">
        <div className="flex items-start gap-4">
          <Logo c={c} size={56} />
          <div className="min-w-0 flex-1">
            <h2 className="text-xl font-semibold text-ink-50">{c.name}</h2>
            {c.one_liner && <p className="mt-1 text-sm text-ink-300">{c.one_liner}</p>}
          </div>
          <button onClick={onClose} aria-label="关闭" className="rounded-lg p-1.5 text-ink-400 hover:bg-ink-800 hover:text-ink-50"><Icon d={I.x} className="h-5 w-5" /></button>
        </div>
        <div className="mt-4 space-y-2">
          <FundingLine c={c} />
          <div className="flex flex-wrap gap-2 text-xs">
            {c.site && <a href={siteUrl(c.site)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-lg border border-ink-700 px-2.5 py-1 text-ink-100 hover:border-brand">官网<Icon d={I.ext} className="h-3 w-3" /></a>}
            {c.batch && <Pill className="border-orange-500/30 bg-orange-500/10 text-orange-700">YC {c.batch}</Pill>}
            {c.chinese_team && <Pill className="border-rose-500/30 bg-rose-500/10 text-rose-700">华人团队</Pill>}
          </div>
        </div>
        <h3 className="mb-3 mt-6 text-sm font-medium text-ink-300">在招实习 · {c.jobs.length}</h3>
        <div className="space-y-2.5">{c.jobs.map(j => <JobRow key={j.id} j={j} mine={mine} setMine={setMine} />)}</div>
        <p className="mt-6 text-xs leading-relaxed text-ink-400">投递前请以原链接为准。融资信息若有误，欢迎在 <a className="text-brand" href={SUBMIT} target="_blank" rel="noreferrer">GitHub</a> 纠错。</p>
      </div>
    </div>
  )
}

/* ---------- 动态 / 我的投递 ---------- */

function Activity({ changes }) {
  const groups = useMemo(() => {
    const g = {}; changes.forEach(c => { (g[c.date] ||= []).push(c) }); return Object.entries(g).slice(0, 14)
  }, [changes])
  if (!groups.length) return <Empty title="还没有动态" body="每次更新后，这里会列出新增和下线的岗位。" />
  return (
    <div className="space-y-6">
      {groups.map(([d, items]) => {
        const add = items.filter(c => c.type === 'added'); const rm = items.filter(c => c.type === 'removed')
        return (
          <section key={d}>
            <div className="mb-2 flex items-baseline gap-3"><h3 className="font-medium text-ink-50">{d}</h3><span className="text-xs text-ink-400"><span className="text-mint">+{add.length}</span> 新增 · <span className="text-red-700">−{rm.length}</span> 下线</span></div>
            <div className="divide-y divide-ink-800 rounded-xl border border-ink-800 bg-ink-900/60">
              {[...add, ...rm].slice(0, 60).map(c => (
                <a key={c.type + c.id} href={c.url} target="_blank" rel="noreferrer" className="flex items-center gap-3 px-3.5 py-2 text-sm hover:bg-ink-850">
                  <span className={`w-8 shrink-0 text-xs ${c.type === 'added' ? 'text-mint' : 'text-red-700'}`}>{c.type === 'added' ? '新增' : '下线'}</span>
                  <span className="w-36 shrink-0 truncate text-ink-300">{c.company}</span>
                  <span className={`truncate ${c.type === 'removed' ? 'text-ink-400 line-through' : 'text-ink-100'}`}>{c.title}</span>
                </a>
              ))}
            </div>
          </section>
        )
      })}
    </div>
  )
}

function Tracker({ mine, setMine }) {
  const rows = Object.entries(mine)
  const applied = rows.filter(([, v]) => v.status && v.status !== '想投').length
  const pct = Math.min(100, Math.round(applied / GOAL * 100))
  if (!rows.length) return <Empty title="开始你的投递清单" body="在任意岗位右侧选择「加入投递」，它就会出现在这里，并按状态分栏。数据只保存在你的浏览器里。" />
  return (
    <div className="space-y-5">
      <div className="rounded-2xl border border-ink-800 bg-ink-900/70 p-5">
        <div className="flex items-baseline justify-between"><span className="text-sm text-ink-300">投递目标</span><span className="text-sm text-ink-300"><span className="text-2xl font-semibold text-ink-50">{applied}</span> / {GOAL}</span></div>
        <div className="mt-3 h-2 overflow-hidden rounded-full bg-ink-800"><div className="h-full rounded-full bg-brand transition-all" style={{ width: `${pct}%` }} /></div>
      </div>
      <div className="scroll-thin flex gap-3 overflow-x-auto pb-2">
        {STATUS.map(s => {
          const col = rows.filter(([, v]) => v.status === s)
          return (
            <div key={s} className="w-64 shrink-0 rounded-xl border border-ink-800 bg-ink-900/50 p-2.5">
              <div className="mb-2 flex justify-between px-1 text-xs text-ink-300"><span>{s}</span><span>{col.length}</span></div>
              <div className="space-y-2">
                {col.map(([id, v]) => {
                  const d = daysUntil(v.deadline)
                  return (
                    <div key={id} className="rounded-lg border border-ink-800 bg-ink-850 p-2.5 text-sm">
                      <div className="text-xs text-ink-400">{v.company}</div>
                      <a href={v.url} target="_blank" rel="noreferrer" className="line-clamp-2 text-ink-100 hover:text-brand">{v.title}</a>
                      <div className="mt-2 flex items-center justify-between">
                        <span className={`text-[11px] ${d !== null && d >= 0 && d <= 3 ? 'text-red-700' : 'text-ink-400'}`}>{v.deadline ? `截止 ${v.deadline.slice(5)}` : ''}</span>
                        <select value={v.status} onChange={e => setMine({ ...mine, [id]: { ...v, status: e.target.value } })}
                          className="rounded border border-ink-700 bg-ink-900 px-1 py-0.5 text-[11px] text-ink-100">{STATUS.map(x => <option key={x}>{x}</option>)}</select>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function Empty({ title, body }) {
  return (
    <div className="rounded-2xl border border-dashed border-ink-700 px-6 py-14 text-center">
      <div className="font-medium text-ink-50">{title}</div>
      <p className="mx-auto mt-1 max-w-md text-sm text-ink-400">{body}</p>
    </div>
  )
}

/* ---------- 页面 ---------- */

// 列表划分：AI 初创（AI 公司且非大厂）/ 大厂 / 其他公司（非 AI、非大厂）/ Web3；公司库看全部
// 列表由后台统一划分（j.list）：startup 国内/华人 AI 初创、overseas 海外 AI 初创（可远程）、bigtech、other、web3
function inTab(j, tab) {
  if (['startup', 'overseas', 'sme', 'bigtech', 'other', 'web3'].includes(tab)) return j.list === tab
  return true
}

const TRUST = {
  high: { label: '靠谱度 高', cls: 'border-mint/30 bg-mint/10 text-mint' },
  mid: { label: '靠谱度 中', cls: 'border-sky-500/30 bg-sky-500/10 text-sky-700' },
  low: { label: '靠谱度 低', cls: 'border-red-500/30 bg-red-500/10 text-red-700' },
  unverified: { label: '靠谱度 未核实', cls: 'border-amber/30 bg-amber/10 text-amber' },
}
const DIMS = [['funding', '融资与资金'], ['team', '团队'], ['business', '商业化与客户'], ['growth', '增长空间'], ['ownership', '实习参与深度'], ['risk', '风险']]

// 公司背景核查：人工核查过的公司显示五个维度和来源；没核查过的写明只是按招聘平台信息初筛
function Vetting({ t }) {
  if (!t) return null
  const tl = TRUST[t.level] || TRUST.unverified
  return (
    <div className="mt-2 rounded-lg border border-ink-800 bg-ink-950/60 p-3 text-xs leading-relaxed text-ink-200">
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <Pill className={tl.cls}>{tl.label}</Pill>
        <span className="text-ink-400">{t.vetted ? `人工逐项核查 · ${t.checked}` : '未逐项核查，只按招聘平台信息初筛'}</span>
      </div>
      {t.vetted ? (
        <dl className="grid grid-cols-1 gap-x-3 gap-y-1 sm:grid-cols-[7rem_1fr]">
          {DIMS.filter(([k]) => t.dims?.[k]).map(([k, label]) => (
            <Fragment key={k}><dt className={k === 'risk' ? 'text-red-700' : 'text-ink-400'}>{label}</dt><dd className={k === 'risk' ? 'text-red-700' : ''}>{t.dims[k]}</dd></Fragment>
          ))}
        </dl>
      ) : <ul className="list-disc pl-4">{(t.why || []).map((w, i) => <li key={i}>{w}</li>)}</ul>}
      {t.contacts?.length > 0 && (
        <div className="mt-2 border-t border-ink-800 pt-2">
          <div className="mb-1 text-ink-400">外联渠道（只收公开写出的，附出处）</div>
          <ul className="space-y-0.5">{t.contacts.map((c, i) => (
            <li key={i}><span className="text-ink-400">{c.type}：</span>
              {/^[^@\s]+@[^@\s]+$/.test(c.value) ? <a href={`mailto:${c.value}`} className="text-brand hover:underline">{c.value}</a>
                : /^https?:/.test(c.value) ? <a href={c.value} target="_blank" rel="noreferrer" className="text-brand hover:underline">{c.value.replace(/^https?:\/\//, '').slice(0, 60)}</a> : c.value}
              {c.source && <> · <a href={c.source} target="_blank" rel="noreferrer" className="text-ink-400 hover:underline">出处</a></>}
              {c.note && <span className="text-ink-400"> · {c.note}</span>}</li>))}</ul>
        </div>
      )}
      {t.sources?.length > 0 && <div className="mt-1.5 flex flex-wrap gap-x-3">{t.sources.map((u, i) => <a key={u} href={u} target="_blank" rel="noreferrer" className="text-brand hover:underline">来源 {i + 1}</a>)}</div>}
    </div>
  )
}

function CompanyFacts({ c }) {
  const t = TRUST[c.trust?.level]
  const f = c.funding || {}
  const vf = c.trust?.vetted && c.trust.dims?.funding ? c.trust.dims.funding.split(/[；;]/)[0].slice(0, 28) : null
  const fund = vf ? vf : c.tier === 'A' ? [f.round, money(f)].filter(Boolean).join(' ') || '融资已核实'
    : c.funding_text || (f.status === 'yc_only' ? `YC ${c.batch || ''}` : c.big_tech ? '大厂 / 上市' : null)
  return (
    <>
      <Pill className={(t || TRUST.unverified).cls} title={(c.trust?.why || []).join('；')}>{(t || TRUST.unverified).label}</Pill>
      <Pill className="border-ink-700 bg-ink-800 text-ink-300" title="融资情况">{fund ? `融资 ${fund}` : '融资未知'}</Pill>
      <Pill className="border-ink-700 bg-ink-800 text-ink-300" title="公司规模">规模 {c.size || '未知'}</Pill>
    </>
  )
}

const CH_STATUS = {
  ok: ['已检索', 'text-mint'], failed: ['失败', 'text-red-700'], login_required: ['需要登录', 'text-amber'],
  captcha: ['验证码拦截', 'text-amber'], blocked: ['被拦截', 'text-red-700'], empty: ['检索了，0 结果', 'text-ink-300'],
  error: ['出错', 'text-red-700'], skipped: ['不抓（规则不允许）', 'text-ink-400'], not_run: ['还没运行', 'text-amber'],
  missing: ['巡检报告里没有', 'text-red-700'], pending: ['等下次抓取', 'text-ink-400'],
}

function Channels({ ch }) {
  if (!ch) return <Empty title="渠道报告还没生成" body="下一次更新后出现。" />
  const rows = Object.entries(ch.channels || {})
  const group = (k) => rows.filter(([, c]) => (k === 'auto' ? c.kind !== 'patrol' : c.kind === 'patrol'))
  return (
    <div className="space-y-6">
      <p className="text-sm text-ink-300">每个已确认渠道最近一次的检索情况。「程序自动抓取」每 2 天在 GitHub 上运行；「Chrome 巡检」每 2 天在你的 Mac 上用已登录的 Chrome 运行{ch.patrol_date ? `，最近一次是 ${ch.patrol_date}` : '，还没有运行过'}。</p>
      {[['auto', '程序自动抓取'], ['patrol', 'Chrome 巡检（需要登录的渠道）']].map(([k, title]) => (
        <div key={k}>
          <h3 className="mb-2 font-medium text-ink-50">{title}</h3>
          <div className="scroll-thin overflow-x-auto rounded-xl border border-ink-800 bg-ink-900/60">
            <table className="w-full min-w-[640px] text-sm">
              <thead><tr className="border-b border-ink-800 text-left text-xs text-ink-400">
                <th className="px-3 py-2 font-normal">渠道</th><th className="px-3 py-2 font-normal">状态</th><th className="px-3 py-2 font-normal">看了</th>
                <th className="px-3 py-2 font-normal">收录</th><th className="px-3 py-2 font-normal">网站在招</th><th className="px-3 py-2 font-normal">时间</th><th className="px-3 py-2 font-normal">卡点 / 说明</th></tr></thead>
              <tbody>
                {group(k).map(([key, c]) => {
                  const [label, cls] = CH_STATUS[c.status] || [c.status || '-', 'text-ink-300']
                  return (
                    <tr key={key} className="border-b border-ink-800 last:border-0">
                      <td className="px-3 py-2 text-ink-100">{c.name}</td>
                      <td className={`px-3 py-2 whitespace-nowrap ${cls}`}>{label}</td>
                      <td className="px-3 py-2 text-ink-300">{c.seen ?? '-'}</td>
                      <td className="px-3 py-2 text-ink-300">{c.collected ?? '-'}</td>
                      <td className="px-3 py-2 text-ink-50">{c.shown ?? 0}</td>
                      <td className="px-3 py-2 whitespace-nowrap text-xs text-ink-400">{c.at ? String(c.at).slice(0, 10) : '-'}</td>
                      <td className="px-3 py-2 text-xs text-ink-300">{c.note || ''}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </div>
  )
}

const DEFAULT_F = { lane: 'all', q: '', family: null, city: null, chinese: false, verified: false, hideBig: false, recent: false, sort: 'rec' }
const PAGE = 20

function Pager({ page, total, onPage }) {
  const pages = Math.ceil(total / PAGE)
  if (pages <= 1) return null
  return (
    <div className="mt-6 flex items-center justify-center gap-1.5 text-sm">
      <button disabled={page === 0} onClick={() => onPage(page - 1)} className="rounded-lg border border-ink-700 px-3 py-1.5 text-ink-100 disabled:opacity-40">上一页</button>
      {[...Array(pages)].map((_, i) => (
        <button key={i} onClick={() => onPage(i)} className={`h-8 w-8 rounded-lg ${i === page ? 'bg-brand text-white' : 'text-ink-300 hover:bg-ink-800'}`}>{i + 1}</button>
      ))}
      <button disabled={page >= pages - 1} onClick={() => onPage(page + 1)} className="rounded-lg border border-ink-700 px-3 py-1.5 text-ink-100 disabled:opacity-40">下一页</button>
    </div>
  )
}

function Robot({ className = 'h-8 w-8' }) {
  return (
    <svg viewBox="0 0 96 96" className={className} role="img" aria-label="Halfstack Intern">
      <rect width="96" height="96" rx="22" fill="#0C447C" />
      <line x1="48" y1="14" x2="48" y2="24" stroke="#85B7EB" strokeWidth="3" strokeLinecap="round" />
      <circle cx="48" cy="12" r="4" fill="#F0997B" />
      <rect x="22" y="24" width="52" height="44" rx="12" fill="#E6F1FB" />
      <line x1="30" y1="36" x2="42" y2="40" stroke="#0C447C" strokeWidth="3" strokeLinecap="round" />
      <line x1="66" y1="36" x2="54" y2="40" stroke="#0C447C" strokeWidth="3" strokeLinecap="round" />
      <circle cx="37" cy="47" r="4" fill="#0C447C" />
      <circle cx="59" cy="47" r="4" fill="#0C447C" />
      <path d="M38 60 Q43 56 48 60 Q53 64 58 60" fill="none" stroke="#0C447C" strokeWidth="3" strokeLinecap="round" />
      <path d="M78 30 Q83 38 78 42 Q73 38 78 30Z" fill="#85B7EB" />
      <rect x="34" y="72" width="28" height="12" rx="4" fill="#85B7EB" />
    </svg>
  )
}

function Welcome({ stats, onEnter }) {
  return (
    <div className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden px-6 text-center">
      <div className="pointer-events-none absolute inset-0" style={{ background: 'radial-gradient(55% 45% at 50% 38%, #b5d4f466 0%, transparent 70%)' }} />
      <div className="relative flex flex-col items-center">
        <Robot className="h-20 w-20 sm:h-24 sm:w-24" />
        <h1 className="mt-8 font-display text-4xl font-medium tracking-tight text-ink-50 sm:text-6xl">Halfstack Intern</h1>
        <p className="mt-3 text-sm text-ink-400 sm:text-base">懂一点技术的非技术实习：增长、产品运营、内容、社媒</p>
        <p className="mt-8 max-w-md text-[15px] leading-relaxed text-ink-300">有融资的 AI 初创公司，以及中小厂、大厂正在招的非技术实习。远程和国内六城线下，每 2 天更新。</p>
        <button onClick={onEnter} className="mt-10 inline-flex items-center gap-2 rounded-full bg-brand px-7 py-3 font-display text-[15px] font-normal tracking-wide text-white shadow-[0_8px_30px_-8px_#0c447c66] transition hover:brightness-105">查看岗位<span aria-hidden>→</span></button>
        {stats && <p className="mt-5 text-xs text-ink-400">AI 初创 {stats.startup_list ?? '-'} · 中小厂 {stats.sme_list ?? 0} · 大厂 {stats.big_tech_list ?? '-'} 个在招</p>}
      </div>
    </div>
  )
}

export default function App() {
  const [data, setData] = useState(null)
  const [changes, setChanges] = useState([])
  const [channels, setChannels] = useState(null)
  const [err, setErr] = useState(null)
  const [tab, setTab] = useState(() => { const t = store.get('tab3', 'picks'); return ['picks', 'startup', 'overseas', 'sme', 'bigtech', 'other', 'web3', 'companies', 'activity', 'channels', 'tracker'].includes(t) ? t : 'picks' })
  const [f, setFRaw] = useState(() => ({ ...DEFAULT_F, ...store.get('filters3', {}), q: '' }))
  const [page, setPage] = useState(0)
  const setF = v => { setFRaw(v); setPage(0) }
  const [mine, setMineRaw] = useState(() => store.get('mine2', {}))
  const [openCo, setOpenCo] = useState(null)
  // 第一次打开先显示 logo 欢迎页；点过「查看岗位」之后再打开就直接进列表
  const [welcome, setWelcome] = useState(() => !store.get('welcomed', false))
  const enter = () => { store.set('welcomed', true); setWelcome(false); window.scrollTo(0, 0) }
  const setMine = v => { setMineRaw(v); store.set('mine2', v) }

  useEffect(() => { store.set('tab3', tab); setPage(0) }, [tab])
  useEffect(() => { const { q, ...rest } = f; store.set('filters3', rest) }, [f])
  useEffect(() => {
    fetch('data/jobs.json', { cache: 'no-cache' }).then(r => r.json()).then(setData).catch(e => setErr(String(e)))
    fetch('data/changes.json', { cache: 'no-cache' }).then(r => r.json()).then(setChanges).catch(() => {})
    fetch('data/channels.json', { cache: 'no-cache' }).then(r => r.json()).then(setChannels).catch(() => {})
  }, [])

  const live = useMemo(() => (data?.jobs || []).filter(j => j.status === 'open'), [data])
  const filtered = useMemo(() => {
    const q = f.q.trim().toLowerCase()
    return live.filter(j => {
      if (!inTab(j, tab)) return false
      if (f.lane !== 'all' && j.lane !== f.lane) return false
      if (f.city && cityOf(j) !== f.city && !(j.also_cities || []).includes(f.city)) return false
      if (f.recent && (daysSince(j.posted_at || j.first_seen) ?? 0) > 7) return false
      if (f.family && j.role_family !== f.family) return false
      if (f.chinese && !j.company.chinese_team) return false
      if (f.verified && j.company.tier !== 'A') return false
      if (f.hideBig && j.company.big_tech) return false
      if (q && !`${j.title} ${j.company.name} ${j.company.one_liner || ''} ${j.location}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [live, f, tab])
  const picks = useMemo(() => {
    const ids = data?.stats?.top_picks || []
    return ids.map(id => live.find(j => j.id === id)).filter(Boolean)
  }, [data, live])
  const companies = useMemo(() => {
    const cs = groupCompanies(filtered)
    const tierRank = { A: 0, B: 1, C: 2 }
    if (f.sort === 'new') cs.sort((a, b) => a.newest - b.newest)
    else if (f.sort === 'jobs') cs.sort((a, b) => b.jobs.length - a.jobs.length)
    else cs.sort((a, b) => (a.big_tech - b.big_tech) || (tierRank[a.tier] - tierRank[b.tier]) || (b.score - a.score))
    return cs
  }, [filtered, f.sort])
  const families = useMemo(() => {
    const c = {}; live.filter(j => inTab(j, tab) && (f.lane === 'all' || j.lane === f.lane)).forEach(j => { c[j.role_family] = (c[j.role_family] || 0) + 1 })
    return Object.entries(c).sort((a, b) => b[1] - a[1])
  }, [live, f.lane, tab])
  const allCompanies = useMemo(() => groupCompanies(live), [live])
  const panelCo = openCo && allCompanies.find(c => c.name === openCo)
  const s = data?.stats
  const tabs = [['picks', '定向投递'], ['startup', 'AI 初创'], ['overseas', '海外 AI 初创'], ['sme', '中小厂'], ['bigtech', '大厂'], ['other', '其他公司'], ['companies', '公司库'], ['activity', '本周动态'], ['channels', '渠道报告'], ['tracker', '我的投递']]
  const isList = ['startup', 'overseas', 'sme', 'bigtech', 'other', 'web3', 'companies'].includes(tab)
  const shown = filtered.slice(page * PAGE, page * PAGE + PAGE)

  if (welcome) return <Welcome stats={data?.stats} onEnter={enter} />

  return (
    <div className="min-h-screen">
      <div className="glow-top pointer-events-none absolute inset-x-0 top-0 h-[420px]" />
      <header className="sticky top-0 z-40 border-b border-ink-800 bg-ink-900/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3">
          <a href="./" onClick={e => { e.preventDefault(); setWelcome(true) }} className="flex items-center gap-2.5">
            <Robot className="h-9 w-9" />
            <div className="whitespace-nowrap leading-tight"><div className="font-display text-[16px] font-medium tracking-tight text-ink-50">Halfstack Intern</div><div className="text-[11px] text-ink-400">AI 时代的非技术实习</div></div>
          </a>
          <nav className="ml-2 hidden min-w-0 gap-0.5 xl:flex">
            {tabs.map(([k, label]) => <button key={k} onClick={() => setTab(k)} className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-sm ${tab === k ? 'bg-brand-soft font-medium text-brand' : 'text-ink-300 hover:text-ink-50'}`}>{label}</button>)}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <a href={SUBMIT} target="_blank" rel="noreferrer" className="hidden items-center gap-1 rounded-lg border border-ink-700 px-3 py-1.5 text-sm text-ink-100 hover:border-ink-600 sm:inline-flex"><Icon d={I.plus} />提交岗位</a>
            <a href={REPO} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-lg bg-ink-50 px-3 py-1.5 text-sm font-medium text-ink-950 hover:bg-ink-100"><Icon d={I.star} />Star</a>
          </div>
        </div>
        <nav className="scroll-thin flex gap-1 overflow-x-auto px-4 pb-2 xl:hidden">
          {tabs.map(([k, label]) => <button key={k} onClick={() => setTab(k)} className={`shrink-0 rounded-lg px-3 py-1.5 text-sm ${tab === k ? 'bg-brand-soft font-medium text-brand' : 'text-ink-300'}`}>{label}</button>)}
        </nav>
      </header>

      <main className="relative mx-auto max-w-6xl px-4 pb-20">
        <section className="pb-8 pt-10 sm:pt-14">
          <div className="inline-flex items-center gap-2 rounded-full border border-ink-700 bg-ink-900/80 px-3 py-1 text-xs text-ink-300">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-mint" />
            {s ? `${new Date(s.updated_at).toLocaleDateString('zh-CN')} 已核实在招` : '加载中'}
          </div>
          <h1 className="mt-4 font-display text-3xl font-medium tracking-tight text-ink-50 sm:text-5xl">懂一点技术，<br className="sm:hidden" />就能进 AI 公司</h1>
          <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-ink-300">AI 初创公司为主，另有中小厂、大厂和其他公司正在招的<span className="text-ink-50">增长、GTM、市场、内容、社媒、运营、产品、BD</span>实习。远程和上海、深圳、广州、杭州、北京、香港线下都有，另有海外 AI 初创的远程岗。每 2 天更新，只显示 7 天内发布的岗位，超过 7 天自动下架。</p>
          {s && (
            <div className="mt-7 grid max-w-3xl grid-cols-2 gap-px overflow-hidden rounded-2xl border border-ink-800 bg-ink-800 sm:grid-cols-4">
              {[['今日新增', s.added_today], ['AI 初创在招', s.startup_list ?? '-'], ['海外 AI 初创', s.overseas_list ?? 0], ['中小厂在招', s.sme_list ?? 0]].map(([k, v]) => (
                <div key={k} className="bg-ink-900 px-4 py-3"><div className="text-2xl font-semibold text-ink-50">{v}</div><div className="text-xs text-ink-400">{k}</div></div>
              ))}
            </div>
          )}
        </section>

        {err && <Empty title="数据加载失败" body={err} />}
        {!data && !err && <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">{[...Array(6)].map((_, i) => <div key={i} className="h-56 animate-pulse rounded-2xl bg-ink-900" />)}</div>}

        {data && tab === 'picks' && (
          <>
            <div className="mb-4 rounded-xl border border-brand/30 bg-brand-soft px-4 py-3 text-sm text-ink-100">
              今天定向投递的 {picks.length} 个岗位，覆盖 AI 初创、海外、中小厂和大厂。公司都逐家核查过融资、团队、商业化、增长和实习能参与多深：只推靠谱度「高」的；某个类别没有「高」时，才用「中」补上，并写明缺哪一项。每家公司只推一个。点「公司背景核查」可以看到每一项的依据和来源链接。
            </div>
            {picks.length
              ? <div className="space-y-2.5">{picks.map(j => <JobRow key={j.id} j={j} mine={mine} setMine={setMine} showCompany onCompany={setOpenCo} />)}</div>
              : <Empty title="今天还没有推荐" body="数据更新后会自动生成。" />}
          </>
        )}

        {data && isList && (
          <>
            <div className="z-30 -mx-4 xl:sticky xl:top-[57px] mb-5 space-y-3 border-b border-ink-800/60 bg-ink-950/90 px-4 py-3 backdrop-blur-md">
              <div className="flex flex-wrap items-center gap-2">
                <Seg value={f.lane} onChange={v => setF({ ...f, lane: v, family: null, city: null })} options={[['all', '全部'], ['remote', '远程'], ['china_onsite', '线下']]} />
                <div className="relative min-w-[200px] flex-1">
                  <Icon d={I.search} className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
                  <input value={f.q} onChange={e => setF({ ...f, q: e.target.value })} placeholder="搜索公司、岗位、城市"
                    className="w-full rounded-lg border border-ink-700 bg-ink-900 py-2 pl-9 pr-3 text-sm text-ink-50 outline-none placeholder:text-ink-400 focus:border-brand" />
                </div>
                {tab === 'companies' && (
                  <select value={f.sort} onChange={e => setF({ ...f, sort: e.target.value })} className="rounded-lg border border-ink-700 bg-ink-900 px-2.5 py-2 text-sm text-ink-100 outline-none">
                    <option value="rec">推荐排序</option><option value="new">最新发布</option><option value="jobs">岗位最多</option>
                  </select>
                )}
              </div>
              <div className="scroll-thin flex items-center gap-1.5 overflow-x-auto pb-0.5">
                <Toggle on={!f.family} onClick={() => setF({ ...f, family: null })}>全部方向</Toggle>
                {families.map(([k]) => <Toggle key={k} on={f.family === k} onClick={() => setF({ ...f, family: f.family === k ? null : k })}>{FAMILY[k] || k}</Toggle>)}
                <span className="mx-1 h-4 w-px shrink-0 bg-ink-700" />
                <Toggle on={f.recent} onClick={() => setF({ ...f, recent: !f.recent })}>7 天内发布</Toggle>
                <Toggle on={f.chinese} onClick={() => setF({ ...f, chinese: !f.chinese })}>华人团队</Toggle>
                <Toggle on={f.verified} onClick={() => setF({ ...f, verified: !f.verified })}>融资已核实</Toggle>
                <Toggle on={f.hideBig} onClick={() => setF({ ...f, hideBig: !f.hideBig })}>隐藏大厂</Toggle>
              </div>
              {f.lane === 'china_onsite' && (
                <div className="scroll-thin flex items-center gap-1.5 overflow-x-auto pb-0.5">
                  <Toggle on={!f.city} onClick={() => setF({ ...f, city: null })}>全部城市</Toggle>
                  {CITIES.map(c => <Toggle key={c} on={f.city === c} onClick={() => setF({ ...f, city: f.city === c ? null : c })}>{c}</Toggle>)}
                </div>
              )}
            </div>
            {tab === 'sme' && <p className="mb-4 rounded-xl border border-ink-800 bg-ink-900/60 px-4 py-2.5 text-sm text-ink-300">中小厂：不是大厂，也不是早期初创。员工大约 15–2000 人，或者已经核实有稳定营收和客户（比如帆软、脉脉、长桥、Carousell）。每家都标了靠谱度；「未核实」和「低」的公司请先点「公司背景核查」再决定投不投。</p>}
            {tab === 'overseas' && <p className="mb-4 rounded-xl border border-ink-800 bg-ink-900/60 px-4 py-2.5 text-sm text-ink-300">海外 AI 初创里有北美、欧洲公司的远程岗，也有标着「需当地工作许可」的线下岗。线下岗（硅谷、纽约、巴黎）只作参考，因为没有当地工作许可不能入职，所以不会进定向投递。</p>}
            {f.lane === 'china_onsite' && <p className="mb-4 rounded-xl border border-amber/20 bg-amber/5 px-4 py-2.5 text-sm text-amber">线下岗位适合 4 月中旬回国后到岗。很多公司滚动招聘，可以提前投递沟通到岗时间。</p>}
            <div className="mb-3 flex items-center justify-between text-sm text-ink-400">
              <span>{tab === 'companies' ? `${companies.length} 家公司 · ${filtered.length} 个岗位` : `共 ${filtered.length} 个岗位 · 第 ${page + 1} 页`}</span>
              <button className="hover:text-ink-50" onClick={() => setF({ ...DEFAULT_F, lane: f.lane })}>重置筛选</button>
            </div>
            {tab === 'companies' && (companies.length
              ? <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">{companies.map(c => <CompanyCard key={c.name} c={c} onOpen={setOpenCo} mine={mine} />)}</div>
              : <Empty title="没有符合条件的公司" body="试试放宽筛选条件，或切换到「全部」。" />)}
            {tab !== 'companies' && (filtered.length
              ? <><div className="space-y-2.5">{shown.map(j => <JobRow key={j.id} j={j} mine={mine} setMine={setMine} showCompany onCompany={setOpenCo} />)}</div>
                  <Pager page={page} total={filtered.length} onPage={p => { setPage(p); window.scrollTo({ top: 0, behavior: 'smooth' }) }} /></>
              : <Empty title="没有符合条件的岗位" body="试试放宽筛选条件。" />)}
          </>
        )}
        {data && tab === 'activity' && <Activity changes={changes} />}
        {data && tab === 'channels' && <Channels ch={channels} />}
        {data && tab === 'tracker' && <Tracker mine={mine} setMine={setMine} />}

        <footer className="mt-20 flex flex-wrap items-center justify-between gap-3 border-t border-ink-800 pt-6 text-xs text-ink-400">
          <span>AI 初创实习 · 每 2 天早上更新</span>
          <span><a className="text-brand" href={SUBMIT} target="_blank" rel="noreferrer">提交岗位</a> · <a className="text-brand" href={REPO} target="_blank" rel="noreferrer">GitHub</a></span>
        </footer>
      </main>

      {panelCo && <CompanyPanel c={panelCo} onClose={() => setOpenCo(null)} mine={mine} setMine={setMine} />}
    </div>
  )
}
