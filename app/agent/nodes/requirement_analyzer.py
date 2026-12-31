"""
RequirementAnalyzer Agent (需求分析智能体)
功能：结合 RAG 向量知识库（品牌调性、合规词库），分析目标客群、提炼核心差异化卖点与 SEO 关键词
"""

import json
import time
import logging
from app.agent.state import AgentState
from app.agent.recorder import record_node_execution
from app.clients.postgres import AsyncSessionLocal
from app.clients.provider_factory import ProviderFactory
from app.core.generation import product_context
from app.core.channels import CHANNELS, channel
from app.prompt.templates import load_prompt_template
from app.repositories.knowledge_repo import KnowledgeRepository

logger = logging.getLogger("requirement_analyzer_node")

async def requirement_analyzer_node(state: AgentState) -> dict:
    start_time = time.time()
    task_id = state.get("task_id")
    tenant_id = state.get("tenant_id") or "tenant_default"
    sku_data = product_context(state.get("sku_data") or {})

    logger.info(f"需求分析智能体启动: sku={sku_data.get('name')}")

    llm_client = ProviderFactory.get_llm_client("qwen")
    embedding_model = llm_client.embedding_model or "text-embedding-v4"
    async with AsyncSessionLocal() as session:
        has_knowledge = await KnowledgeRepository(session).has_searchable_chunks(tenant_id, embedding_model)
    chunks = []
    if has_knowledge:
        search_query = f"{sku_data.get('category') or ''} {sku_data['name']}".strip()
        query_vector = await llm_client.get_embedding(search_query)
        async with AsyncSessionLocal() as session:
            repo = KnowledgeRepository(session)
            chunks = await repo.search_vectors(
                tenant_id=tenant_id,
                query_vector=query_vector,
                limit=3,
                threshold=0.6,
                embedding_model=embedding_model,
            )
    # Track what the model actually received, not just the number of vector hits.
    references = []
    for chunk in chunks:
        if not chunk.content or not chunk.content.strip():
            continue
        metadata = chunk.metadata_json if isinstance(chunk.metadata_json, dict) else {}
        references.append({
            "name": metadata.get("name") or "未命名文档",
            "chunk_index": chunk.chunk_index,
            "content": chunk.content,
        })
    platform = channel(state.get("config"))
    prompt_human = json.dumps({
        "target_platform": platform,
        "product_facts": {key: sku_data[key] for key in ("name", "category", "specs", "description")},
        "knowledge": references,
    }, ensure_ascii=False)
    system_prompt = load_prompt_template("requirement_analyzer") or (
        "根据 product_facts 输出中文需求分析，包含受众、卖点、英文关键词和目标平台刊登建议。"
    )
    system_prompt += CHANNELS[platform].instructions()
    if not references:
        system_prompt += "\n本次没有提供企业知识片段。禁止声称检索到或引用了品牌资料、平台规则或企业规范。"
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt_human}
    ]

    llm_res = await llm_client.chat_completion(messages, model="qwen-plus")

    elapsed_ms = int((time.time() - start_time) * 1000)
    requirement_report = {
        "analysis_text": llm_res.get("content", ""),
        "rag_source_count": len(references),
        "rag_sources": [{"name": ref["name"], "chunk_index": ref["chunk_index"]} for ref in references],
        "rag_status": "searched" if has_knowledge else "no_searchable_chunks",
        "model_used": llm_res.get("model", "qwen-plus"),
        "cost": llm_res.get("cost", 0.0),
    }

    await record_node_execution(
        task_id=task_id,
        tenant_id=tenant_id,
        node_name="requirement_analyzer",
        status="success",
        elapsed_ms=elapsed_ms,
        prompt_tokens=llm_res.get("prompt_tokens", 0),
        completion_tokens=llm_res.get("completion_tokens", 0),
        cost=llm_res.get("cost", 0.0),
        progress=25,
        input_data={
            "sku_name": sku_data.get("name"), "has_rag": bool(references), "messages": messages,
            **({"embedding_model": embedding_model, "search_query": search_query} if has_knowledge else {}),
        },
        model=llm_res.get("model"),
        output_data=requirement_report,
    )

    return {
        "current_step": "requirement_analyzer",
        "completed_steps": ["requirement_analyzer"],
        "requirement_report": requirement_report,
    }
