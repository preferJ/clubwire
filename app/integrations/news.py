"""공식 언론 RSS의 보도 제목만 수집한다. 기사 본문/사건 발생일을 추측하지 않는다."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
import re
import threading
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx
from app.core.config import settings

FEEDS = tuple(f'https://www.yna.co.kr/rss/{section}.xml' for section in ('sports', 'entertainment', 'culture', 'economy')) + (
    'https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=07',
)
SOURCE_NAMES = {'www.yna.co.kr': '연합뉴스', 'yna.co.kr': '연합뉴스', 'news.sbs.co.kr': 'SBS'}
SOURCE_HOSTS = set(SOURCE_NAMES)
_CACHE = (0.0, [], 'empty')
_LOCK = threading.Lock()
# 사건 자체의 미래 발생, 미확인 소문, 피해 사건은 스포츠 농담 소재에서 제외.
EXCLUDE = ('예정', '전망', '예고', '내일', '내년', '루머', '확인되지', '의혹', '사망', '참사', '성폭', '자살', '전쟁')
ANGLES = {
    'comeback': (('역전', '설욕', '연패 탈출', '재기', '반등', '반전', '재도약'), ('REVENGE', 'NEMESIS', 'WIN_STREAK', 'LOSING', 'COMEBACK')),
    'market': (('계약', '이적', 'FA', '연봉', '영입', '몸값'), ('GOAL', 'SCORING', 'ASSIST', 'TITLE', 'DUO')),
    'record': (('신기록', '최다', '연속', '우승', '통산', '돌파', '달성', '대기록'), ('STREAK', 'MILESTONE', 'TITLE', 'GOAL', 'UNBEATEN')),
    'delivery': (('배달', '배송', '택배'), ('ASSIST', 'DUO')),
    'weather': (('한파', '폭염', '추위', '더위'), ('GOAL', 'WIN_STREAK', 'JINX')),
    'economy': (('금리', '적립', '흑자', '수익'), ('WIN_STREAK', 'UNBEATEN', 'TITLE')),
    'culture': (('흥행', '관객', '시청률'), ('NEMESIS', 'REVENGE', 'DUO')),
    'debut': (('데뷔', '첫 출전', '첫 무대'), ('FIRST_APPEARANCE',)),
}


def parse_time(value):
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (ValueError, AttributeError):
        d = parsedate_to_datetime(value)
    if d.tzinfo is None:
        raise ValueError('timezone missing')
    return d.astimezone(timezone.utc)


def clean(value):
    return re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', '', value or ''))).strip()


def valid_item(item, as_of):
    try:
        p = urlsplit(item['url'])
        published = parse_time(item['publishedAt'])
        occurred = parse_time(item['occurredAt']) if item.get('occurredAt') else None
        title = item['title']
        if p.scheme != 'https' or p.hostname not in SOURCE_HOSTS or p.username or p.password:
            return False
        if not as_of - timedelta(hours=settings.WIRE_NEWS_MAX_AGE_HOURS) <= published <= as_of:
            return False
        if occurred and occurred > as_of:
            return False
        if any(word in title for word in EXCLUDE):
            return False
        # 미래 연도/명시 날짜를 다룬 제목은 이미 보도됐어도 제외한다.
        for y in re.findall(r'(?<!\d)(20\d{2})년?', title):
            if int(y) > as_of.year:
                return False
        for m, d in re.findall(r'(\d{1,2})월\s*(\d{1,2})일', title):
            if datetime(as_of.year, int(m), int(d), tzinfo=timezone.utc).date() > as_of.date():
                return False
        return bool(title) and item.get('source') == SOURCE_NAMES[p.hostname]
    except (ValueError, TypeError, KeyError, OverflowError):
        return False


def parse_feed(content, source='연합뉴스'):
    if len(content) > 1_000_000 or b'<!DOCTYPE' in content.upper() or b'<!ENTITY' in content.upper():
        raise ValueError('unsafe feed')
    root = ElementTree.fromstring(content)
    items = []
    for node in root.findall('.//item')[:40]:
        title, url = clean(node.findtext('title'))[:200], clean(node.findtext('link'))
        try:
            published = parse_time(node.findtext('pubDate')).isoformat()
        except (ValueError, TypeError, AttributeError, OverflowError):
            continue
        items.append({'id': sha256(url.encode()).hexdigest()[:16], 'title': title, 'url': url,
                      'source': source, 'publishedAt': published, 'occurredAt': None,
                      'timeBasis': 'published_report', 'facts': title})
    return items


class CollectionStatus(str):
    def __new__(cls, value, details=None):
        obj = super().__new__(cls, value)
        obj.details = details or {}
        return obj


def collect(*, force_refresh=False):
    global _CACHE
    with _LOCK:
        now = time.monotonic()
        expires, cached, status = _CACHE
        if not force_refresh and now < expires:
            return deepcopy(cached), CollectionStatus(status, {**getattr(status, 'details', {}), 'cached': True})
        items, successes, feeds = [], 0, []
        with httpx.Client(timeout=settings.WIRE_NEWS_TIMEOUT_SEC, follow_redirects=False) as client:
            for url in FEEDS:
                started = time.monotonic()
                detail = {'url': url, 'source': SOURCE_NAMES[urlsplit(url).hostname]}
                try:
                    target = url
                    for redirect in range(3):
                        with client.stream('GET', target, headers={'User-Agent': 'Clubwire/1.0 RSS'}) as response:
                            detail['httpStatus'] = response.status_code
                            if response.is_redirect:
                                from urllib.parse import urljoin
                                nxt = urljoin(target, response.headers.get('location', ''))
                                parsed = urlsplit(nxt)
                                if (redirect == 2 or parsed.scheme != 'https' or parsed.username or parsed.password
                                        or SOURCE_NAMES.get(parsed.hostname) != detail['source']):
                                    raise ValueError('untrusted feed redirect')
                                target = nxt
                                continue
                            response.raise_for_status()
                            content = bytearray()
                            for chunk in response.iter_bytes():
                                content.extend(chunk)
                                if len(content) > 1_000_000:
                                    raise ValueError('feed too large')
                        parsed_items = parse_feed(bytes(content), detail['source'])
                        items.extend(parsed_items)
                        detail.update(status='ok', itemCount=len(parsed_items))
                        successes += 1
                        break
                except (httpx.HTTPError, ValueError, ElementTree.ParseError) as exc:
                    detail.update(status='failed', errorType=type(exc).__name__)
                finally:
                    detail['elapsedMs'] = round((time.monotonic() - started) * 1000)
                    feeds.append(detail)
        status = CollectionStatus('ok' if successes else 'unavailable',
                                  {'feeds': feeds, 'candidateCount': len(items), 'cached': False})
        _CACHE = (now + (settings.WIRE_NEWS_CACHE_SEC if successes else 60), items, status)
        return deepcopy(items), status


def select_news(items, insights, as_of, maximum=3):
    types = ' '.join(str(i.get('type', '')) for i in insights)
    ranked = []
    for item in items:
        if not valid_item(item, as_of):
            continue
        matches = [angle for angle, (words, kinds) in ANGLES.items()
                   if any(w in item['title'] for w in words) and any(k in types for k in kinds)]
        sports = any(w in item['title'] for w in ('축구', '풋살', '야구', '배구', '농구', '골프', '테니스',
                     '당구', '선수', '대표팀', '감독', '득점', 'FA', '이적', '리그', '우승'))
        # 기업 계약·인증을 선수 몸값/통산 기록과 단어만으로 연결하지 않는다.
        matches = [a for a in matches if a not in ('market', 'record') or sports]
        if matches:
            angle = matches[0]
            kinds = ANGLES[angle][1]
            linked = [i['id'] for i in insights if any(k in i.get('type', '') for k in kinds)]
            ranked.append((len(matches) + (3 if sports else 0), item['publishedAt'],
                           {**item, 'connection': angle, 'matchedInsightIds': linked}))
    selected, seen_titles, seen_urls = [], [], set()
    from difflib import SequenceMatcher
    for _, _, item in sorted(ranked, key=lambda r: (r[0], r[1]), reverse=True):
        title = re.sub(r'\W', '', item['title'])
        if item['url'] in seen_urls or any(SequenceMatcher(None, title, t).ratio() > .75 for t in seen_titles):
            continue
        if any(s['connection'] == item['connection'] for s in selected):
            continue
        selected.append(item)
        seen_titles.append(title)
        seen_urls.add(item['url'])
        if len(selected) >= min(3, maximum):
            break
    return selected if maximum > 0 else []


def enrich(payload, as_of):
    """원본 시각/뉴스를 보존한다. 뉴스가 없던 프리뷰만 원본 시각 이전 보도를 재조회한다."""
    result = deepcopy(payload)
    style = result.setdefault('articleSettings', {
        'articleStyle': settings.WIRE_ARTICLE_STYLE, 'spiceLevel': settings.WIRE_SPICE_LEVEL,
        'useTrendingNews': settings.WIRE_USE_TRENDING_NEWS, 'maxTrendingTopics': settings.WIRE_MAX_TRENDING_TOPICS,
        'articleLength': settings.WIRE_ARTICLE_LENGTH, 'newsRegion': 'KR'})
    result.setdefault('editorialAsOf', as_of.isoformat())
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=timezone.utc)
    try:
        cutoff = min(as_of, parse_time(result['editorialAsOf']))
    except (ValueError, TypeError, AttributeError):
        result['newsContext'] = []
        result['newsCollection'] = {'status': 'invalid_cutoff'}
        return result
    snapshot = result.get('newsContext')
    retry_empty_preview = snapshot == [] and result.get('articleType') == 'PRE_MATCH'
    if snapshot is not None and not retry_empty_preview:
        result['newsContext'] = select_news(snapshot, result.get('insights', []), cutoff, style['maxTrendingTopics']) if style['useTrendingNews'] else []
        return result
    result['newsContext'] = []
    result['newsCollection'] = {'status': 'disabled', 'asOf': cutoff.isoformat()}
    if not style['useTrendingNews'] or style['maxTrendingTopics'] == 0 or result.get('articleType') == 'MONTHLY_MVP':
        return result
    if settings.ai_provider_resolved != 'openai':
        result['newsCollection']['status'] = 'template_mode'
        return result
    try:
        # 관리자 다시 쓰기는 성공/실패 캐시 모두 우회해 실제 RSS를 재조회한다.
        items, status = collect(force_refresh=True) if result.get('refreshLatestNews') else collect()
        result['newsContext'] = select_news(items, result.get('insights', []), cutoff, style['maxTrendingTopics'])
        result['newsCollection'].update(getattr(status, 'details', {}))
        result['newsCollection']['selectedCount'] = len(result['newsContext'])
        result['newsCollection']['eligibleCount'] = sum(valid_item(i, cutoff) for i in items)
        result['newsCollection']['status'] = str(status) if result['newsContext'] else ('no_relevant_news' if status == 'ok' else status)
    except Exception:
        result['newsCollection']['status'] = 'unavailable'
    return result
