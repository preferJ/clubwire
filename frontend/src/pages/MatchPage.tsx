import { MemberSort, useProfileMemberSort } from '../components/MemberSort'
import { GameAccessNotice, useSessionAccess } from '../lib/gameAccess'
// S04 LIVE 관전 + A05 골 기록 · 수정 · 취소(경기 시작 후 확정 전까지 승인된 참석자) + (관리자) A04 경기 진행 · A06 기록 확정/다음 경기

import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { MatchDetail, MatchDetailTeam, MatchEventView, SessionDetail } from '../api/types'
import { Icon } from '../components/Icon'
import { NextMatchSheet } from '../components/NextMatchSheet'
import { AdminButton, ErrorBox, Loading, Sheet, Switch, TeamBadge } from '../components/ui'
import { useClub, useClubEvent } from '../lib/club'
import { fmtClock, GAME_STATUS_LABEL, newIdempotencyKey, OPPONENT_COLOR, teamColor, teamLabel, teamMark } from '../lib/format'
import { useAction, useAsync, useMatchClock } from '../lib/hooks'
import { ThemeToggle } from '../lib/theme'

export function MatchPage() {
  const { matchId } = useParams()
  const id = Number(matchId)
  const { api, slug, isAdmin, connected } = useClub()
  const detail = useAsync(() => api.match(id), [api, id])
  const { busy, run } = useAction()
  const [goalTeam, setGoalTeam] = useState<number | null>(null)
  const [editing, setEditing] = useState<MatchEventView | null>(null)
  const [nextOpen, setNextOpen] = useState(false)
  const [rosterOpen, setRosterOpen] = useState(false)

  useClubEvent((msg) => {
    if (msg.type === 'MATCH_UPDATED' && msg.matchId === id && detail.data) {
      const m = msg.match
      detail.setData({ ...detail.data, ...m, teamA: { ...detail.data.teamA, ...m.teamA }, teamB: { ...detail.data.teamB, ...m.teamB } })
    }
    if (msg.type === 'MATCH_EVENT' && msg.matchId === id) detail.reload()
    // 관리자가 첫 경기를 시작하면(일정 '진행 중') 일반 회원도 시작 · 다음 경기 버튼이 열린다
    if (msg.type === 'SESSION_UPDATED' && detail.data && msg.sessionId === detail.data.sessionId) detail.reload()
  })

  const d = detail.data
  const clock = useMatchClock(d)
  const access = useSessionAccess(d?.sessionId)

  const act = async (action: 'start' | 'pause' | 'resume' | 'end' | 'cancel' | 'finalize' | 'unfinalize', ok?: string) => {
    if (action === 'cancel' && !window.confirm('이 경기를 취소할까요?')) return
    if (action === 'end' && !window.confirm('경기를 종료할까요?')) return
    if (await run(() => api.matchAction(id, action), ok)) detail.reload()
  }

  if (detail.error) return <ErrorBox error={detail.error} onRetry={detail.reload} />
  if (!d) return <div className="page"><Loading /></div>

  const live = d.status === 'RUNNING' || d.status === 'PAUSED'
  const editable = isAdmin && !d.finalized && d.status !== 'CANCELLED'
  // 경기 진행(3-21): 일시정지 · 재개 · 종료는 관리자 또는 승인된 참석자. 경기 시작 · 다음 경기 · 시작 전 취소는
  // 관리자, 또는 관리자가 첫 경기를 시작한 뒤(일정 '진행 중')의 일반 회원. 기록 확정 · 해제는 관리자만
  const sessionLive = d.sessionStatus === 'IN_PROGRESS' || (isAdmin && d.sessionStatus === 'CONFIRMED')
  const canRun = access.canControl && (isAdmin || d.sessionStatus === 'IN_PROGRESS')
  // 골 · 도움 기록 · 수정 · 취소: 경기가 시작된 뒤 확정 전까지 관리자 또는 승인된 참석자
  const goalOpen = access.canControl && (live || d.status === 'FINISHED') && !d.finalized
  // 수정으로 대체된 골(새 골의 refEventId가 가리키는 골)은 타임라인에서 숨기고, 고친 골에 '수정됨'을 붙인다
  const replaced = new Set(d.events.filter((e) => e.eventType === 'GOAL' && e.refEventId != null).map((e) => e.refEventId))
  const goals = d.events.filter((e) => e.eventType === 'GOAL' && !replaced.has(e.eventId))
    .sort((a, b) => (b.elapsedSec ?? 0) - (a.elapsedSec ?? 0) || b.eventId - a.eventId)
  const teamOf = (tid: number | null) => (tid === d.teamA.sessionTeamId ? d.teamA : d.teamB)
  const winner = d.winTeamId ? teamOf(d.winTeamId) : null
  // 원정 경기: TEAM A = 우리 팀, TEAM B = 원정팀(선수 없음, 골은 점수만). 출전 선수는 시작 전에도 고칠 수 있다
  const away = d.teamA.opponent || d.teamB.opponent
  const color = (t: MatchDetailTeam) => (t.opponent ? OPPONENT_COLOR : teamColor(t.teamCode))

  return (
    <>
      <section className="scoreboard" aria-label="점수판">
        <div className="row between">
          <Link to={`/c/${slug}/sessions/${d.sessionId}`} className="icon-btn" aria-label="일정으로" style={{ color: 'var(--sports-ink)', marginLeft: -10 }}>
            <Icon name="back" size={22} />
          </Link>
          <div className="row">
            {d.status === 'RUNNING' ? <span className="live-badge">LIVE</span>
              : <span className="status-badge" style={{ background: d.status === 'PAUSED' ? 'var(--gold)' : 'var(--sports-control)', color: d.status === 'PAUSED' ? 'var(--on-light)' : 'var(--sports-ink)' }}>
                {d.finalized ? '확정' : GAME_STATUS_LABEL[d.status]}
              </span>}
            <span className="small" style={{ color: 'var(--sports-muted)' }}>{d.gameNo}경기</span>
          </div>
          <div className="row" style={{ flexShrink: 0, gap: 4 }}><ThemeToggle /><AdminButton onDark /></div>
        </div>

        <div className="score-row">
          <TeamCol t={d.teamA} win={winner === d.teamA} />
          <div className="score" aria-label={`${d.teamA.score} 대 ${d.teamB.score}`}>{d.teamA.score}:{d.teamB.score}</div>
          <TeamCol t={d.teamB} win={winner === d.teamB} />
        </div>

        <div className="stack" style={{ alignItems: 'center', gap: 8 }}>
          {live && access.canControl ? (
            <div className="row between" style={{ width: '100%' }}>
              <button type="button" className="night-btn" disabled={busy}
                onClick={() => act(d.status === 'RUNNING' ? 'pause' : 'resume')}>
                <Icon name={d.status === 'RUNNING' ? 'pause' : 'play'} size={18} stroke={2} />
                {d.status === 'RUNNING' ? '일시정지' : '재개'}
              </button>
              <Clock d={d} clock={clock} />
              <button type="button" className="night-btn" disabled={busy} onClick={() => act('end')}>
                <Icon name="stop" size={16} stroke={2} />종료
              </button>
            </div>
          ) : (
            <Clock d={d} clock={clock} />
          )}
          <div className="progress" aria-hidden="true"><span style={{ width: `${clock.progress * 100}%` }} /></div>
          <div className="small" style={{ color: 'var(--sports-muted)' }}>
            {d.status === 'READY' ? `${Math.round(d.durationSec / 60)}분 경기 · 시작 전`
              : d.status === 'FINISHED' ? <>{winner ? <b className="win-text">{teamLabel(winner)} 승</b> : '무승부'}{d.endReason === 'TIME_UP' ? ' · 시간 종료' : d.endReason === 'EARLY_GOAL' ? ' · 조기 종료' : ''}</>
                : `남은 시간 · ${d.autoEnd ? '0이 되면 자동 종료' : '[종료]를 눌러 끝내요'}`}
          </div>
        </div>
      </section>

      <div className="row small muted" style={{ padding: '10px 16px', background: 'var(--card)', borderBottom: '1px solid var(--line)' }}>
        <span style={{ width: 8, height: 8, borderRadius: 4, background: connected ? 'var(--green)' : 'var(--line-strong)' }} />
        {connected ? '실시간 연결됨' : '연결 중…'}
        {isAdmin ? ''
          : d.status === 'READY' && !canRun ? ' · 첫 경기는 관리자가 시작해요'
            : d.finalized || d.status === 'CANCELLED' ? ' · 확정 · 취소된 경기는 관리자만 고칠 수 있어요'
              : access.canControl ? ' · 참석자 경기 진행 가능 · 기록 확정은 관리자' : ' · 경기 관람 중'}
      </div>

      <main className="page">
        <GameAccessNotice access={access} />
        {d.status === 'READY' && canRun ? (
          <div className="stack">
            <button type="button" className="btn primary lg block" disabled={busy} onClick={() => act('start', '경기를 시작했어요')}>
              <Icon name="play" size={18} stroke={2} />경기 시작
            </button>
            <button type="button" className="link-btn" style={{ color: 'var(--warn-ink)' }} onClick={() => act('cancel')}>
              {isAdmin ? '경기 취소' : '대진을 잘못 만들었어요(경기 취소)'}
            </button>
          </div>
        ) : d.status === 'READY' ? (
          <div className="notice gray">첫 경기는 관리자가 시작해요. 첫 경기가 시작되면 그 뒤로는 계정 연결이 승인된 일정 참석자가 경기를 진행하고 다음 경기를 만들 수 있어요.</div>
        ) : null}

        {live && access.canControl ? (
          <div className="grid2" style={{ gap: 10 }}>
            {[d.teamA, d.teamB].map((t) => (
              <button key={t.sessionTeamId} type="button" className="goal-btn" style={{ background: color(t) }}
                onClick={() => setGoalTeam(t.sessionTeamId)}>
                <Icon name="plus" size={30} stroke={2} />{teamLabel(t)} 골
              </button>
            ))}
          </div>
        ) : null}

        {d.status === 'FINISHED' && !d.finalized && access.canControl ? (
          <section className="card stack" style={{ gap: 10 }}>
            <div className="row between">
              <b>기록 검토</b>
              <span className="status-badge gold">확정 전</span>
            </div>
            <p className="small muted">
              {isAdmin ? '골 기록이 맞는지 확인하고 확정하세요. 확정하면 승패 · 개인 기록 · 팀 밸런스 계산에 반영돼요. 확정하지 않은 경기는 [일정마감] 때 순서대로 자동 확정돼요.'
                : '빠진 골은 추가하고, 틀린 골은 타임라인에서 고쳐 주세요. 확정은 관리자가 하거나 [일정마감] 때 자동으로 돼요.'}
            </p>
            <div className="grid2">
              {[d.teamA, d.teamB].map((t) => (
                <button key={t.sessionTeamId} type="button" className="btn sm" onClick={() => setGoalTeam(t.sessionTeamId)}>
                  {teamLabel(t)} 골 추가
                </button>
              ))}
            </div>
            {isAdmin ? (
              <>
                <button type="button" className="btn dark lg block" disabled={busy} onClick={() => act('finalize', '기록을 확정했어요')}>
                  <Icon name="check" size={20} stroke={2} />기록 확정
                </button>
                <button type="button" className="link-btn" style={{ color: 'var(--warn-ink)' }} onClick={() => act('cancel')}>이 경기 취소(기록 안 함)</button>
              </>
            ) : null}
          </section>
        ) : null}

        {d.status === 'FINISHED' && sessionLive && canRun ? (
          <section className="stack">
            <button type="button" className="btn primary lg block" onClick={() => setNextOpen(true)}>
              <Icon name="plus" size={18} stroke={2} />다음 경기 만들기
            </button>
            {isAdmin ? (
              <div className={d.finalized ? 'grid2' : 'stack'}>
                <Link className="btn sm" to={`/c/${slug}/admin/sessions/${d.sessionId}/close`}>오늘 끝내기(일정마감)</Link>
                {d.finalized ? (
                  <button type="button" className="btn sm" disabled={busy}
                    onClick={() => window.confirm('확정을 해제하고 기록을 고칠까요?') && act('unfinalize', '확정을 해제했어요')}>
                    확정 해제
                  </button>
                ) : null}
              </div>
            ) : <p className="small muted center">오늘 경기를 모두 마치면 관리자가 [일정마감]을 해요.</p>}
          </section>
        ) : null}

        <section className="section">
          <h2 style={{ fontSize: 15, fontWeight: 700 }}>타임라인</h2>
          {goals.length === 0 ? <p className="small muted">아직 골이 없어요.</p> : null}
          {goals.map((e) => (
            <GoalRow key={e.eventId} e={e} team={teamOf(e.teamId)} other={teamOf(e.teamId) === d.teamA ? d.teamB : d.teamA}
              canChange={goalOpen && !e.cancelled} onEdit={() => setEditing(e)}
              onCancel={async () => {
                if (!window.confirm('이 골을 취소할까요? (기록은 남고 점수만 빠집니다)')) return
                if (await run(() => api.cancelGoal(id, e.eventId), '골을 취소했어요')) detail.reload()
              }} />
          ))}
        </section>

        <section className={away ? 'stack' : 'grid2'}>
          {[d.teamA, d.teamB].filter((t) => !t.opponent).map((t) => (
            <div key={t.sessionTeamId} className="card flat stack" style={{ gap: 6 }}>
              <span className="small" style={{ fontWeight: 700, color: teamColor(t.teamCode) }}>
                {teamLabel(t)} 출전 {t.members.length + t.guestCount}
              </span>
              <span style={{ fontSize: 13, lineHeight: 1.6 }}>
                {[...t.members.map((m) => m.name), ...Array.from({ length: t.guestCount }, (_, i) => `게스트${t.guestCount > 1 ? i + 1 : ''}`)].join(' · ')
                  || (away ? '출전 선수를 골라 주세요' : '경기 시작 시 확정')}
              </span>
            </div>
          ))}
        </section>
        {editable && (d.status !== 'READY' || away) ? (
          <button type="button" className="link-btn" onClick={() => setRosterOpen(true)}>
            {d.status === 'READY' ? '출전 선수 바꾸기' : '출전 명단 수정(결장 · 교체 투입)'}
          </button>
        ) : null}
      </main>

      {access.canControl && goalTeam ? (
        <GoalSheet d={d} teamId={goalTeam} onClose={() => setGoalTeam(null)} onDone={() => { setGoalTeam(null); detail.reload() }} />
      ) : null}
      {access.canControl && editing ? (
        <GoalSheet d={d} teamId={editing.teamId ?? d.teamA.sessionTeamId} editing={editing} onClose={() => setEditing(null)}
          onDone={() => { setEditing(null); detail.reload() }} />
      ) : null}
      <NextMatchSheet sessionId={d.sessionId} open={nextOpen && access.canControl} onClose={() => setNextOpen(false)} />
      {rosterOpen ? <RosterSheet d={d} onClose={() => setRosterOpen(false)} onChanged={detail.reload} /> : null}
    </>
  )
}

