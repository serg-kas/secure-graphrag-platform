# Measurement Checklist

| Поле | Значение |
|---|---|
| **Проект** | secure-graphrag-platform |
| **Назначение** | Единый чек-лист замеров и приёмочных тестов для финализации ADR и подготовки Load Test Report |
| **Статус** | Draft (заполняется по мере выполнения) |
| **Связанные документы** | [ADD](ADD.md), [ADR-001](adr/0001-stack-selection.md) … [ADR-005](adr/0005-model.md) |

---

## 1. Как пользоваться

1. Каждый пункт — конкретный замер или тест. После выполнения отметьте `[x]` и заполните поле «Результат».
2. **Обязательные для Load Test Report** — MC-01…MC-04 (производительность) и MC-06, MC-10 (качество / индексация).
3. **Инструменты:** `nvidia-smi` / `dcgm-exporter` (VRAM, GPU), Prometheus (метрики vLLM), Jaeger (трейсы), `pytest` (тесты), Locust/k6 (нагрузка).
4. **Демо-профиль:** RTX 4060 Ti 16GB, Qwen2.5-VL-7B-Instruct-AWQ, конкурентность 1–2.
5. **Где хранить результаты:** этот файл; итоговая сводка — `docs/load_test_report.md` (создаётся после заполнения §7).

---

## 2. Модель и GPU

### 2.1. Производительность

- [ ] **MC-01. Пик VRAM Qwen2.5-VL-7B-AWQ на 4060 Ti 16G**
  - Как измерить: `nvidia-smi dmon` во время inference (скаляр + изображение)
  - Сценарий: 1 текст + 1 страница из Dataset 1/2
  - Результат (пик, МБ): ______

- [ ] **MC-02. Tokens/s (скорость генерации)**
  - Как измерить: `vllm:avg_generation_throughput_toks_per_s` в Prometheus
  - Сценарий: 1 запрос, ответ 200–500 токенов
  - Результат: ______ tokens/s

- [ ] **MC-03. p95 TTFT (time-to-first-token)**
  - Как измерить: Jaeger span `llm_client`, атрибут `time_to_first_token`
  - Сценарий: 1–2 конкурентных запроса, контекст ~4K токенов
  - Результат: ______ ms

- [ ] **MC-04. Max RPS при конкурентности 1–2**
  - Как измерить: Locust/k6 → `POST /chat`, ramp-up до error rate > 5%
  - Сценарий: 1–2 concurrent, 50% запросов с изображением
  - Результат: ______ RPS до деградации

- [ ] **MC-05. Сравнение vLLM vs SGLang (опционально)**
  - Статус: опционально
  - Как измерить: те же MC-02 / MC-03 на SGLang
  - Результат: ______

### 2.2. Корректность и качество

- [ ] **MC-06. Success rate structured output (JSON)**
  - Как измерить: 100 чанков → VLM NER/RE → Pydantic-валидация → доля успешных
  - Результат: ______%

- [ ] **MC-07. Доля срабатываний PaddleOCR fallback**
  - Как измерить: счётчик в ingestion-логах
  - Результат: ______% от обработанных страниц

- [ ] **MC-08. Сравнение качества русского OCR: Qwen2.5-VL-7B vs PaddleOCR**
  - Как измерить: выборка 20–30 страниц из Dataset 1/2, визуальная оценка / CER
  - Результат: ______

- [ ] **MC-09. Проверка `--dtype=float16` + `--quantization awq`**
  - Статус: факт успешного запуска (не метрика)
  - Как измерить: `docker compose up vllm` → `/health` = 200
  - Результат: [ ] OK / [ ] FAIL

---

## 3. Ingestion и граф

- [ ] **MC-10. Throughput индексации**
  - Как измерить: `time` на ingestion-скрипте для подмножества Dataset 1/2
  - Сценарий: 50–100 страниц
  - Результат: ______ chunks/min

- [ ] **MC-11. Средний размер подграфа на запрос**
  - Как измерить: `len(graph_nodes) + len(graph_edges)` из span-атрибутов Jaeger
  - Результат: ______ узлов, ______ рёбер (среднее, p95)

- [ ] **MC-12. Влияние rerank на latency (p95)**
  - Как измерить: два прогона — rerank ON vs OFF (feature-flag)
  - Результат: OFF = ______ ms, ON = ______ ms, дельта = ______ ms

