"""API 키·헤더 없이 실제 요청 메시지와 응답 본문을 관리자 전용으로 저장한다."""
from copy import deepcopy
import re
from app.core.config import settings
from app.core.database import SessionLocal
from app.models import AiGenerationLog


def safe_error(error):
    text = str(error)
    if settings.OPENAI_API_KEY:
        text = text.replace(settings.OPENAI_API_KEY, '[REDACTED]')
    return re.sub(r'sk-[A-Za-z0-9_-]+', '[REDACTED]', text)[:4000]


class GenerationAudit:
    def __init__(self, article_id):
        self.article_id = article_id

    def start(self, stage, request):
        with SessionLocal() as db:
            row = AiGenerationLog(article_id=self.article_id, stage=stage, status='REQUESTED',
                                  request_json=deepcopy(request))
            db.add(row)
            db.commit()
            return row.log_id

    def finish(self, log_id, status, response=None, error=None):
        with SessionLocal() as db:
            row = db.get(AiGenerationLog, log_id)
            row.status = status
            if response is not None:
                row.response_json = deepcopy(response)
            row.error_message = safe_error(error) if error is not None else None
            db.commit()
