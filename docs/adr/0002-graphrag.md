# ADR-002: GraphRAG vs vector-only

| Поле | Значение |
|---|---|
| **Статус** | Accepted |
| **Дата** | 2026-12-21 |
| **Автор** | Platform Engineer & AI Architect |
| **Контекст** | Курсовой проект `secure-graphrag-platform` |
| **Связанные ADR** | 0001 (стек), 0003 (RBAC), 0004 (LangGraph) |

---

## 1. Контекст и ограничения

Задание прямо требует: **«простой векторный поиск не принимается в этом
варианте»**, реализация GraphRAG обязательна. При этом нужно ответить на
вопросы, которые vector-only RAG не решает:

| Проблема | Почему vector-only не справляется |
|---|---|
| **Многошаговые вопросы** («кто отвечает за оборудование X на участке Y?») | Векторная близость не связывает сущности через 2+ hop |
| **Агрегация по сущности** («все документы про контрагента Z») | Top-K по запросу теряет документы, где Z упомянут без совпадения формулировок |
| **Объяснимость** | Нельзя показать, какие сущности и связи использованы |
| **RBAC на уровне сущностей** | Фильтр по payload работает для чанков, но не для связей «сущность → сущность» |
| **Мультимодальность** | Чертежи и таблицы дают сущности (оборудование, узлы, артикулы), которые нужно связать с текстом |

Ограничения из ADR-001: **RTX 4060 Ti 16GB**, Qwen2.5-VL-7B-AWQ, Qdrant +
Neo4j Community, bge-m3, bge-reranker-v2-m3, air-gap.

---

## 2. Рассматриваемые варианты

### Вариант A — Vector-only RAG (Qdrant)

Классический RAG: embed → top-K → LLM.

- **Плюсы:** просто, быстро, дёшево по индексации.
- **Минусы:** не проходит критерий задания; нет multi-hop; нет объяснимости;
  RBAC только на уровне чанков.
- **Вывод:** ❌ **Отклонён** (нарушает обязательное требование).

### Вариант B — Vector + Graph как два независимых поиска

Векторный поиск и графовый поиск выполняются параллельно, результаты просто
склеиваются в контекст.

- **Плюсы:** проще, чем гибрид со связыванием.
- **Минусы:** графовый поиск не знает, от каких сущностей стартовать (нужен
  entity linking из запроса); дублирование контекста; нет единого ранжирования.
- **Вывод:** ❌ Отклонён — «два поиска рядом» не дают эффекта GraphRAG.

### Вариант C — Microsoft GraphRAG (community summaries, global/local search)

Полноценный GraphRAG с иерархической кластеризацией графа (Leiden), генерацией
summary для каждого сообщества и двумя режимами: local (по сущностям) и global
(по summary).

- **Плюсы:** сильная сторона — global-вопросы («какие основные темы в корпусе?»),
  зрелая методология.
- **Минусы:**
  - **Дорогая индексация**: LLM-вызовы на каждое сообщество + иерархия; на 7B
    и 4060 Ti это часы/дни на корпус.
  - **Global search не нужен MVP**: наши запросы — точечные, по конкретным
    сущностям/документам.
  - **7B ненадёжна для summary сообществ** — качество summary критично для
    global-режима.
  - Сложность эксплуатации: дополнительные артефакты (parquet, community
    reports), свой pipeline.
- **Вывод:** ❌ Отклонён для MVP. Зафиксирован как **кандидат на развитие**
  (см. §9), если появится задача global-аналитики.

### Вариант D — LightRAG (dual-level retrieval)

Облегчённый GraphRAG: извлечение сущностей/связей, граф, два уровня retrieval
(low-level по сущностям, high-level по темам), без дорогой иерархической
кластеризации.

- **Плюсы:** дешевле Microsoft GraphRAG по индексации; есть готовые реализации.
- **Минусы:** меньше контроля над схемой; интеграция с нашим RBAC (payload-теги
  + рёбра) не из коробки; зависимость от чужой абстракции; сложнее показать
  «свою» архитектуру на защите.
- **Вывод:** 🟡 Рассмотрен, но **не выбран** — для MVP важнее контроль над
  схемой и RBAC.

### Вариант E — Кастомный гибридный GraphRAG (выбран)

Собственный pipeline:

1. **Индексация:** чанки → Qdrant (векторы + `acl_tags`); из чанков VLM
   извлекает сущности и связи → Neo4j (узлы/рёбра + `acl_tags` + `CAN_ACCESS`).
2. **Retrieval:** embed запроса → Qdrant top-K (с фильтром RBAC) → entity linking
   (сущности из запроса + из найденных чанков) → Neo4j 1–2 hop обход (с фильтром
   RBAC на каждом узле) → объединение контекста → bge-reranker → LLM.
3. **RBAC:** двойной механизм — payload-теги в Qdrant + рёбра `CAN_ACCESS` в
   Neo4j; фильтрация **до** retrieval.

