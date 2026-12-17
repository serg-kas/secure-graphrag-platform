# ADR-001: Выбор технологического стека

| Поле | Значение |
|---|---|
| **Статус** | Draft (будет обновлён после замеров на демо-железе) |
| **Дата** | 2026-12-18 |
| **Автор** | Platform Engineer & AI Architect |
| **Контекст** | Курсовой проект `secure-graphrag-platform` |
| **Связанные ADR** | 0002 (GraphRAG), 0003 (RBAC), 0004 (LangGraph), 0005 (модель) |

---

## 1. Контекст и ограничения

Проект — MVP корпоративной интеллектуальной платформы для анализа знаний из
неструктурированных данных (сканы, чертежи, сложные PDF). Ключевые ограничения,
которые формируют стек:

| Ограничение | Следствие для стека |
|---|---|
| **Air-gapped / on-premise**, внешние API (OpenAI, Anthropic) запрещены | Только open-weight модели и self-hosted компоненты |
| **Мультимодальность** (сканы, чертежи, таблицы) | Нужна VLM, а не только текстовая LLM + внешний OCR |
| **GraphRAG обязателен** | Нужны vector DB + graph DB + гибридный retrieval |
| **RBAC на уровне чанков/узлов** | Vector DB с payload-фильтрами + graph DB с фильтрацией по свойствам/рёбрам |
| **Stateful-агент, не линейный скрипт** | Оркестратор с состоянием, циклами, условными переходами |
| **Демо-железо: RTX 4060 Ti 16GB** | Модель и квантизация должны помещаться в 16 ГБ VRAM |
| **Актуальность: 2026, РФ** | Открытые веса, русский язык, отсутствие зависимости от зарубежных SaaS |
| **Наблюдаемость** | Трейсы запросов + метрики токенов/сек и latency |

---

## 2. Решения по слоям

### 2.1. LLM Serving Engine

| Критерий | vLLM | SGLang | TGI | Ollama |
|---|---|---|---|---|
| Throughput (continuous batching) | ✅ PagedAttention, лучший в классе | ✅ RadixAttention, сопоставим | ⚠️ Ниже | ❌ Нет batching |
| Нативная поддержка VLM (Qwen2.5-VL) | ✅ `Qwen2_5_VLForConditionalGeneration`, `SupportsMultiModal` | ✅ Есть, но менее зрелая | ⚠️ Ограниченно | ⚠️ Через llama.cpp |
| Квантизация AWQ/GPTQ/FP8 | ✅ AWQ, GPTQ, FP8, bitsandbytes | ✅ AWQ, FP8 | ⚠️ Частично | ✅ GGUF |
| Prometheus-метрики из коробки | ✅ | ✅ | ✅ | ❌ |
| Offload слоёв на CPU | ✅ `--cpu-offload-gb` | ⚠️ Ограниченно | ⚠️ | ✅ |
| Мультимодальные лимиты | ✅ `--limit-mm-per-prompt`, `--max-model-len` | ✅ | ⚠️ | ⚠️ |
| Зрелость под production | ✅ | 🟡 Растёт | 🟡 | ❌ (dev/eval) |

**Решение:** **vLLM**. Причины: нативная поддержка Qwen2.5-VL, continuous batching
(PagedAttention) для заявленного RPS, встроенные Prometheus-метрики (закрывает
Observability), `--cpu-offload-gb` как страховка при нехватке VRAM, AWQ через
Marlin-ядра.

**Отклонено:** Ollama — не даёт batching и production-метрик, не годится для
нагрузочного отчёта. SGLang — сильный конкурент, но поддержка VLM менее зрелая;
оставлен как кандидат на пересмотр (см. §5).

---

### 2.2. Модель (VLM)