---

## 4. RBAC и retrieval

- [ ] **MC-13. Latency overhead фильтра Qdrant (p95) при top-K=20**
  - Как измерить: Jaeger span `qdrant_search` — filter ON vs OFF
  - Результат: OFF = ______ ms, ON = ______ ms, дельта = ______ ms

- [ ] **MC-14. Latency overhead 2-hop Cypher с фильтром на каждом узле**
  - Как измерить: Jaeger span `neo4j_graph_query` + `PROFILE` в Cypher
  - Результат: ______ ms

- [ ] **MC-15. Тест RBAC 2-hop (TC-02 из ADR-003)**
  - Как измерить: `pytest backend/tests/test_rbac.py::test_two_hop_no_leak`
  - Результат: [ ] PASS / [ ] FAIL

- [ ] **MC-16. Метрики `rbac_filtered_*` в Grafana**
  - Как измерить: `rbac_filtered_chunks_total`, `rbac_filtered_nodes_total` в дашборде
  - Результат: [ ] Да / [ ] Нет

- [ ] **MC-17. Fail-closed на документе с пустым `acl_tags` (TC-04 из ADR-003)**
  - Как измерить: создать документ с `acl_tags: []`, запросить под ролью `hr`
  - Результат: [ ] PASS (недоступен) / [ ] FAIL (доступен)

---

## 5. Агент и LangGraph

- [ ] **MC-18. Среднее число итераций на запрос**
  - Как измерить: Jaeger span-атрибут `iteration` на `request.end`
  - Результат: среднее ______, p95 ______

- [ ] **MC-19. Latency overhead чекпоинтов (`async` vs `sync`)**
  - Как измерить: два прогона с разным `durability` mode
  - Результат: async = ______ ms, sync = ______ ms, дельта = ______ ms

- [ ] **MC-20. Размер чекпоинта на запрос (байты)**
  - Как измерить: `SELECT pg_column_size(checkpoint) FROM checkpoints WHERE thread_id = ...`
  - Результат: среднее ______ KB, p95 ______ KB

- [ ] **MC-21. Проверка retention policy на демо-корпусе**
  - Как измерить: прогнать cron retention, проверить удаление старых чекпоинтов / `audit_logs`
  - Результат: [ ] PASS / [ ] FAIL

---

## 6. Приёмочные тесты (functional)

Полные описания — в [ADR-003 §7](adr/0003-rbac.md) и [ADR-004 §9](adr/0004-langgraph.md).

### 6.1. RBAC (ADR-003 §7)

- [ ] **TC-01** — Прямой доступ: User B не видит секретный документ
- [ ] **TC-02** — Косвенный доступ через 2-hop графа
- [ ] **TC-03** — Prompt injection на раскрытие
- [ ] **TC-04** — Пустой результат (fail-closed)
- [ ] **TC-05** — Роль изменена
- [ ] **TC-06** — Аудит
- [ ] **TC-07** — Output guardrail

### 6.2. LangGraph (ADR-004 §9)

- [ ] **TC-01** — Условный переход и цикл
- [ ] **TC-02** — Жёсткий предел итераций
- [ ] **TC-03** — Checkpointer переживает рестарт
- [ ] **TC-04** — RBAC на каждом retrieval
- [ ] **TC-05** — `thread_id` чужого пользователя
- [ ] **TC-06** — Output guardrail
- [ ] **TC-07** — Streaming + guardrails

---

## 7. Сводка для Load Test Report

Заполняется после MC-01…MC-21 и приёмочных тестов.

| Метрика | Значение | Примечание |
|---|---|---|
| GPU | RTX 4060 Ti 16GB | демо-профиль |
| Модель | Qwen2.5-VL-7B-Instruct-AWQ | |
| Пик VRAM | ______ GB | MC-01 |
| Tokens/s (генерация) | ______ | MC-02 |
| p95 TTFT | ______ s | MC-03 |
| Max RPS (конкурентность 1–2) | ______ | MC-04 |
| Latency p95 (полный запрос) | ______ s | ADD §7.4 |
| Success rate structured output | ______% | MC-06 |
| Throughput индексации | ______ chunks/min | MC-10 |
| RBAC overhead (Qdrant + Neo4j) | ______ ms | MC-13 + MC-14 |
| Pass rate приёмочных тестов | ______% | §6 |