import { Link, useSearchParams } from 'react-router-dom'
import { request } from '../api/client'
import { useClub, useClubEvent } from '../lib/club'
import { todayIso } from '../lib/format'
import { useAsync } from '../lib/hooks'
import { ErrorBox, Loading } from './ui'
import { Icon } from './Icon'

type History = { year: number; months: {
  month: string; future: boolean; articleId: number | null
  winners: { memberTitleId: number; memberId: number; name: string | null; awardMethod: string }[]
}[] }

export function MvpHistory() {
  const { slug } = useClub()
  const [params, setParams] = useSearchParams()
  const currentYear = Number(todayIso().slice(0, 4))
  const raw = params.get('year') || ''
  const year = /^\d{4}$/.test(raw) && Number(raw) >= 1900 && Number(raw) <= currentYear ? Number(raw) : currentYear
  const history = useAsync(() => request<History>(slug, 'GET', '/monthly-mvp/history', { query: { year } }), [slug, year])
  useClubEvent(e => {
    if (e.type === 'TITLE_UPDATED' || e.type === 'ARTICLE_UPDATED' || e.type === 'RECONNECTED') history.reload()
  })
  const selectYear = (value: number) => setParams({ tab: 'mvp', year: String(value) }, { replace: true })
  const from = { path: `/c/${slug}/records?tab=mvp&year=${year}`, tab: 'records' as const }
  return <>
    <div className="row between" role="group" aria-label="MVP 기록 연도">
      <button className="icon-btn" aria-label="이전 연도" disabled={year <= 1900} onClick={() => selectYear(year - 1)}>◀</button>
      <h2>{year}년 MVP 기록</h2>
      <button className="icon-btn" aria-label="다음 연도" disabled={year >= currentYear} onClick={() => selectYear(year + 1)}>▶</button>
    </div>
    <p className="small muted">월별로 선정된 MVP입니다. 공동 수상자는 함께 표시하며 취소된 선정은 제외합니다.</p>
    {history.error ? <ErrorBox error={history.error} onRetry={history.reload} /> : !history.data || history.data.year !== year ? <Loading /> :
      history.data.months.filter(month => !month.future).map(month => <section className="card stack" key={month.month} style={{ gap: 12 }}>
        <div className="row between"><h3 style={{ margin: 0, fontSize: 16 }}>{Number(month.month.slice(5))}월</h3>
          {month.winners.length > 0 && <span className="tag gold"><Icon name="trophy" size={14} /> {month.winners.length > 1 ? '공동 MVP' : '이달의 MVP'}</span>}
        </div>
        {month.winners.length ? month.winners.map(winner => <Link key={winner.memberTitleId}
          to={`/c/${slug}/members/${winner.memberId}`} className="row between" style={{ color: 'var(--ink)', minHeight: 40 }}>
          <strong>{winner.name || '선수'}</strong><span className="small muted">{winner.awardMethod === 'MANUAL' ? '운영진 선정' : '수상 기록'} <Icon name="chevron" size={14} /></span>
        </Link>) : <span className="small muted">{month.future ? '아직 시작되지 않은 달입니다.' : '선정된 MVP가 없습니다.'}</span>}
        {month.articleId != null && <Link className="btn block" to={`/c/${slug}/articles/${month.articleId}`} state={{ from }}>MVP 발표 기사 보기</Link>}
      </section>)}
  </>
}
