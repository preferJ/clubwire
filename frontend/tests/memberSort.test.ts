import { sortMembers } from '../src/lib/memberSort'
const people = [
  { memberId: 1, name: '하나', jerseyNumber: null, birthYear: null },
  { memberId: 2, name: '나다', jerseyNumber: 10, birthYear: 2000 },
  { memberId: 3, name: '가나', jerseyNumber: 2, birthYear: 1990 },
  { memberId: 4, name: '가나', jerseyNumber: 0, birthYear: 2000 },
  { memberId: 5, name: '가나', jerseyNumber: 2, birthYear: 1990 },
]
function expectOrder(actual: typeof people, expected: number[]) {
  if (actual.map(p => p.memberId).join(',') !== expected.join(',')) throw new Error(JSON.stringify(actual))
}
expectOrder(sortMembers(people, 'number'), [4, 3, 5, 2, 1])
expectOrder(sortMembers(people, 'number', true), [2, 3, 5, 4, 1])
expectOrder(sortMembers(people, 'age'), [3, 5, 4, 2, 1])
expectOrder(sortMembers(people, 'age', true), [4, 2, 3, 5, 1])
expectOrder(sortMembers(people, 'name'), [3, 4, 5, 2, 1])
expectOrder(sortMembers(people, 'name', true), [1, 2, 3, 4, 5])
expectOrder(people, [1, 2, 3, 4, 5])
const picked = new Set([2, 4])
const sorted = sortMembers(people, 'age').filter(p => picked.has(p.memberId))
if (sorted.length !== 2 || !sorted.some(p => p.memberId === 4)) throw new Error('선택 상태 변경')
console.log('member sorting: 8 checks passed')
