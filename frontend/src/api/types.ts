// 백엔드(FastAPI) 응답 DTO. 필드명은 서버 JSON(camelCase) 그대로.

export type SessionStatus = 'OPEN' | 'CONFIRMED' | 'IN_PROGRESS' | 'CLOSED' | 'CANCELLED'
export type GameStatus = 'READY' | 'RUNNING' | 'PAUSED' | 'FINISHED' | 'CANCELLED'
export type ArticleStatus = 'PENDING' | 'GENERATED' | 'PUBLISHED' | 'REJECTED' | 'FAILED' | 'SUPERSEDED'

export type ThemeMode = 'dark' | 'light'
/** 상단 공지 크기(글자 · 높이 3단계) */
export type AnnouncementSize = 'small' | 'medium' | 'large'
/** 상단 공지 스타일: 기본 / 강조(연한 클럽 색 바탕) / 클럽 색(진한 바탕 + 흰 글씨) / 긴급(노란 바탕 + 깜박이는 표시) */
export type AnnouncementStyle = 'default' | 'highlight' | 'accent' | 'alert'

export interface CrestConfig {
  mode: 'auto' | 'design' | 'image'
  shape: 'shield' | 'circle' | 'rounded'
  pattern: 'solid' | 'stripes' | 'diagonal'
  primaryColor: string
  secondaryColor: string
  textColor: string
  text: string
  symbol: 'none' | 'ball' | 'star'
}

export interface ClubAppearance {
  crest: CrestConfig
  imageUrl: string | null
  defaultTheme: ThemeMode
  /** 탭 머리(메인 화면) 팀 마크 크기(px, 32~72, 기본 44) */
  crestSize: number
  updatedAt: string | null
}

export interface ClubAppearanceUpdate {
  crest?: CrestConfig
  imageDataUrl?: string | null
  defaultTheme?: ThemeMode
  crestSize?: number
}

export interface Club {
  clubId: number
  clubSlug: string
  clubName: string
  sportType: string
  timezone: string
  isAdmin: boolean
  appearance?: ClubAppearance
}

/** 와이어 상단 요약 줄 */
export interface ClubSummary {
  year: number
  activeMembers: number
  sessions: number
  articles: number
}

export interface ClubContent {
  operatingRules: string | null
  operatingRulesUpdatedAt: string | null
  announcement: string
  announcementUpdatedAt: string | null
  announcementSize: AnnouncementSize
  announcementStyle: AnnouncementStyle
}

export type ArticleType = 'PRE_MATCH' | 'POST_MATCH' | 'SESSION_RECAP' | 'MONTHLY_MVP' | 'NOTICE'

/**
 * 이달의 MVP 레이스(점수 자체는 비공개).
 * basis = points(2026-11부터): 최종 포인트 = 월간 승점(승 3 · 무 1) × 실력 점수 배율 / rise(이전): 실력 점수 상승률(%)
 */
export interface MvpCandidate {
  rank: number
  memberId: number
  name: string | null
  sessions: number
  games: number
  /** basis = rise일 때만 */
  risePercent?: number
  /** basis = points일 때: 최종 포인트(소수 둘째 자리) · 월간 승점 · 실력 점수 배율(소수 넷째 자리) · 그 달 승 · 무 · 패 */
  points?: number
  winPoints?: number
  ratio?: number
  wins?: number
  draws?: number
  losses?: number
}

export interface MvpRace {
  month: string // 'YYYY-MM'
  minSessions: number
  basis: 'points' | 'rise'
  candidates: MvpCandidate[]
  lastMonth: {
    month: string
    articleId: number | null
    /** metric = mvpPoints(포인트) | risePercent(이전 방식 상승률) */
    winners: { memberId: number; name: string | null; metric: string; value: number | null; risePercent: number | null }[]
  } | null
}

export interface AuthResponse {
  accessToken: string
  tokenType: string
  expiresAt: string
}

export interface Member {
  memberId: number
  name: string
  active: boolean
  joinedAt: string | null
  birthYear: number | null
  jerseyNumber: number | null
  profileImageUrl: string | null
  displayOrder: number | null
  /** 삭제한 선수(목록에서만 숨김, 기록은 보존). 관리자 '삭제한 선수' 목록에서만 true */
  deleted: boolean
  deletedAt: string | null
}

export interface PersonRef {
  memberId: number
  name: string
}