| Вариант | Плюсы | Минусы | Вывод |
|---|---|---|---|
| **Qwen2.5-VL-7B-Instruct-AWQ** | Мультимодальность «в модели»; русский OCR (PM4Bench ru ≈ 56.9); влезает в 16 ГБ; нативная поддержка vLLM | 7B — ограниченная глубина рассуждений; мультимодальный KV Cache давит на VRAM | ✅ **Демо / MVP** |
| Qwen2.5-7B-Instruct (текст) + PaddleOCR | Быстрее текстовый инференс, меньше VRAM | Теряется layout/графика на этапе OCR; два стека моделей | ❌ Не закрывает «мультимодальный анализ» |
| Qwen2.5-VL-32B-Instruct-AWQ | Заметно сильнее OCR и сложная вёрстка | Нужна A100/H100 80GB | ✅ **Production-ориентир** |
| Qwen2.5-VL-72B-AWQ | Максимальное качество | 2× 80GB GPU | 🟡 Production, при наличии ресурсов |
| Llama 3.x Vision | Экосистема | Русский OCR слабее | ❌ |

**Решение:** **Qwen2.5-VL-7B-Instruct-AWQ** для демо; архитектурно заложен путь
апгрейда до **32B/72B-AWQ** в production без изменения Control Plane (меняется
только спецификация vLLM-реплики в Data Plane).

**Почему не текстовая LLM + внешний OCR:** задание требует мультимодального
анализа; VLM сохраняет вёрстку, подписи на чертежах и связи аннотаций, которые
теряются при OCR→текст. Плюс единый стек: один Serving Engine, один API.

**Риск 7B для графового извлечения:** модели <7B ненадёжны в NER/RE. Митигация —
structured output (JSON schema) + валидация + rule-based fallback для номеров,
дат, артикулов (см. §5).

---

### 2.3. Квантизация

| Формат | Плюсы | Минусы | Вывод |
|---|---|---|---|
| **AWQ 4-bit** | Activation-aware, качество близко к BF16; Marlin-ядра в vLLM; 7B ≈ 6.9 ГБ | Требует GPU | ✅ **Выбор** |
| GPTQ 4-bit | Схожее качество | Чуть капризнее в vLLM | 🟡 Альтернатива |
| GGUF (Q4_K_M) | Отлично для CPU/offload | Слабая поддержка в vLLM (не все модели) | ❌ Для vLLM на GPU |
| BF16 | Максимальное качество | 7B ≈ 15–16 ГБ — не влезает с KV Cache в 16 ГБ | ❌ Для демо |

**Решение:** **AWQ 4-bit** для демо; в production допустим BF16/FP8 на 80GB GPU.

---

### 2.4. Модель эмбеддингов

| Вариант | Плюсы | Минусы | Вывод |
|---|---|---|---|
| **bge-m3** | Мультиязычность (русский), dense+sparse+ColBERT, контекст 8K, 1024 dim | ~568M params (~1.2 ГБ GPU) | ✅ **Выбор** |
| multilingual-e5-large | Хороший русский, 1024 dim | Нет sparse/ColBERT | 🟡 Альтернатива |
| LaBSE | Русский | Слабее на длинных текстах | ❌ |

**Решение:** **bge-m3**. На демо-железе может работать на CPU или делить GPU с VLM
(см. §3).

---

### 2.5. Vector DB

| Критерий | Qdrant | Milvus | Weaviate | pgvector |
|---|---|---|---|---|
| Payload-фильтры (RBAC) | ✅ Нативно, до поиска | ✅ | ✅ | ⚠️ Через SQL |
| Гибридный поиск (dense+sparse) | ✅ | ✅ | ✅ | ❌ |
| Квантизация векторов | ✅ Scalar/Binary | ✅ | ✅ | ❌ |
| Сложность эксплуатации | 🟢 Низкая (один контейнер) | 🔴 Высокая (etcd, MinIO, Pulsar) | 🟡 Средняя | 🟢 Низкая |
| Self-hosted / on-prem | ✅ | ✅ | ✅ | ✅ |
| Зрелость для RBAC-фильтрации | ✅ Высокая | ✅ | ✅ | 🟡 |

**Решение:** **Qdrant**. Ключевой аргумент — payload-фильтры выполняются **до**
векторного поиска, что закрывает требование «RBAC до retrieval». Milvus отклонён
из-за операционной тяжести для MVP.

