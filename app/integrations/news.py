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

FEEDS = tuple(f'https://www.yna.co.kr/rss/{section}.xml' for section in ('sports', 'entertainment', 'culture', 'economy'))
SOURCE_HOSTS = {'www.yna.co.kr', 'yna.co.kr'}
_CACHE = (0.0, [], 'empty')
_LOCK = threading.Lock()
# 사건 자체의 미래 발생, 미확인 소문, 피해 사건은 스포츠 농담 소재에서 제외.
EXCLUDE = ('예정', '전망', '예고', '내일', '내년', '루머', '확인되지', '의혹', '사망', '참사', '성폭', '자살', '전쟁')
ANGLES = {
    'comeback': (('역전', '설욕', '연패 탈출', '재기'), ('REVENGE', 'NEMESIS', 'WIN_STREAK', 'LOSING', 'STREAK')),
    'market': (('계약', '이적', 'FA', '연봉'), ('GOAL', 'SCORING', 'ASSIST', 'TITLE', 'DUO')),
    'record': (('신기록', '최다', '연속', '우승'), ('STREAK', 'MILESTONE', 'TITLE', 'GOAL', 'UNBEATEN')),
    'delivery': (('배달', '배송', '택배'), ('ASSIST', 'DUO')),
    'weather': (('한파', '폭염', '추위', '더위'), ('GOAL', 'WIN_STREAK', 'JINX')),
    'economy': (('금리', '적립', '흑자', '수익'), ('WIN_STREAK', 'UNBEATEN', 'TITLE')),
    'culture': (('흥행', '관객', '시청률', '드라마'), ('NEMESIS', 'REVENGE', 'DUO')),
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
        return bool(title) and item.get('source') == '연합뉴스'
    except (ValueError, TypeError, KeyError, OverflowError):
        return False


def parse_feed(content):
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
                      'source': '연합뉴스', 'publishedAt': published, 'occurredAt': None,
                      'timeBasis': 'published_report', 'facts': title})
    return items


def collect(*, force_refresh=False):
    global _CACHE
    with _LOCK:
        now = time.monotonic()
        expires, cached, status = _CACHE
        if not force_refresh and now < expires:
            return deepcopy(cached), status
        items, successes = [], 0
        with httpx.Client(timeout=settings.WIRE_NEWS_TIMEOUT_SEC, follow_redirects=False) as client:
            for url in FEEDS:
                try:
                    with client.stream('GET', url, headers={'User-Agent': 'Clubwire/1.0 RSS'}) as response:
                        response.raise_for_status()
                        content = bytearray()
                        for chunk in response.iter_bytes():
                            content.extend(chunk)
                            if len(content) > 1_000_000:
                                raise ValueError('feed too large')
                    items.extend(parse_feed(bytes(content)))
                    successes += 1
                except (httpx.HTTPError, ValueError, ElementTree.ParseError):
                    continue
        status = 'ok' if successes else 'unavailable'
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
        if matches:
            ranked.append((len(matches), item['publishedAt'], {**item, 'connection': matches[0]}))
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
        result['newsCollection']['status'] = status if result['newsContext'] else ('no_relevant_news' if status == 'ok' else status)
    except Exception:
        result['newsCollection']['status'] = 'unavailable'
    return result