function TeamCol({ t, win }: { t: MatchDetailTeam; win: boolean }) {
  return (
    <div className={`score-team ${win ? 'win' : ''}`}>
      <TeamBadge code={teamMark(t)} size={46} onDark opponent={t.opponent} />
      <span className="row" style={{ gap: 4, textAlign: 'center' }}>{teamLabel(t)}{win ? <span className="win-mark">승</span> : null}</span>
    </div>
  )
}

function Clock({ d, clock }: { d: MatchDetail; clock: ReturnType<typeof useMatchClock> }) {
  const over = clock.overtime > 0 && d.status !== 'FINISHED'
  return (
    <div className="clock" role="timer" aria-live="off" style={over ? { color: 'var(--gold)' } : undefined}>
      {d.status === 'FINISHED' ? fmtClock(clock.elapsed) : over ? `+${fmtClock(clock.overtime)}` : fmtClock(clock.remaining)}
    </div>
  )
}

function GoalRow({ e, team, other, canChange, onEdit, onCancel }: {
  e: MatchEventView
  team: MatchDetailTeam
  other: MatchDetailTeam
  canChange: boolean
  onEdit: () => void
  onCancel: () => void
}) {
  // 원정팀 골은 득점자 없이 점수만, 원정팀 자책골은 우리 골(득점자 없음)
  const opponentGoal = team.opponent && !e.ownGoal
  const who = opponentGoal ? teamLabel(team)
    : e.ownGoal && !e.scorerName ? teamLabel(other)
      : (e.guestGoal ? '게스트' : e.scorerName ?? '?') + (e.ownGoal ? ` (${teamLabel(other)})` : '')
  const note = opponentGoal ? '점수만 기록' : e.ownGoal && !e.scorerName ? '원정팀 자책골' : e.assistName ? `도움 ${e.assistName}` : '도움 없음'
  return (
    <div className={`timeline-item ${e.cancelled ? 'cancelled' : ''}`}>
      <time>{fmtClock(e.elapsedSec ?? 0)}</time>
      <span className="mini-badge" style={{ background: e.cancelled ? 'var(--line-strong)' : team.opponent ? OPPONENT_COLOR : teamColor(team.teamCode) }}>{teamMark(team)}</span>
      <div className="stack" style={{ flex: 1, gap: 0 }}>
        <span className="who" style={{ fontWeight: 700 }}>{e.ownGoal ? `자책골 · ${who}` : `골 · ${who}`}</span>
        <span className="small muted">
          {e.cancelled ? '취소됨' : note}{e.refEventId != null && !e.cancelled ? ' · 수정됨' : ''}
        </span>
      </div>
      {canChange ? (
        <span className="row" style={{ gap: 6 }}>
          <button type="button" className="btn sm" style={{ border: 0, background: 'var(--soft)' }} onClick={onEdit}>수정</button>
          <button type="button" className="btn sm" style={{ border: 0, background: 'var(--soft)', color: 'var(--warn-ink)' }} onClick={onCancel}>취소</button>
        </span>
      ) : null}
    </div>
  )
}