- **Плюсы:** полный контроль над схемой и RBAC; соответствует требованию
  «GraphRAG»; объяснимость (возвращаем использованные узлы/связи); посильно для
  4060 Ti; демонстрируемо в Neo4j Browser.
- **Минусы:** пишем сами; качество NER/RE зависит от 7B (митигация — §6).
- **Вывод:** ✅ **Выбран**.

---

## 3. Сравнение вариантов

| Критерий | A vector-only | B parallel | C MS GraphRAG | D LightRAG | **E custom hybrid** |
|---|---|---|---|---|---|
| Соответствие заданию (GraphRAG обязателен) | ❌ | ⚠️ | ✅ | ✅ | ✅ |
| Multi-hop (2+ hop) | ❌ | ⚠️ | ✅ | ✅ | ✅ |
| Объяснимость (использованные сущности/связи) | ❌ | ⚠️ | ✅ | 🟡 | ✅ |
| RBAC на уровне сущностей/связей | ❌ | ⚠️ | 🟡 | 🟡 | ✅ |
| Стоимость индексации на 7B / 4060 Ti | 🟢 | 🟢 | 🔴 Высокая | 🟡 | 🟡 Средняя |
| Сложность эксплуатации | 🟢 | 🟢 | 🔴 | 🟡 | 🟡 |
| Контроль над схемой | ✅ | ✅ | 🟡 | ❌ | ✅ |
| Демонстрируемость (Neo4j Browser) | ❌ | 🟡 | ✅ | 🟡 | ✅ |
| Fit для MVP | ❌ | ❌ | ❌ | 🟡 | ✅ |

**Решение:** **Вариант E — кастомный гибридный GraphRAG.**

---

## 4. Решение

Реализуем **гибридный GraphRAG** с двумя хранилищами и единым retrieval-флоу:

- **Qdrant** — векторный индекс чанков, payload `acl_tags`, `doc_id`, `page`.
- **Neo4j** — граф сущностей и связей, свойства `acl_tags`, рёбра `CAN_ACCESS`
  для RBAC.
- **Извлечение знаний** — Qwen2.5-VL-7B-AWQ через structured output (JSON
  schema), с валидацией и rule-based fallback.
- **Retrieval** — vector top-K → entity linking → 1–2 hop graph expansion →
  merge → rerank → LLM.

---

## 5. Схема графа (онтология)

Стартуем с простой онтологии — **4 типа узлов**, как рекомендует задание.

### Узлы

| Тип | Свойства | Назначение |
|---|---|---|
| `Document` | `doc_id`, `title`, `path`, `classification`, `owner_dept`, `acl_tags[]`, `created_at` | Документ целиком |
| `Chunk` | `chunk_id`, `doc_id`, `text`, `page`, `embedding_id`, `acl_tags[]` | Фрагмент (связь с Qdrant по `embedding_id`) |
| `Entity` | `entity_id`, `name`, `type` (`PERSON`/`ORG`/`EQUIPMENT`/`LOCATION`), `aliases[]`, `acl_tags[]` | Сущность |
| `Concept` | `concept_id`, `name`, `acl_tags[]` | Тема/понятие (для агрегации) |

> RBAC-узлы (`Role`, `User`) — отдельно, см. §8. Они не входят в «4 типа
> контентных узлов», это служебный слой.

### Связи

| Связь | От → К | Свойства |
|---|---|---|
| `PART_OF` | `Chunk → Document` | — |
| `MENTIONS` | `Chunk → Entity` | `confidence` |
| `RELATED_TO` | `Entity → Entity` | `type` (`WORKS_AT`, `LOCATED_IN`, `OWNS`, `PART_OF`), `confidence`, `source_chunk_id` |
| `ABOUT` | `Document → Concept` | `confidence` |
| `CAN_ACCESS` | `Role → Document/Chunk/Entity` | — (RBAC, §8) |

### Почему именно так

- `Chunk` дублирует текст из Qdrant — нужен для обхода графа без обращения к
  Qdrant (быстрее, атомарнее).
- `acl_tags` есть **на всех контентных узлах** — фильтр на каждом hop.
- `source_chunk_id` на `RELATED_TO` — прослеживаемость связи до источника
  (объяснимость + citation check).

---

## 6. Извлечение сущностей и связей

### Pipeline индексации

Document → chunks (512–1024 токена, overlap 10–15%)
→ для каждого chunk:

1. VLM (Qwen2.5-VL) → JSON: {entities[], relations[]}
2. Валидация по JSON schema (Pydantic)
3. Дедупликация сущностей (по name + type + aliases)
4. Rule-based fallback: номера, даты, артикулы, ИНН/СНИЛС — regex
5. Запись в Neo4j (MERGE) + acl_tags из документа → параллельно: bge-m3 → Qdrant (payload: doc_id, page, acl_tags)


### Structured output

Qwen2.5-VL вызывается с JSON schema:

```json
{
  "entities": [
    {"name": "string", "type": "PERSON|ORG|EQUIPMENT|LOCATION", "aliases": ["string"]}
  ],
  "relations": [
    {"source": "string", "target": "string", "type": "WORKS_AT|LOCATED_IN|OWNS|PART_OF", "confidence": 0.0}
  ]
}
```

