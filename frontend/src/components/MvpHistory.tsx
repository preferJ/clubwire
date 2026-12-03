import { MonthlyMvpPicker } from './MonthlyMvpPicker'
import { Link, useSearchParams } from 'react-router-dom'
import { request } from '../api/client'
import { useClub, useClubEvent } from '../lib/club'
import { todayIso } from '../lib/format'
import { useAsync } from '../lib/hooks'
import { ErrorBox, Loading } from './ui'
import { Icon } from './Icon'

type History = { year: number; minSessions: number; months: {
  month: string; future: boolean; articleId: number | null
  winners: { memberTitleId: number; memberId: number; name: string | null; awardMethod: string; points: number }[]
  ranking: { rank: number; memberId: number; name: string | null; points: number; winPoints: number; ratio: number }[]
}[] }
const pointsLabel = (points: number) => `${points.toLocaleString('ko-KR', { maximumFractionDigits: 2 })} PT`

export function MvpHistory() {
  const { slug, isAdmin } = useClub()
  const [params, setParams] = useSearchParams()
  const currentMonth = todayIso().slice(0, 7)
  const raw = params.get('month') || ''
  const oldYear = params.get('year') || ''
  // 기존 연도 링크는 해당 연도의 마지막 달로 연결한다.
  const fallback = /^\d{4}$/.test(oldYear) && Number(oldYear) >= 1900 && oldYear < currentMonth.slice(0, 4) ? `${oldYear}-12` : currentMonth
  const selected = /^\d{4}-(0[1-9]|1[0-2])$/.test(raw) && raw >= '1900-01' && raw <= currentMonth ? raw : fallback
  const [year, monthNumber] = selected.split('-').map(Number)
  const history = useAsync(() => request<History>(slug, 'GET', '/monthly-mvp/history', { query: { year, month: monthNumber } }), [slug, year, monthNumber])
  useClubEvent(e => {
    if (e.type === 'TITLE_UPDATED' || e.type === 'ARTICLE_UPDATED' || e.type === 'SESSION_UPDATED' || e.type === 'MATCH_UPDATED' || e.type === 'RECONNECTED') history.reload()
  })
  const selectMonth = (value: string) => setParams({ tab: 'mvp', month: value }, { replace: true })
  const shift = (step: number) => {
    const date = new Date(year, monthNumber - 1 + step, 1)
    selectMonth(`${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`)
  }
  const from = { path: `/c/${slug}/records?tab=mvp&month=${selected}`, tab: 'records' as const }
  const month = history.data?.months.find(m => m.month === selected)
  return <>
    <div className="row between" role="group" aria-label="MVP 기록 월 선택">
      <button className="icon-btn" aria-label="이전 달" disabled={selected <= '1900-01'} onClick={() => shift(-1)}>◀</button>
      <label className="field" style={{ margin: 0 }}>MVP 기록
        <input type="month" className="input" aria-label="조회할 월" min="1900-01" max={currentMonth} value={selected}
          onChange={e => { if (e.target.value) selectMonth(e.target.value) }} />
      </label>
      <button className="icon-btn" aria-label="다음 달" disabled={selected >= currentMonth} onClick={() => shift(1)}>▶</button>
    </div>
    <button className="chip" aria-pressed={selected === currentMonth} onClick={() => selectMonth(currentMonth)}>이번 달</button>
    {history.error ? <ErrorBox error={history.error} onRetry={history.reload} /> : !month ? <Loading /> : <>
      <section className="card stack" style={{ gap: 12 }}>
        <div className="row between"><h2 style={{ margin: 0, fontSize: 18 }}>{year}년 {monthNumber}월 MVP</h2>
          <span className="tag gold"><Icon name="trophy" size={14} /> {month.winners.length > 1 ? '공동 MVP' : '선정 기록'}</span>
        </div>
        {month.winners.length ? month.winners.map(winner => <Link key={winner.memberTitleId}
          to={`/c/${slug}/members/${winner.memberId}`} className="row between" style={{ color: 'var(--ink)', minHeight: 44 }}>
          <span className="stack"><strong>{winner.name || '선수'}</strong><small className="muted">{winner.awardMethod === 'MANUAL' ? '운영진 선정' : '수상 기록'}</small></span>
          <strong style={{ color: 'var(--gold-ink)' }}>{pointsLabel(winner.points)}</strong>
        </Link>) : <span className="small muted">아직 선정된 MVP가 없습니다. 아래에서 월간 포인트 순위를 확인하세요.</span>}
        {isAdmin && <MonthlyMvpPicker key={`${slug}-${selected}`} month={selected} onSaved={history.reload} />}
        {month.articleId != null && <Link className="btn block" to={`/c/${slug}/articles/${month.articleId}`} state={{ from }}>MVP 발표 기사 보기</Link>}
      </section>
      <section className="card stack" style={{ gap: 12 }}>
        <h3 style={{ margin: 0, fontSize: 16 }}>월간 포인트 TOP 3</h3>
        <p className="small muted">월 {history.data?.minSessions}회 이상 참가 · 승점 1점 이상인 선수 기준. 실제 MVP 선정과는 별개입니다.</p>
        {month.ranking.length ? month.ranking.map(p => <Link key={p.memberId} to={`/c/${slug}/members/${p.memberId}`}
          className="list-row" style={{ color: 'var(--ink)' }}>
          <span className="row"><b className="tag gold">{p.rank}위</b><strong>{p.name || '선수'}</strong></span>
          <span className="stack" style={{ textAlign: 'right', gap: 4 }}><b>{pointsLabel(p.points)}</b><small className="muted">승점 {p.winPoints} × {p.ratio}</small></span>
        </Link>) : <p className="small muted">아직 순위 조건을 충족한 선수가 없습니다.</p>}
        <p className="small muted">확정된 내부 경기 기준 · 승리 3점, 무승부 1점 × 실력 점수 배율. 기록이 변경되면 과거 월도 다시 계산됩니다. 동점 처리 후 3위까지 표시하며 공동 순위를 포함합니다.</p>
      </section>
    </>}
  </>
}