export interface SessionListItem {
  sessionId: number
  sessionDate: string
  title: string
  location: string | null
  status: SessionStatus
  teamCount: number | null
  confirmedAt: string | null
  closedAt: string | null
  deletedAt: string | null
  /** 원정 경기 일정(1팀 편성: 우리 팀 vs 원정팀) */
  away: boolean
  opponentId: number | null
  opponentName: string | null
  /** 일정별 공지(상시 공지와 별개, 줄바꿈 가능). 없으면 null */
  notice: string | null
  attendeeCount: number
  guestCount: number
}

export interface TeamMemberView extends PersonRef {
  assignType: 'AUTO' | 'MANUAL'
}

export interface GuestView {
  guestId: number
  name: string
  sessionTeamId?: number | null
}

export interface TeamView {
  sessionTeamId: number
  teamCode: string
  displayName: string
  /** 원정팀(선수 없음, 점수만) */
  opponent: boolean
  members: TeamMemberView[]
  guests: GuestView[]
  headcount: number
  avgRatingSnapshot?: number | null
  strengthSnapshot?: number | null
}

export interface TeamScore {
  sessionTeamId: number
  teamCode: string | null
  displayName: string | null
  opponent: boolean
  score: number
}

export interface SessionMatch {
  matchId: number
  gameNo: number
  status: GameStatus
  finalized: boolean
  teamA: TeamScore
  teamB: TeamScore
  winTeamId: number | null
  startedAt: string | null
  finishedAt: string | null
}

export interface SessionDetail extends Omit<SessionListItem, 'attendeeCount' | 'guestCount'> {
  attendees: PersonRef[]
  guests: GuestView[]
  headcount: number
  teams: TeamView[]
  balanceLabel: string | null
  matches: SessionMatch[]
  articleIds?: number[]
}

export interface Generation {
  reshuffleChanged?: boolean | null
  generationId: number
  sessionId: number
  status: string
  teamCount: number
  algorithmVersion: string
  configVersion: number
  seed: number
  candidateCount: number
  validCandidateCount: number
  toleranceFallback: boolean
  spreadPercent: number
  pairPenalty: number
  balanceLabel: string
  /** 1팀(원정 경기) 편성의 원정팀(원정팀 목록) */
  opponentId: number | null
  opponentName: string | null
  teams: {
    teamCode: string
    headcount: number
    avgRating: number
    strength: number | null
    pairPenalty: number
    members: PersonRef[]  // 선수별 Rating은 서버가 내보내지 않음
    guests: GuestView[]
  }[]
}

export interface MatchTeam {
  sessionTeamId: number
  teamCode: string | null
  displayName: string | null
  /** 원정팀(선수 없음, 골은 점수만) */
  opponent: boolean
  score: number
}

export interface MatchState {
  matchId: number
  sessionId: number
  gameNo: number
  status: GameStatus
  finalized: boolean
  finalizedAt: string | null
  teamA: MatchTeam
  teamB: MatchTeam
  durationSec: number
  elapsedSec: number
  remainingSec: number
  overtimeSec: number
  startedAt: string | null
  pausedAt: string | null
  pausedSeconds: number
  finishedAt: string | null
  endReason: string | null
  autoEnd: boolean
  earlyEndGoals: number | null
  winTeamId: number | null
  version: number
  serverTime: string
}

export interface MatchEventView {
  eventId: number
  matchId: number
  eventType: string
  teamId: number | null
  scorerMemberId: number | null
  scorerName: string | null
  assistMemberId: number | null
  assistName: string | null
  memberId: number | null
  ownGoal: boolean
  guestGoal: boolean
  elapsedSec: number | null
  remainingSec: number | null
  refEventId: number | null
  cancelled: boolean
  memo: string | null
  createdAt: string
}

export interface MatchDetailTeam extends MatchTeam {
  members: PersonRef[]
  guestCount: number
}

export interface MatchDetail extends Omit<MatchState, 'teamA' | 'teamB'> {
  teamA: MatchDetailTeam
  teamB: MatchDetailTeam
  events: MatchEventView[]
  /** 일정 상태. 일반 회원은 IN_PROGRESS(관리자가 첫 경기를 시작한 뒤)부터 다음 경기를 만들고 시작할 수 있다 */
  sessionStatus: SessionStatus
}

