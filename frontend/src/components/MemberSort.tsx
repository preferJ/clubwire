import { useState } from 'react'
import { useClub } from '../lib/club'
import { useAsync } from '../lib/hooks'
import { sortMembers, type MemberSortKey, type SortableMember } from '../lib/memberSort'

export function useMemberSort(profiles: readonly SortableMember[] = []) {
  const [sort, setSort] = useState<MemberSortKey>('name')
  const [reverse, setReverse] = useState(false)
  return { sort, setSort, reverse, setReverse,
    apply: <T extends SortableMember,>(members: readonly T[]) => sortMembers(members.map(m => { const p = profiles.find(p => p.memberId === m.memberId); return p ? { ...m, birthYear: p.birthYear, jerseyNumber: p.jerseyNumber } : m }), sort, reverse) }
}

export function MemberSort({ value }: { value: ReturnType<typeof useMemberSort> }) {
  const labels = { number: '등번호순', name: '이름순', age: '나이순' }
  const direction = value.sort === 'age' ? (value.reverse ? '어린 순' : '많은 순')
    : value.sort === 'number' ? (value.reverse ? '높은 번호순' : '낮은 번호순') : (value.reverse ? 'ㅎ → ㄱ' : 'ㄱ → ㅎ')
  return <div className="stack" style={{ gap: 4 }}>
    <div className="chips" role="group" aria-label="선수 정렬">
      {(['number', 'name', 'age'] as const).map(key => <button type="button" key={key} className="chip"
        aria-pressed={value.sort === key} onClick={() => { value.setSort(key); value.setReverse(false) }}>{labels[key]}</button>)}
      <button type="button" className="chip" aria-label={`정렬 방향 변경: 현재 ${direction}`} onClick={() => value.setReverse(!value.reverse)}>{direction} ↕</button>
    </div>
    {value.sort !== 'name' && <small className="muted">{value.sort === 'age' ? '출생연도 기준 · 나이' : '등번호'} 미입력은 마지막에 표시합니다.</small>}
  </div>
}

/** 간략 명단만 받는 경기/일정 화면에서 정렬용 프로필을 보충한다. */
export function useProfileMemberSort() {
  const { api } = useClub()
  const profiles = useAsync(() => api.members(true), [api])
  const sorting = useMemberSort(profiles.data)
  return { ...sorting, profileError: profiles.error, profileReload: profiles.reload }
}
