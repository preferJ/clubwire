export type MemberSortKey = 'number' | 'name' | 'age'
export type SortableMember = { memberId: number; name: string; jerseyNumber?: number | null; birthYear?: number | null }
const collator = new Intl.Collator('ko', { numeric: true, sensitivity: 'base' })

/** 원본/선택 상태는 유지한다. 미입력은 방향과 무관하게 마지막, 동률은 이름·ID 순. */
export function sortMembers<T extends SortableMember>(members: readonly T[], key: MemberSortKey, reverse = false): T[] {
  return [...members].sort((a, b) => {
    const byName = collator.compare(a.name, b.name)
    if (key === 'name') return (reverse ? -byName : byName) || a.memberId - b.memberId
    const av = key === 'number' ? a.jerseyNumber : a.birthYear
    const bv = key === 'number' ? b.jerseyNumber : b.birthYear
    if (av == null || bv == null) return (av == null ? 1 : 0) - (bv == null ? 1 : 0) || byName || a.memberId - b.memberId
    return (reverse ? bv - av : av - bv) || byName || a.memberId - b.memberId
  })
}