export interface LiveMatch extends MatchState {
  sessionDate: string
  sessionTitle: string
}

export interface NextSuggestion {
  sessionId: number
  nextGameNo: number
  /** 원정 경기: 우리 팀 vs 원정팀 고정 + 경기마다 출전 선수 고르기 */
  away: boolean
  roster?: PersonRef[]
  /** 직전 경기 출전 선수(기본 선택) */
  lineupMemberIds?: number[]
  blockedByMatchId: number | null
  suggestedTeamAId: number
  suggestedTeamBId: number
  teams: {
    sessionTeamId: number
    teamCode: string
    displayName: string
    opponent: boolean
    gamesPlayed: number
    consecutive: number
    lastPlayedGameNo: number | null
  }[]
}

export interface SessionSummary {
  sessionId: number
  status: SessionStatus
  away: boolean
  opponentName: string | null
  finishedCount: number
  unfinalizedCount: number
  readyCount: number
  activeCount: number
  totalGoals: number
  matches: {
    matchId: number
    gameNo: number
    status: GameStatus
    finalized: boolean
    teamA: string | null
    teamB: string | null
    teamAName: string | null
    teamBName: string | null
    scoreA: number
    scoreB: number
  }[]
  teamRecords: {
    sessionTeamId: number
    teamCode: string
    displayName: string
    opponent: boolean
    wins: number
    draws: number
    losses: number
    goalsFor: number
    goalsAgainst: number
  }[]
  topScorers: (PersonRef & { count: number })[]
  topAssists: (PersonRef & { count: number })[]
}

export interface MemberStat {
  birthYear: number | null
  memberId: number
  name: string
  active: boolean
  /** 선수 상세에서만 true 가능(삭제한 선수의 지난 기록 링크) */
  deleted?: boolean
  jerseyNumber: number | null
  games: number
  wins: number
  draws: number
  losses: number
  winRate: number | null
  goals: number
  assists: number
  ownGoals: number
  titleCount: number
  sessionsAttended: number
  lastPlayedDate: string | null
}

/** 관리자가 입력하는 선수 정보(프로필에 공개) */
export interface MemberProfile {
  joinedAt: string | null
  birthYear: number | null
  jerseyNumber: number | null
}

export interface MemberDetail {
  summary: MemberStat
  profile: MemberProfile
  recentForm: {
    matchId: number
    sessionDate: string
    gameNo: number
    result: 'W' | 'D' | 'L'
    goals: number
    assists: number
  }[]
  frequentTeammates: (PersonRef & { matches: number; wins: number; draws: number; winRate: number | null })[]
  bestWinRateTeammates: (PersonRef & { matches: number; winRate: number | null })[]
  frequentOpponents: (PersonRef & { matches: number; wins: number; losses: number; draws: number })[]
  /** 원정 기록(내부 기록과 별도) */
  away?: AwayMemberRecord
}

/** 원정팀 목록(원정 경기 상대는 여기서만 고른다). active=false = 숨긴 팀, sessions = 원정 일정 수(관리 화면에서만) */
export interface Opponent {
  opponentId: number
  name: string
  active?: boolean
  sessions?: number
}

/** 원정 경기 전적(우리 기준) */
export interface AwayRecord {
  matches: number
  wins: number
  draws: number
  losses: number
  goalsFor: number
  goalsAgainst: number
}

export interface AwayMemberRecord {
  games: number
  sessions: number
  wins: number
  draws: number
  losses: number
  winRate: number | null
  goals: number
  assists: number
  ownGoals: number
  recent: {
    matchId: number
    sessionDate: string
    gameNo: number
    opponentName: string | null
    result: 'W' | 'D' | 'L'
    scoreFor: number
    scoreAgainst: number
    goals: number
    assists: number
  }[]
}

/** 기록 탭 '원정' → 상대 팀 하나: 그 팀과의 원정 일정 · 경기 점수 + 그 팀 상대 우리 선수 기록 */
export interface AwayOpponentDetail {
  opponent: { opponentId: number; name: string; active: boolean }
  summary: AwayRecord & { sessions: number }
  sessions: (AwayRecord & {
    sessionId: number
    sessionDate: string
    title: string
    location: string | null
    matches: { matchId: number; gameNo: number; scoreFor: number; scoreAgainst: number; result: 'W' | 'D' | 'L' }[]
  })[]
  members: AwayOverview['members']
}

