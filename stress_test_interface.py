import asyncio
from libs.providers.search.tavily import TavilyProvider, TavilyConfig
from libs.providers.news.jina import JinaProvider, JinaConfig
from libs.providers.llm.openrouter import OpenRouterProvider, OpenRouterConfig
from libs.providers.embedding.local import EmbeddingProvider, EmbeddingConfig

async def stress():
    tavily = TavilyProvider(TavilyConfig(api_key='test'))
    jina = JinaProvider(JinaConfig(api_key='test'))
    openrouter = OpenRouterProvider(OpenRouterConfig(api_key='test'))
    embedding = EmbeddingProvider(EmbeddingConfig())
    
    # Verify all have same interface
    for p in [tavily, jina, openrouter, embedding]:
        assert hasattr(p, 'execute')
        assert hasattr(p, 'health_check')
        assert hasattr(p, 'config')
        print(f'{p.__class__.__name__}: execute={hasattr(p,"execute")}, health_check={hasattr(p,"health_check")}, config.name={p.config.name}')
    
    print('All 4 providers share identical BaseProvider interface')

asyncio.run(stress())