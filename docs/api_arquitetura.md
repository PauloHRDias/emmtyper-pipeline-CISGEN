# Arquitetura proposta: recebimento de dados + API de consulta

**Status: documento de decisão — nada foi implementado.** Este arquivo registra o estado atual do projeto, compara Ruby on Rails com FastAPI, descreve o modelo de dados, os endpoints e um plano de implantação em fases. Data: 02/12/2026.

---

## 1. Estado atual (verificado no servidor)

| Item | Situação real |
|---|---|
| Motor de análise | `pipeline_principal.sh` (Bash) + scripts Python no ambiente micromamba `emmtyper` |
| Saídas | TSVs em `resultados_consolidados/`, laudos via Ollama `llama3:8b` em Docker, `relatorio_lote.md` |
| Visualização | Duas páginas HTML autocontidas: `dashboard.html` (resultados + mapa 3D) e `pipeline.html` (comandos), geradas por `scripts/relatorio_html.py` |
| Dados embutidos | As páginas HTML incorporam JSON/CSs/JS/vetores — funcionam offline, sem servidor |
| Painel validado | 30 assemblies RefSeq de *S. pyogenes*, 18 tipos emm, 30 laudos, 0 falhas |
| Ruby / Rails / Bundler | **Não instalados** (`ruby`, `gem`, `rails`, `bundle` ausentes) |
| PostgreSQL | **Não instalado** (sem cliente `psql`, sem servidor local) |
| Node | v18.19.1 disponível |
| Docker | disponível (ollama, epibuilder, blast etc.) |
| Python | 3.12 no sistema e ambiente `emmtyper` via micromamba |

Consequência: adotar Rails exige instalar e manter **mais um runtime** (Ruby + gems + Postgres +, idealmente, Redis). Adotar FastAPI reaproveita o Python e os parsers já existentes.

---

## 2. Objetivo

Acrescentar ao projeto uma camada de **recebimento controlado de amostras** e uma **API de consulta** para que:

1. o LACEN/SC e a DIVE/SC possam enviar assemblies + metadados anonimizados por meio de um endpoint, sem manipular arquivos no servidor;
2. o processamento seja assíncrono, com status consultável;
3. os resultados possam ser consultados por sistemas externos (painéis, planilhas, sistemas de informação em saúde) via JSON;
4. haja autenticação, controle de acesso e trilha de auditoria sobre quem enviou e quem consultou dados.

A pipeline atual **não deve ser reescrita**: ela continua sendo o motor de análise. A API apenas a orquestra e expõe seus resultados.

---

## 3. Comparação Rails × FastAPI

| Critério | Ruby on Rails | FastAPI (Python) |
|---|---|---|
| Instalação no servidor | Requer Ruby 3.x, Bundler, gems, PostgreSQL (e Redis para filas) | Python e micromamba já presentes; `pip install fastapi uvicorn` |
| Familiaridade da equipe | Nova linguagem/framework | Mesma linguagem dos scripts atuais |
| Admin/CRUD | ActiveAdmin e scaffolding prontos | Precisa ser construído (ou usar um template) |
| Autenticação | Devise + Pundit (maduros) | `fastapi-users` / HTTPBearer + escopos |
| Auditoria | Callbacks do ActiveRecord + gem `audited` | Implementar middleware de log |
| Processamento em segundo plano | ActiveJob + Sidekiq (robusto) | BackgroundTasks (simples) ou Celery/Redis (robusto) |
| Integração com a pipeline | Via `Open3`/`system` chamando o shell | `subprocess` + import direto dos módulos Python |
| Consultas agregadas | ActiveRecord/SQL | SQL via SQLAlchemy ou pandas sobre TSV |
| Velocidade de entrega | Maior (mais infraestrutura) | Menor (MVP em poucos dias) |
| Manutenção futura | Mais dependências e outro runtime | Uma stack só |

**Recomendação:** se o prazo do TCC é curto e a equipe trabalha em Python, começar com **FastAPI**. Escolher **Rails** se houver requisito institucional de admin pronta, RBAC rigoroso e equipe disponível para manter Ruby a longo prazo.

---

## 4. Arquitetura alvo

