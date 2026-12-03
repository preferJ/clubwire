import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { monthlyMvpApi } from '../api/monthlyMvp'
import { useClub, useClubEvent } from '../lib/club'
import { useAsync } from '../lib/hooks'
import { useToast } from '../lib/toast'
import { Icon } from './Icon'
import { MemberSort, useMemberSort } from './MemberSort'
import { ErrorBox, Loading, Sheet } from './ui'

export function MonthlyMvpPicker({ month, onSaved }: { month: string; onSaved: () => void }) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const close = useCallback(() => { if (!busy) setOpen(false) }, [busy])
  return <>
    <button type="button" className="btn primary block" onClick={() => setOpen(true)}>
      <Icon name="trophy" size={18} />{month} MVP 선정 · 변경
    </button>
    <Sheet open={open} onClose={close} labelledBy="monthly-mvp-title">
      <div className="row between">
        <h2 id="monthly-mvp-title">{month} MVP 선정</h2>
        <button type="button" className="icon-btn" onClick={close} disabled={busy} aria-label="닫기"><Icon name="close" /></button>
      </div>
      <p className="small muted">기록실에서 보고 있는 {month}의 MVP를 선정합니다. 선수를 선택하고 선정 버튼을 누르면 발표 기사를 작성해 게시합니다.</p>
      {open && <PlayerSelection month={month} onSaved={onSaved} busy={busy} onBusy={setBusy} />}
    </Sheet>
  </>
}

function PlayerSelection({ month, onSaved, busy, onBusy }: {
  month: string; onSaved: () => void; busy: boolean; onBusy: (value: boolean) => void
}) {
  const { api, slug } = useClub()
  // 과거 월에 활동했던 비활성 선수도 선정할 수 있다. 삭제한 선수는 제외한다.
  const members = useAsync(() => api.members(true), [api])
  const sorting = useMemberSort()
  const [memberId, setMemberId] = useState('')
  const [query, setQuery] = useState('')
  const players = (members.data ?? []).filter(m => !m.deleted)
  const chosen = players.find(m => m.memberId === Number(memberId))
  if (members.error) return <ErrorBox error={members.error} onRetry={members.reload} />
  if (!members.data) return <Loading rows={2} />
  if (!players.length) return <p className="notice gray">선정할 선수가 없습니다. 먼저 선수를 등록해 주세요.</p>
  return <div className="stack">
    <fieldset disabled={busy} style={{ border: 0, margin: 0, padding: 0 }} className="stack">
      <label className="field">선수 검색<input type="search" className="input" value={query} onChange={e => setQuery(e.target.value)} placeholder="이름 검색" /></label>
      <MemberSort value={sorting} />
      <label className="field">MVP로 선정할 선수
        <select className="input" value={memberId} onChange={e => setMemberId(e.target.value)}>
          <option value="">선수를 선택하세요</option>
          {sorting.apply(players.filter(m => m.name.includes(query.trim()) || m.memberId === Number(memberId))).map(m =>
            <option key={m.memberId} value={m.memberId}>{m.name}{m.jerseyNumber != null ? ` · #${m.jerseyNumber}` : ''}{m.birthYear ? ` · ${m.birthYear}년생` : ''}{!m.active ? ' · 비활성' : ''}</option>)}
        </select>
      </label>
    </fieldset>
    {chosen && <SelectionForm key={`${slug}-${month}-${chosen.memberId}`} month={month} memberId={chosen.memberId}
      name={chosen.name} onSaved={onSaved} onBusy={onBusy} />}
  </div>
}

function SelectionForm({ memberId, name, month, onSaved, onBusy }: {
  memberId: number; name: string; month: string; onSaved: () => void; onBusy: (value: boolean) => void
}) {
  const { slug } = useClub()
  const api = useMemo(() => monthlyMvpApi(slug), [slug])
  const selected = useAsync(() => api.status(month), [api, month])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const toast = useToast()
  const pending = selected.data?.articleStatus === 'PENDING'
  useEffect(() => {
    if (!pending) return
    const timer = window.setInterval(selected.reload, 3000)
    return () => window.clearInterval(timer)
  }, [pending, selected.reload])
  useClubEvent((event) => {
    if (event.type === 'TITLE_UPDATED'
      || (event.type === 'ARTICLE_UPDATED' && event.articleId === selected.data?.articleId)
      || event.type === 'RECONNECTED') selected.reload()
  })

  const d = selected.data
  const same = d?.winners.length === 1 && d.winners[0].memberId === memberId
  const submit = async () => {
    if (!d || selected.error || busy) return
    const replace = d.winners.length > 0 && !same
    if (replace && !window.confirm(`${month} MVP(${d.winners.map((w) => w.name).join(', ')})를 ${name} 선수로 변경할까요? 기존 수상과 기사는 이력으로 보관하고 새 발표 기사를 만듭니다.`)) return
    setError(null)
    setBusy(true)
    onBusy(true)
    try {
      const result = await api.select(memberId, month, replace)
      selected.setData(result)
      onSaved()
      toast.show(result.changed ? `${name} 선수를 ${month} MVP로 선정했어요` : '이미 이달의 MVP로 선정된 선수예요')
    } catch (e) {
      setError(e)
      void selected.reload()
    } finally {
      setBusy(false)
      onBusy(false)
    }
  }

  if (selected.error) return <ErrorBox error={selected.error} onRetry={selected.reload} />
  if (!d) return <Loading rows={2} />
  return (
    <div className="stack">
      <div className={`notice ${same ? 'green' : 'gray'}`}>
        {d.winners.length ? `현재 ${month} MVP: ${d.winners.map((w) => w.name).join(', ')}` : '아직 선정된 MVP가 없습니다.'}
      </div>
      {error ? <p className="small" role="alert" style={{ color: 'var(--warn-ink)' }}>{errorMessage(error)}</p> : null}
      <button type="button" className="btn primary lg block" disabled={busy || same} onClick={submit}>
        {busy ? '선정 중…' : same ? '선정 완료' : `${name} 선수 MVP 선정`}
      </button>
      {d.articleId ? (
        <div className="stack" role="status" style={{ gap: 6 }}>
          {pending ? <p className="small muted">MVP 발표 기사를 작성하고 있습니다. 완료되면 자동 게시됩니다.</p> : null}
          {d.articleStatus === 'FAILED' ? <p className="small" style={{ color: 'var(--warn-ink)' }}>MVP 선정은 완료됐지만 기사 작성에 실패했습니다. 기사 관리에서 다시 쓰기를 눌러 주세요.</p> : null}
          {d.articleStatus === 'PUBLISHED'
            ? <Link className="btn block" to={`/c/${slug}/articles/${d.articleId}`}>MVP 기사 보기 <Icon name="chevron" size={16} /></Link>
            : <Link className="btn block" to={`/c/${slug}/admin/articles?articleType=MONTHLY_MVP&articleId=${d.articleId}`}>기사 작성 상태 확인 <Icon name="chevron" size={16} /></Link>}
        </div>
      ) : null}
    </div>
  )
}