Валидация: Pydantic + проверка, что source/target есть в entities;
иначе — отбрасываем связь или повторный вызов с уточнением.


### Митигация риска 7B

| Риск | Митигация |
|---|---|
| Пропуск сущностей | Rule-based fallback (regex для номеров/дат/ИНН) + повторный проход |
| Галлюцинация связей | `confidence` + порог (например, ≥0.6) + citation check по `source_chunk_id` |
| Нестабильный JSON | Structured output (guided decoding в vLLM) + retry с temperature=0 |
| Дорогая индексация | Батчинг чанков, кэш повторных сущностей, инкрементальная индексация |

**TODO (после замеров):** зафиксировать throughput индексации (chunks/min) на
4060 Ti и долю успешных JSON-ответов.

---

## 7. Гибридный retrieval (флоу)

1. q_emb = bge-m3(query)
2. vec_hits = Qdrant.search(q_emb, top_k=20, filter=acl_tags ⊆ user_roles)
3. seed_entities = NER(query) ∪ entities_from(vec_hits)
4. graph_ctx = Neo4j.query(1–2 hop from seed_entities, RBAC на каждом узле)
5. context = merge(vec_hits, graph_ctx)
6. reranked = bge-reranker-v2-m3(query, context, top_n=8)
7. answer = vLLM.generate(prompt(reranked, query))
8. return answer + used_nodes + used_edges   # объяснимость


### Cypher-запрос (2-hop с RBAC на каждом узле)

```cypher
MATCH (e:Entity)
WHERE e.name IN $seed_entities
  AND any(r IN $user_roles WHERE r IN e.acl_tags)
MATCH path = (e)-[rel:RELATED_TO*1..2]-(n)
WHERE all(x IN nodes(path)
          WHERE any(r IN $user_roles WHERE r IN x.acl_tags))
RETURN path
LIMIT 50
```

Ключевое: **`all(x IN nodes(path) ...)`** — фильтр на **каждом** узле пути, а не
только на стартовом. Это закрывает утечку через 2-hop (User B не увидит
секретный узел, даже если он связан с доступным).

### Почему 1–2 hop, а не больше

- 3+ hop на 7B даёт шумный контекст и раздувает prompt.
- На MVP-корпусе 2 hop покрывает большинство многошаговых вопросов.
- При необходимости — параметризуем `max_hops` и вынесем в конфиг.

---

## 8. RBAC в GraphRAG

Двойной механизм (согласовано с ADR-003, planned):

| Хранилище | Механизм | Когда применяется |
|---|---|---|
| Qdrant | `acl_tags` в payload, фильтр `acl_tags ⊆ user_roles` | До векторного поиска |
| Neo4j | `acl_tags` на узлах **и** рёбра `CAN_ACCESS` от `Role` | До обхода графа, на каждом hop |

### Синхронизация

При индексации `acl_tags` документа копируются на `Document`, все его `Chunk`
и все извлечённые `Entity`. Рёбра `CAN_ACCESS` создаются от `Role` к `Document`
(и, при необходимости, к `Entity` для точечного доступа).

### Обязательный тест (критерий оценки)

- **User A** (роль `finance`) и **User B** (роль `viewer`) задают один вопрос.
- Секретный документ с `acl_tags: ["secret_hr"]` доступен только `hr`.
- Ожидание: User B **не получает** ни чанк, ни сущность, ни связь из секретного
  документа — даже косвенно через 2-hop.
- Тест автоматизирован в `backend/tests/test_rbac.py`.

---

## 9. Последствия и риски

| Риск | Митигация |
|---|---|
| Качество NER/RE на 7B | Structured output + валидация + rule-based fallback + порог confidence |
| Дорогая индексация на 4060 Ti | Батчинг, кэш, инкрементальная индексация; замер throughput |
| Утечка RBAC через 2-hop | Фильтр на каждом узле пути; явный тест User B |
| Раздутый контекст после graph expansion | Rerank top_n=8; лимит hop=2; лимит узлов в prompt |
| Global-вопросы («темы корпуса») не покрыты | Зафиксировано как ограничение MVP; кандидат — Microsoft GraphRAG / community summaries в развитии |
| Дрейф схемы графа | JSON schema + миграции Cypher в `backend/ingestion/migrations/` |

---

## 10. Что будет дополнено после замеров

- [ ] Throughput индексации (chunks/min) на 4060 Ti
- [ ] Доля валидных JSON-ответов VLM (success rate structured output)
- [ ] Средний размер подграфа (узлов/рёбер) на запрос
- [ ] Влияние rerank на latency (p95)
- [ ] Тест RBAC 2-hop: подтверждение отсутствия утечки

---

## 11. Ссылки

- [ADD](../ADD.md)
- [ADR-001: Стек](0001-stack-selection.md)
- [ADR-003: RBAC](0003-rbac.md)
- [ADR-004: LangGraph](0004-langgraph.md)
- [ADR-005: Модель](0005-model.md)