---

### 2.6. Graph DB

| Критерий | Neo4j Community | Kuzu | NebulaGraph | PostgreSQL + CTE |
|---|---|---|---|---|
| Язык запросов | Cypher | Cypher | nGQL | SQL recursive |
| Визуализация в браузере (демо-видео) | ✅ Neo4j Browser | ❌ | 🟡 | ❌ |
| Фильтрация по свойствам/рёбрам (RBAC) | ✅ | ✅ | ✅ | ⚠️ |
| Эксплуатация | 🟡 JVM, но один контейнер | 🟢 Embedded | 🔴 Распределённая | 🟢 |
| Зрелость экосистемы | ✅ | 🟡 Молодая | 🟡 | ✅ |

**Решение:** **Neo4j Community**. Аргумент — **визуализация графа в браузере**, что
прямо требуется для демо-видео («визуализация построенного графа в браузере
Neo4j/Falcor/Nebula»). Cypher удобен для 1–2-hop обхода при гибридном retrieval.

---

### 2.7. Оркестратор агентов

| Критерий | LangGraph | LlamaIndex Workflows | LangChain Chains |
|---|---|---|---|
| Stateful-граф, циклы, условные переходы | ✅ | ✅ | ❌ Линейно |
| Checkpointer (история сессий) | ✅ SQLite/Redis/Postgres | 🟡 | ❌ |
| Streaming | ✅ | ✅ | ✅ |
| Human-in-the-loop | ✅ | 🟡 | ❌ |
| Зрелость / примеры | ✅ | 🟡 Новее | ✅ |
| Соответствие требованию «не линейные скрипты» | ✅ | ✅ | ❌ |

**Решение:** **LangGraph**. Закрывает требование «Stateful Agents, не линейные
цепочки», даёт checkpointer для истории сессий (ER-модель) и streaming.

---

### 2.8. Reranker

**Решение:** **bge-reranker-v2-m3** (cross-encoder, мультиязычный). На демо может
работать на CPU. Причина: гибридный retrieval (Qdrant + Neo4j) даёт
разнородную выдачу, cross-encoder выравнивает релевантность перед генерацией.

---

### 2.9. Guardrails

| Задача | Инструмент | Примечание |
|---|---|---|
| PII-детекция | **Presidio** (on-prem) + кастомные распознаватели | ⚠️ Русские PII (СНИЛС, ИНН, паспорт) — нужны собственные recognizers |
| Prompt injection | Regex + классификатор (малый DeBERTa / сама LLM) | On-prem |
| Output: citation check | Проверка, что факт ссылается на chunk_id/node_id | Собственная реализация |
| Output: PII-маскирование | Presidio | — |

**Решение:** Presidio + собственные правила. Отдельно фиксируем: **русские PII
требуют кастомных recognizers** (см. §5).

---

### 2.10. Observability

**Решение:** **OpenTelemetry SDK → OTLP → Jaeger** (трейсы) + **Prometheus/Grafana**
(метрики). vLLM отдаёт метрики tokens/sec и latency нативно. Langfuse —
опционально, self-hosted, для трейсов LLM-вызовов.

---

### 2.11. Управление секретами

**Решение:** **HashiCorp Vault** (dev-режим для демо). В production — Vault с
персистентным backend. Альтернатива для MVP — Docker secrets, но Vault явно
требуется в Deployment-диаграмме задания.

---

### 2.12. Ingestion / OCR

| Задача | Инструмент |
|---|---|
| Текстовые PDF | PyMuPDF |
| Сканы / чертежи | **Qwen2.5-VL** (основной путь) + PaddleOCR как fallback для чистого текста |
| Таблицы | pdfplumber / Camelot |
| Чанкинг | 512–1024 токена, overlap 10–15%, метаданные (doc_id, page, acl_tags) |

**Решение:** VLM — основной путь для изображений; PaddleOCR — fallback и для
быстрой пакетной обработки текстовых сканов.

---

## 3. Аппаратные профили

