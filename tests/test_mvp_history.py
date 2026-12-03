from sqlalchemy import select
from app.core.database import SessionLocal
from app.core.timeutil import local_today
from app.models import AiArticle, MemberTitle


def test_public_history_months_replacement_and_private_articles(make_club):
    api = make_club('mvphistory')
    other = make_club('mvphistoryother')
    today = local_today('Asia/Seoul')
    year, month = today.year, today.strftime('%Y-%m')
    first = api.ok(api.post('/members', {'name': '첫 수상자'}), 201)['memberId']
    second = api.ok(api.post('/members', {'name': '새 수상자'}), 201)['memberId']
    def history(client=api, y=year):
        return client.ok(client.get('/monthly-mvp/history', params={'year': y}, admin=False))
    empty = history()
    assert len(empty['months']) == 12
    assert empty['months'][0]['month'] == f'{year}-12'
    assert all(not row['winners'] and row['articleId'] is None for row in empty['months'])
    api.ok(api.post(f'/members/{first}/monthly-mvp', {'month': month}))
    picked = api.ok(api.post(f'/members/{second}/monthly-mvp', {'month': month, 'replace': True}))
    row = next(r for r in history()['months'] if r['month'] == month)
    assert [w['name'] for w in row['winners']] == ['새 수상자']
    assert row['articleId'] == picked['articleId']
    assert all(not r['winners'] for r in history(other)['months'])
    assert all(not r['winners'] for r in history(y=year - 1)['months'])
    # 공동 수상 이력도 빠짐없이 표시하고, 비공개 발표 기사는 링크하지 않는다.
    with SessionLocal() as db:
        award = db.scalar(select(MemberTitle).where(MemberTitle.member_id == second))
        db.add(MemberTitle(club_id=award.club_id, title_type_id=award.title_type_id, member_id=first,
                           period_start=award.period_start, period_end=award.period_end, award_method='AUTO'))
        article = db.get(AiArticle, picked['articleId'])
        article.published_yn = False
        article.status = 'REJECTED'
        db.commit()
    row = next(r for r in history()['months'] if r['month'] == month)
    assert {w['memberId'] for w in row['winners']} == {first, second}
    assert row['articleId'] is None
    assert 'facts' not in row['winners'][0]
    for invalid in ('bad', '0', '9999'):
        assert api.get('/monthly-mvp/history', params={'year': invalid}, admin=False).status_code == 422