/** A05 골 기록 시트. editing이 있으면 그 골을 고친다: 득점 팀 · 자책 · 득점자 · 도움 · (끝난 경기면) 득점 시각 */
function GoalSheet({ d, teamId, editing, onClose, onDone }: {
  d: MatchDetail
  teamId: number
  editing?: MatchEventView
  onClose: () => void
  onDone: () => void
}) {
  const { api } = useClub()
  const memberSort = useProfileMemberSort()
  const { busy, run } = useAction()
  const idemKey = useMemo(() => newIdempotencyKey(), [])
  const [tid, setTid] = useState(teamId)
  const team = tid === d.teamA.sessionTeamId ? d.teamA : d.teamB
  const other = tid === d.teamA.sessionTeamId ? d.teamB : d.teamA
  const [own, setOwn] = useState(editing?.ownGoal ?? false)
  const [scorer, setScorer] = useState<number | 'guest' | null>(editing ? (editing.guestGoal ? 'guest' : editing.scorerMemberId) : null)
  const [assist, setAssist] = useState<number | null>(editing?.assistMemberId ?? null)
  const finished = d.status === 'FINISHED'
  const startMinute = editing ? Math.floor((editing.elapsedSec ?? 0) / 60) : Math.round(d.durationSec / 60)
  const [minute, setMinute] = useState(startMinute)

  // 득점 팀이나 자책을 바꾸면 고를 수 있는 선수가 달라지므로 득점자 · 도움을 다시 고른다
  const changeTeam = (v: number) => {
    setTid(v)
    setScorer(null)
    setAssist(null)
  }
  const changeOwn = (v: boolean) => {
    setOwn(v)
    setScorer(null)
    setAssist(null)
  }

  const scorerTeam = own ? other : team
  const scorerOptions = [...memberSort.apply(scorerTeam.members).map((m) => ({ id: m.memberId as number | 'guest', name: m.name })),
    ...(scorerTeam.guestCount > 0 ? [{ id: 'guest' as const, name: '게스트' }] : [])]
  const assistOptions = memberSort.apply(team.members.filter((m) => m.memberId !== scorer))
  // 원정 경기: 원정팀 골(자책 아님)은 점수만, 원정팀 자책골은 득점자 없이 우리 골
  const scoreOnly = (team.opponent && !own) || (own && other.opponent)
  const needScorer = !scoreOnly

  const submit = async () => {
    if (needScorer && scorer === null) return
    const body = {
      teamId: tid,
      scorerMemberId: scoreOnly || scorer === 'guest' ? null : scorer,
      guestGoal: !scoreOnly && scorer === 'guest',
      ownGoal: own,
      assistMemberId: own || team.opponent ? null : assist,
    }
    const at = Math.max(0, Math.min(d.durationSec * 3, minute * 60))
    const r = editing
      // 득점 시각은 끝난 경기에서 분을 바꿨을 때만 보낸다(그대로면 원래 초 단위 시각 유지)
      ? await run(() => api.editGoal(d.matchId, editing.eventId, { ...body, elapsedSec: finished && minute !== startMinute ? at : null }),
        '골 기록을 고쳤어요')
      : await run(() => api.addGoal(d.matchId, { ...body, elapsedSec: finished ? at : null, idempotencyKey: idemKey }))
    if (r) onDone()
  }

  return (
    <Sheet open onClose={onClose} labelledBy="goal-title">
      <div className="row between">
        <div className="row"><TeamBadge code={teamMark(team)} size={32} opponent={team.opponent} /><h2 id="goal-title">{teamLabel(team)} 골 {editing ? '수정' : '기록'}</h2></div>
      </div>

      {editing ? (
        <div className="segmented" role="group" aria-label="득점 팀" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
          {[d.teamA, d.teamB].map((t) => (
            <button key={t.sessionTeamId} type="button" aria-pressed={tid === t.sessionTeamId} onClick={() => changeTeam(t.sessionTeamId)}>
              {teamLabel(t)} 골
            </button>
          ))}
        </div>
      ) : null}

      <div className="row between" style={{ padding: '10px 12px', borderRadius: 12, background: 'var(--bg)' }}>
        <div className="stack" style={{ gap: 2 }}>
          <b style={{ fontSize: 14 }}>{team.opponent ? '우리 선수 자책골' : '자책골'}</b>
          <span className="small muted">
            {team.opponent ? `켜면 ${teamLabel(other)} 출전 선수 중에서 고릅니다`
              : other.opponent ? `켜면 ${teamLabel(other)}의 자책골로 기록합니다(득점자 없음)`
                : `켜면 상대(${teamLabel(other)}) 선수 중에서 고릅니다`}
          </span>
        </div>
        <Switch checked={own} onChange={changeOwn} label="자책골" />
      </div>

      <MemberSort value={memberSort} />
      {memberSort.profileError ? <ErrorBox error={memberSort.profileError} onRetry={memberSort.profileReload} /> : null}
      {scoreOnly ? (
        <p className="notice gray" style={{ margin: 0 }}>
          {team.opponent ? `${teamLabel(team)}의 골은 득점자 없이 점수만 기록해요.` : `${teamLabel(other)} 자책골로 ${teamLabel(team)}에 1점을 올려요.`}
        </p>
      ) : (
        <section className="section">
          <h3 className="small muted" style={{ fontWeight: 700 }}>{own ? `자책한 선수 (${teamLabel(other)})` : '득점자'}</h3>
          <div className="grid3" style={{ gap: 6 }}>
            {scorerOptions.map((o) => (
              <button key={String(o.id)} type="button" className="pick" aria-pressed={scorer === o.id} onClick={() => setScorer(o.id)}>
                {o.name}
              </button>
            ))}
          </div>
        </section>
      )}

      {!own && !team.opponent ? (
        <section className="section">
          <h3 className="small muted" style={{ fontWeight: 700 }}>도움 (선택)</h3>
          <div className="grid3" style={{ gap: 6 }}>
            <button type="button" className="pick alt" aria-pressed={assist === null} onClick={() => setAssist(null)}>없음</button>
            {assistOptions.map((m) => (
              <button key={m.memberId} type="button" className="pick alt" aria-pressed={assist === m.memberId} onClick={() => setAssist(m.memberId)}>
                {m.name}
              </button>
            ))}
          </div>
        </section>
      ) : null}

      {finished ? (
        <label className="field">
          득점 시각(경기 시작 후 몇 분)
          <input className="input" type="number" min={0} max={Math.round(d.durationSec / 60) * 3} value={minute}
            onChange={(e) => setMinute(Number(e.target.value))} />
        </label>
      ) : null}

      <button type="button" className="btn primary lg block" disabled={busy || (needScorer && scorer === null)} onClick={submit}>
        {busy ? (editing ? '저장 중…' : '기록 중…') : editing ? '고친 내용 저장' : own ? '자책골 기록'
          : team.opponent ? `${teamLabel(team)} 골 기록` : '골 기록'}
      </button>
    </Sheet>
  )
}