```
   LACEN/SC · DIVE/SC · técnicos
              │  POST /api/v1/samples (FASTA + metadados anonimizados)
              ▼
     ┌─────────────────────────────┐
     │  API (Rails ou FastAPI)     │
     │  autenticação · RBAC        │
     │  validação · auditoria      │
     └──────────┬──────────────────┘
                │ grava amostra + cria job
                ▼
     ┌─────────────────────────────┐
     │ Banco (PostgreSQL)          │
     │ samples / analyses /        │
     │ virulence_hits / audit_logs │
     └──────────┬──────────────────┘
                │ worker assíncrono
                ▼
     ┌─────────────────────────────┐
     │ pipeline_principal.sh       │  ← inalterada
     │ emmtyper · blastn · Ollama  │
     └──────────┬──────────────────┘
                │ importa TSVs/laudos
                ▼
     ┌─────────────────────────────┐
     │ API read-only (~/dashboard) │
     │ JSON para dashboard/painéis │
     └─────────────────────────────┘
```

As páginas HTML atuais permanecem como **modo offline**. Em modo online, o `dashboard.html` pode passar a buscar JSON da API (com os dados embutidos como fallback).

---

## 5. Modelo de dados sugerido

| Tabela | Campos principais | Finalidade |
|---|---|---|
| `users` | `id`, `email`, `password_digest`, `role` (`tecnico`, `epidemiologista`, `admin`), `active` | autenticação e papéis |
| `samples` | `id`, `codigo_amostra`, `status`, `fasta_path`, `data_coleta`, `municipio`, `uf`, `sitio_anatomico`, `desfecho`, `idade_faixa`, `sexo`, `submitted_by`, `timestamps` | recebimento e rastreio |
| `analyses` | `id`, `sample_id`, `tipo_emm`, `subtipo`, `genes_count`, `alerta_tag`, `laudo_texto`, `pident_min`, `qcov_min`, `versao_emmtyper`, `created_at` | resultado por amostra |
| `virulence_hits` | `id`, `analysis_id`, `vfg_id`, `gene`, `pident`, `length`, `slen`, `qcov`, `e_value`, `categoria` | detalhe dos genes (equivalente ao `<ID>_vfdb.tsv`) |
| `runs` | `id`, `status`, `iniciado_em`, `finalizado_em`, `log_path`, `parametros` | execução da pipeline e auditoria técnica |
| `audit_logs` | `id`, `user_id`, `acao`, `alvo_tipo`, `alvo_id`, `ip`, `created_at` | rastreabilidade de acesso |
| `municipalities` | `id`, `nome`, `uf`, `latitude`, `longitude` | alimentar o mapa (pode vir de `brasil_geo.json`) |

Status sugeridos para `samples.status`: `recebido → na_fila → processando → concluido | falhou`.

---

## 6. Endpoints propostos

### Autenticação
- `POST /api/v1/auth/login` → token JWT com expiração curta.

### Recebimento
- `POST /api/v1/samples` — `multipart/form-data` com `fasta` (.fna/.fasta) e `metadata` (JSON ou TSV); responde `202 Accepted` com `id` e `status`.
- `GET /api/v1/samples/:id` — status, metadados e resumo do resultado.
- `GET /api/v1/samples/:id/laudo` — texto do laudo e tag de alerta.

### Consulta
- `GET /api/v1/samples` — filtros: `emm`, `uf`, `municipio`, `status`, `data_inicio`, `data_fim`, `alerta`; paginação `page`/`per_page`.
- `GET /api/v1/samples/:id/virulence` — lista de hits VFDB da amostra.

### Agregações para painéis
- `GET /api/v1/dashboard/summary` — total de amostras, tipos emm, alertas, QC aprovado.
- `GET /api/v1/dashboard/emm-distribution` — contagem por tipo emm.
- `GET /api/v1/dashboard/map` — município/UF, coordenadas, contagem e alertas (equivalente ao mapa 3D).
- `GET /api/v1/dashboard/timeline` — séries por mês de coleta.
- `GET /api/v1/reports/lote` — JSON equivalente a `relatorio_lote.md`.