export interface AwayOverview {
  summary: AwayRecord & { sessions: number }
  opponents: (AwayRecord & { opponentId: number | null; opponentName: string | null; sessions: number; lastDate: string })[]
  recent: (AwayRecord & { sessionId: number; sessionDate: string; opponentName: string | null })[]
  members: (Omit<AwayMemberRecord, 'recent'> & { memberId: number; name: string; lastPlayedDate: string | null })[]
}

export interface Award {
  memberTitleId: number
  titleCode: string
  titleName: string
  memberId: number
  memberName: string | null
  periodStart: string
  periodEnd: string
  sessionId: number | null
  awardMethod: 'MANUAL' | 'AUTO'
  facts: { metric?: string; value?: number; tied?: boolean } | null
  note: string | null
  cancelled: boolean
  createdAt: string
}

export interface TitleType {
  titleTypeId: number
  titleCode: string
  titleName: string
  periodType: 'WEEKLY' | 'SESSION' | 'MONTHLY'
  awardMethod: 'MANUAL' | 'AUTO'
  autoRule: string | null
  countsAsMvp: boolean
  active: boolean
  displayOrder: number
}

export interface Article {
  articleId: number
  articleType: ArticleType
  sessionId: number | null
  /** 기사가 속한 일정 날짜(YYYY-MM-DD). 와이어·기록 탭에서 일정별로 묶을 때 사용 */
  sessionDate: string | null
  title: string | null
  summary: string | null
  tags: string[]
  status: ArticleStatus
  publishedAt: string | null
  createdAt: string
  generationNo: number
  parentArticleId: number | null
  /** 기본형 기사(AI 대신 템플릿으로 작성: 키 없음 · AI 실패) */
  basic: boolean
  modelName?: string
  errorMessage?: string | null
}

export interface InsightPayload {
  id: number
  type: string
  category: string
  importance: number
  subject: PersonRef | null
  facts: Record<string, unknown>
}

export interface ArticleMilestone {
  insightId: number
  memberId: number
  name: string
  record: string
  remaining: number
}

export interface ArticleDetail extends Article {
  content: string | null
  usedInsightIds: number[]
  members: PersonRef[]
  /** 기사 생성 당시의 모든 일정 이정표. 본문에 쓴 기록도 포함한다. */
  milestones?: ArticleMilestone[]
  /** 이전 서버 응답 호환용: 본문에서 사용하지 않은 이정표만 포함한다. */
  unusedMilestones?: ArticleMilestone[]
  requestJson?: { insights?: InsightPayload[]; requiredInsightIds?: number[] } | null
}

export interface ConfigItem {
  key: string
  value: string | number | boolean
  valueType: 'INT' | 'FLOAT' | 'BOOL' | 'STRING'
  defaultValue: string | number | boolean
  description: string
  choices: string[] | null
}

export interface AssignmentLog {
  logId: number
  action: 'ADD' | 'MOVE' | 'REMOVE'
  memberId: number | null
  guestId: number | null
  fromTeamId: number | null
  toTeamId: number | null
  reason: string | null
  createdAt: string
}

// WebSocket 메시지
export type WsMessage =
  | { type: 'HELLO'; clubId: number; serverTime: string }
  | { type: 'PONG'; serverTime: string }
  | { type: 'MATCH_UPDATED'; matchId: number; sessionId: number; match: MatchState }
  | { type: 'MATCH_EVENT'; matchId: number; sessionId: number; event: MatchEventView }
  | { type: 'SESSION_UPDATED'; sessionId: number; status: SessionStatus }
  | { type: 'TEAMS_UPDATED'; sessionId: number }
  | { type: 'ARTICLE_UPDATED'; articleId: number; status: ArticleStatus }
  | { type: 'TITLE_UPDATED'; memberTitleId: number }
  | { type: 'CLUB_CONTENT_UPDATED' }
  | { type: 'CLUB_APPEARANCE_UPDATED' }
  | { type: 'ACCOUNT_UPDATED'; clubId?: number }
  | { type: 'OPPONENTS_UPDATED'; opponentId: number }
  /** 서버가 보내는 메시지가 아님: 끊겼던 연결이 다시 붙었을 때 화면이 놓친 변경을 다시 불러오도록 클라이언트가 만든다 */
  | { type: 'RECONNECTED' }