/** 출전 명단 수정: 결장(빼기) / 교체 투입(넣기) */
function RosterSheet({ d, onClose, onChanged }: { d: MatchDetail; onClose: () => void; onChanged: () => void }) {
  const { api } = useClub()
  const memberSort = useProfileMemberSort()
  const { busy, run } = useAction()
  const [session, setSession] = useState<SessionDetail | null>(null)
  useEffect(() => {
    api.session(d.sessionId).then(setSession).catch(() => setSession(null))
  }, [api, d.sessionId])

  const inMatch = new Set([...d.teamA.members, ...d.teamB.members].map((m) => m.memberId))
  const benchFor = (teamId: number) =>
    (session?.teams.find((t) => t.sessionTeamId === teamId)?.members ?? []).filter((m) => !inMatch.has(m.memberId))

  return (
    <Sheet open onClose={onClose} labelledBy="roster-title">
      <h2 id="roster-title">{d.status === 'READY' ? '출전 선수 바꾸기' : '출전 명단 수정'}</h2>
      <MemberSort value={memberSort} />
      {memberSort.profileError ? <ErrorBox error={memberSort.profileError} onRetry={memberSort.profileReload} /> : null}
      <p className="small muted">골/도움 기록이 있는 선수는 뺄 수 없어요.</p>
      {[d.teamA, d.teamB].filter((t) => !t.opponent).map((t) => (
        <section key={t.sessionTeamId} className="section">
          <h3 className="small" style={{ fontWeight: 700, color: teamColor(t.teamCode) }}>{teamLabel(t)}</h3>
          <div className="row wrap" style={{ gap: 6 }}>
            {memberSort.apply(t.members).map((m) => (
              <button key={m.memberId} type="button" className="name-chip" disabled={busy}
                onClick={async () => { if (await run(() => api.removeMatchMember(d.matchId, m.memberId), `${m.name} 결장 처리`)) onChanged() }}>
                {m.name} ✕
              </button>
            ))}
          </div>
          {benchFor(t.sessionTeamId).length ? (
            <div className="row wrap" style={{ gap: 6 }}>
              {memberSort.apply(benchFor(t.sessionTeamId)).map((m) => (
                <button key={m.memberId} type="button" className="name-chip guest" disabled={busy}
                  onClick={async () => { if (await run(() => api.addMatchMember(d.matchId, m.memberId, t.sessionTeamId), `${m.name} 투입`)) onChanged() }}>
                  + {m.name}
                </button>
              ))}
            </div>
          ) : null}
        </section>
      ))}
      <button type="button" className="btn block" onClick={onClose}>닫기</button>
    </Sheet>
  )
}