### Operação
- `GET /api/v1/runs/:id` — andamento e log da execução.
- `GET /api/v1/health` — status da API, do Ollama e dos bancos.

---

## 7. Fluxo de ingestão

1. Cliente autenticado envia `POST /samples` com o FASTA e os metadados anonimizados.
2. A API valida: extensão, header FASTA, tamanho máximo, ausência de identificadores pessoais, duplicata por `codigo_amostra`.
3. Grava o arquivo em área isolada, cria o registro `sample` com status `recebido` e enfileira o job.
4. O worker executa a pipeline com `MICROMAMBA_EXE`/`CONDA_PREFIX` resolvidos (o `config.sh` já faz isso), capturando stdout/stderr para `runs.log_path`.
5. Ao terminar, um importador (Python, reaproveitando os parsers atuais) lê `epibuilder_completo.tsv`, `laudos.txt` e os TSVs VFDB e grava `analyses`/`virulence_hits`.
6. A amostra passa a `concluido`; o cliente consulta `GET /samples/:id`. Falhas são registradas com o trecho do log.

---

## 8. Segurança e privacidade

- **Rede:** a API deve escutar apenas na rede interna/UFSC (VPN), atrás de reverse proxy com TLS; nunca publicar dados clínicos reais em links públicos. Os links do Litterbox usados hoje são **apenas de demonstração** com metadados sintéticos.
- **Autenticação:** tokens JWT com expiração, renovação controlada e revogação.
- **RBAC:** técnico envia/processa; epidemiologista consulta e exporta; admin gere usuários.
- **Minimização:** o projeto é aprovado pelo CEP/UFSC (CAAE 88365125.0.0000.0121 / Parecer 8.136.905). Usar códigos anonimizados, sem nome do paciente; metadados clínicos restritos ao necessário.
- **Auditoria:** registrar toda criação, consulta e exportação em `audit_logs`.
- **Validação de entrada:** limitar tamanho do upload, rejeitar campos não autorizados, escapar saídas JSON e parametrizar consultas SQL.
- **Retenção/backup:** definir política de retenção dos FASTA e logs; backups do Postgres.

---

## 9. Plano de implantação em fases

| Fase | Entrega | Esforço estimado |
|---|---|---|
| 0 | Este documento de arquitetura (concluído) | — |
| 1 | API **somente leitura** servindo JSON dos TSVs atuais; sem escrita, sem risco à pipeline | 2–4 dias |
| 2 | Banco de dados + importador + `GET` agregados; dashboard passa a consumir API com fallback offline | 3–5 dias |
| 3 | `POST /samples` + fila + worker chamando a pipeline, com status | 4–7 dias |
| 4 | Autenticação, RBAC e auditoria | 3–5 dias |
| 5 | Painel administrativo, TLS, backup, monitoramento e testes com amostras reais | contínuo |

A escolha entre Rails e FastAPI deve ser feita **antes da Fase 1**, pois define o runtime e a estrutura de código.

---

## 10. Decisões pendentes

1. **Stack:** Rails (admin/auditoria prontos, outro runtime) ou FastAPI (mesma linguagem da pipeline, entrega mais rápida)?
2. **Banco:** PostgreSQL local no servidor ou container Docker?
3. **Fila:** Sidekiq/Redis (Rails) ou BackgroundTasks/Celery (FastAPI)?
4. **Front-end:** substituir as páginas estáticas por views Rails/React ou apenas adicionar chamadas API ao `dashboard.html` atual?
5. **Quem consome a API:** apenas sistemas internos ou também integrações externas (ex.: e-SUS Notifica)?

---

## 11. Referências internas do projeto

- `pipeline_principal.sh` — orquestrador validado (30 amostras, 0 falhas).
- `README.md` — requisitos, comandos e estrutura de saídas.
- `docs/arquitetura_vigilancia.md` — visão do fluxo de vigilância.
- `docs/painel_validacao.md` — procedência e filtros dos 30 genomas.
- `docs/epibuilder_epitopos.md` — análise complementar de epítopos.
- `banco_dados/brasil_geo.json` — vetor usado pelo mapa (útil para popular `municipalities`).