| Параметр | Демо / MVP | Production (ориентир) |
|---|---|---|
| GPU | **RTX 4060 Ti 16GB** | 2× A100 80GB / H100 80GB |
| VLM | Qwen2.5-VL-7B-Instruct-AWQ (~6.9 ГБ) | Qwen2.5-VL-32B-AWQ (~20 ГБ/реплика) или 72B-AWQ на 2 GPU |
| Embeddings | bge-m3 на CPU или GPU (~1.2 ГБ) | bge-m3 на GPU |
| Reranker | bge-reranker-v2-m3 на CPU | на GPU |
| Свободная VRAM под KV Cache | ~7 ГБ | Десятки ГБ |
| Конкурентность | 1–2 запроса | Горизонтальное масштабирование реплик vLLM |
| Ограничения | Лимит разрешения изображения, `--limit-mm-per-prompt`, `--max-model-len` | Балансировка нагрузки (Nginx) |

**Ключевой тезис для ревьюера:** демо-профиль — это **слой проверки
функциональности**. Апгрейд до 32B/72B в production не меняет Control Plane
(LangGraph-оркестрацию) — меняется только спецификация vLLM-реплики в Data Plane.

---

## 4. Итоговая таблица решений

| Слой | Решение | Ключевой аргумент |
|---|---|---|
| LLM Serving | vLLM + AWQ | PagedAttention, нативный VLM, Prometheus |
| Модель (демо) | Qwen2.5-VL-7B-Instruct-AWQ | Мультимодальность, русский OCR, 16 ГБ |
| Модель (production) | Qwen2.5-VL-32B/72B-AWQ | Качество OCR/вёрстки |
| Embeddings | bge-m3 | Русский, dense+sparse, 8K |
| Vector DB | Qdrant | Payload-фильтры до поиска (RBAC) |
| Graph DB | Neo4j Community | Визуализация для демо, Cypher |
| Оркестратор | LangGraph | Stateful, циклы, checkpointer |
| Reranker | bge-reranker-v2-m3 | Мультиязычный cross-encoder |
| Guardrails | Presidio + custom | On-prem PII + prompt injection |
| Observability | OTel + Jaeger + Prometheus/Grafana | Трейсы + метрики токенов/сек |
| Secrets | Vault | Требование Deployment |
| Ingestion | VLM + PaddleOCR fallback | Мультимодальность |

---

## 5. Последствия и риски

| Риск | Митигация |
|---|---|
| 7B ненадёжна в NER/RE для графа | Structured output (JSON schema) + валидация + rule-based fallback (номера, даты, артикулы) |
| Мультимодальный KV Cache давит на 16 ГБ | Лимит разрешения изображения, `--limit-mm-per-prompt`, конкурентность 1–2, `--cpu-offload-gb` |
| RBAC «протекает» через 2-hop обход графа | `acl_tags` на узлах **и** рёбрах; фильтр на каждом hop; явный тест User B |
| Presidio слабо знает русские PII | Кастомные recognizers (СНИЛС, ИНН, паспорт, карты) |
| SGLang может обогнать vLLM | Пересмотр ADR после нагрузочных замеров |
| 4060 Ti — потолок по tokens/s | Честные цифры в Load Test Report; Streaming для UX |

---

## 6. Что будет дополнено после замеров

- [ ] Пик VRAM Qwen2.5-VL-7B-AWQ на 4060 Ti 16G (скаляр + изображение)
- [ ] Tokens/s и p95 TTFT на демо-железе
- [ ] Сравнение vLLM vs SGLang на нашем профиле (опционально)
- [ ] Точность русского OCR на Dataset 1/2 (визуальная оценка)
- [ ] Max RPS при конкурентности 1–2

---

## 7. Ссылки

- [ADD](../ADD.md)
- [ADR-002: GraphRAG vs vector-only](0002-graphrag.md) (planned)
- [ADR-003: RBAC](0003-rbac.md) (planned)
- [ADR-004: LangGraph](0004-langgraph.md) (planned)
- [ADR-005: Модель](0005-model.md) (planned)