"""관리자용 뉴스 수집 및 AI 요청/응답 감사 로그."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('AI_GENERATION_LOG',
        sa.Column('LOG_ID', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('ARTICLE_ID', sa.BigInteger(), sa.ForeignKey('AI_ARTICLE.ARTICLE_ID', ondelete='CASCADE'), nullable=False),
        sa.Column('STAGE', sa.String(20), nullable=False),
        sa.Column('STATUS', sa.String(20), nullable=False),
        sa.Column('REQUEST_JSON', sa.JSON()), sa.Column('RESPONSE_JSON', sa.JSON()),
        sa.Column('ERROR_MESSAGE', sa.Text()),
        sa.Column('CREATED_AT', mysql.DATETIME(fsp=3), nullable=False),
        sa.Column('UPDATED_AT', mysql.DATETIME(fsp=3), nullable=False))
    op.create_index('IX_AI_GENERATION_LOG_ARTICLE_ID', 'AI_GENERATION_LOG', ['ARTICLE_ID'])


def downgrade():
    op.drop_table('AI_GENERATION_LOG')
