import asyncio
import logging
from datetime import datetime

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')

from libs.scheduler.engine import Scheduler
from libs.workflow.daily_briefing import DailyBriefingWorkflow
from libs.services.embedding import EmbeddingService
from libs.repositories.article_repository import ArticleRepository

async def main():
    print('=== TRACE: Scheduler -> Workflow -> Embedding -> Repository ===')
    
    # Setup
    embedding_service = EmbeddingService(
        openai_api_key=None,
        jina_api_key=None,
        local_model='sentence-transformers/all-MiniLM-L6-v2',
    )
    article_repository = ArticleRepository()
    workflow = DailyBriefingWorkflow(
        embedding_service=embedding_service,
        article_repository=article_repository,
    )
    scheduler = Scheduler()
    scheduler.register('daily_briefing', workflow)
    
    raw_articles = [{
        'title': 'Test Article for Trace',
        'url': 'https://example.com/trace-test',
        'source': 'test',
        'published_at': datetime.utcnow(),
        'content': 'This is a trace test article for verifying the full pipeline.',
    }]
    
    context = {'articles': raw_articles, 'query_text': 'test trace', 'top_k': 1}
    
    print('[TRACE] Calling scheduler.run()')
    result = await scheduler.run('daily_briefing', context)
    print(f'[TRACE] Scheduler result: success={result.success}')
    print(f'[TRACE] Workflow result keys: {list(result.result.keys()) if result.result else None}')
    print(f'[TRACE] Saved IDs: {result.result.get("saved_ids") if result.result else None}')
    
    # Verify in DB
    async with article_repository as repo:
        for aid in result.result.get('saved_ids', []):
            article = await repo.get_by_id(aid)
            print(f'[TRACE] DB Verify: id={article.id}, title={article.title[:30]}, embedding_dim={len(article.embedding) if article.embedding else 0}')

asyncio.run(main())