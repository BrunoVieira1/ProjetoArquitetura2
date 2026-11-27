Grupo: bruno vieira, ruan fiori, matheus ramos
https://github.com/BrunoVieira1/ProjetoArquitetura2
# EventFlow — Plataforma de Gestão de Eventos e Bilheteria em Microsserviços

Projeto desenvolvido para a disciplina **Arquitetura de Software** (Centro Universitário SATC) utilizando **Python**, **Flask**, **Flask-SQLAlchemy**, **SQLite** e **Requests**, seguindo a arquitetura de microsserviços independentes com comunicação HTTP síncrona, mensageria assíncrona (Outbox + Fila), tratamento de falhas distribuídas (Retry + Saga com Compensação), observabilidade com `X-Correlation-ID` e recomendações com Inteligência Artificial.

---

## 1. Documento de Requisitos

### 1.1 Propósito do Sistema
O **EventFlow** é um back-end distribuído para gerenciamento de espaços físicos, divulgação de eventos, cadastro de participantes com programa de fidelidade, emissão/cancelamento de ingressos e recomendação personalizada de eventos. Cada domínio possui serviço e banco SQLite próprios, comunicando-se exclusivamente via API REST com JSON.

### 1.2 Usuários do Sistema
- **Organizador de Eventos:** Cadastra e gerencia locais físicos, cria eventos respeitando a capacidade e o status do local, acompanha vagas disponíveis e cancelamentos.
- **Participante:** Mantém seu cadastro e preferências de categoria, consulta eventos ativos, adquire ou cancela ingressos, acumula pontos de fidelidade, recebe notificações assíncronas e obtém recomendações personalizadas.
- **Administrador da Plataforma:** Monitora a saúde dos microsserviços (`/health`), acompanha logs correlacionados (`X-Correlation-ID`) e inspeciona a fila de entrega de eventos assíncronos (`/eventos-fila`).

### 1.3 Requisitos Funcionais
- **RF01:** Permitir cadastrar, listar, consultar, atualizar, ativar/desativar e remover **locais** físicos com sua capacidade máxima.
- **RF02:** Permitir cadastrar, listar, consultar, atualizar, alterar status e remover **eventos**, vinculando-os ao identificador de um local (`local_id`).
- **RF03:** Ao cadastrar ou atualizar um evento, consultar remotamente o serviço de locais para validar se o local existe, está **ativo** e possui **capacidade máxima** compatível com as vagas totais do evento (**Busca 1**).
- **RF04:** Ao consultar um evento por ID, enriquecer a resposta com os dados do local via HTTP, degradando graciosamente com aviso caso o serviço de locais esteja indisponível (**Busca 1**).
- **RF05:** Permitir cadastrar, listar, consultar, atualizar, ativar/desativar e remover **participantes** (garantindo unicidade de e-mail e CPF) e gerenciar seus pontos de fidelidade.
- **RF06:** Permitir emitir **ingressos** validando remotamente se o participante está ativo e se o evento está ativo com vagas suficientes (**Busca 2**).
- **RF07:** Ao emitir um ingresso, decrementar automaticamente as vagas disponíveis no serviço de eventos e creditar pontos de fidelidade no serviço de participantes (**Alteração de dados distribuída**).
- **RF08:** Em caso de falha em qualquer etapa remota da emissão ou do cancelamento de ingressos, executar **compensação automática (Saga)** para desfazer alterações já aplicadas e retornar mensagem de erro clara.
- **RF09:** Permitir cancelar ingressos confirmados, estornando vagas no serviço de eventos e pontos no serviço de participantes.
- **RF10:** Disparar eventos assíncronos (`INGRESSO_EMITIDO` e `INGRESSO_CANCELADO`) por meio de fila em background apoiada por tabela Outbox, entregando notificações idempotentes ao serviço de participantes.
- **RF11:** Gerar recomendações personalizadas de eventos ativos para um participante com base em seu perfil, utilizando a API do Google Gemini quando configurada ou heurística local como fallback.
- **RF12:** Expor endpoints `/health` e propagar `X-Correlation-ID` em todas as chamadas HTTP e logs.

### 1.4 Requisitos Não Funcionais
- **Isolamento de dados:** Cada microsserviço possui seu próprio banco SQLite e nunca acessa o banco de outro serviço (referências externas guardam apenas o `id`, sem `ForeignKey` entre bancos).
- **Configuração por ambiente:** URLs entre serviços são configuradas via variáveis de ambiente (`LOCAIS_SERVICE_URL`, `EVENTOS_SERVICE_URL`, `PARTICIPANTES_SERVICE_URL`) com padrão `http://127.0.0.1:<porta>`.
- **Resiliência:** Requisições `requests` possuem tempo limite configurável (`REQUEST_TIMEOUT`, padrão `5.0s`), retentativa automática para falhas transitórias e tratamento explícito para indisponibilidade (HTTP `503`).
- **Dados iniciais:** Cada serviço realiza seed automático e idempotente (`SEED_DB=true`) para facilitar demonstrações locais e reinicializações no Render.

---

## 2. Descritivo Técnico

### 2.1 Visão Geral dos Microsserviços

| Microsserviço | Pasta | Porta Padrão | Banco SQLite | Função Principal |
| :--- | :--- | :---: | :--- | :--- |
| **Serviço de Locais** | `servico_locais/` | `5001` | `servico_locais/locais.db` | Cadastro de espaços físicos, capacidades e controle de disponibilidade (`ativo`). |
| **Serviço de Eventos** | `servico_eventos/` | `5002` | `servico_eventos/eventos.db` | Gestão de eventos e controle de `vagas_disponiveis`; valida locais via HTTP. |
| **Serviço de Participantes** | `servico_participantes/` | `5003` | `servico_participantes/participantes.db` | Cadastro de participantes, saldo de pontos, notificações idempotentes e recomendações IA. |
| **Serviço de Ingressos** | `servico_ingressos/` | `5004` | `servico_ingressos/ingressos.db` | Orquestração da compra e cancelamento (Saga + compensação) e fila Outbox assíncrona. |

### 2.2 Arquitetura e Fluxos de Integração

```mermaid
flowchart LR
    C[Cliente / Thunder Client] --> SL["servico_locais (:5001)<br/>locais.db"]
    C --> SE["servico_eventos (:5002)<br/>eventos.db"]
    C --> SP["servico_participantes (:5003)<br/>participantes.db"]
    C --> SI["servico_ingressos (:5004)<br/>ingressos.db"]

    SE -- "GET /locais/:id (Busca 1)" --> SL
    SP -- "GET /eventos?status=ATIVO (IA)" --> SE
    SI -- "GET /eventos/:id (Busca 2)<br/>PATCH /eventos/:id/vagas (Alteração/Estorno)" --> SE
    SI -- "GET /participantes/:id (Busca 2)<br/>PATCH /participantes/:id/pontos (Alteração/Estorno)" --> SP
    SI -. "Outbox + Fila Assíncrona<br/>POST /notificacoes" .-> SP
```

### 2.3 Integrações Implementadas
1. **Busca 1 — Validação e Enriquecimento de Local (`servico_eventos` → `servico_locais`):**
   - `POST /eventos` e `PUT /eventos/<id>` consultam `GET /locais/<local_id>` para confirmar se o local existe, está `ativo=true` e comporta `vagas_totais <= capacidade_maxima`.
   - `GET /eventos/<id>` enriquece o JSON com o objeto `local` (ou retorna `local: null` com `aviso_integracao` se o serviço de locais estiver fora do ar).
2. **Busca 2 — Validação de Compra (`servico_ingressos` → `servico_eventos` e `servico_participantes`):**
   - `POST /ingressos` consulta `GET /participantes/<id>` (exige `ativo=true`) e `GET /eventos/<id>` (exige `status="ATIVO"` e `vagas_disponiveis >= quantidade`).
3. **Alteração de Dados Distribuída + Compensação Saga (`servico_ingressos` → `servico_eventos` e `servico_participantes`):**
   - Ao emitir ingresso: grava `Ingresso` localmente → executa `PATCH /eventos/<id>/vagas` (`delta = -quantidade`) → executa `PATCH /participantes/<id>/pontos` (`delta = +10 * quantidade`).
   - **Tratamento de falhas:** se o `PATCH` de vagas falhar, remove o ingresso local; se o `PATCH` de pontos falhar após reservar vagas, estorna as vagas (`PATCH` com `+quantidade`) **e** remove o ingresso local, devolvendo erro HTTP claro com `"compensacao_executada": true`.
   - Ao cancelar ingresso (`PATCH /ingressos/<id>/cancelar`): marca como `CANCELADO`, estorna vagas (`+quantidade`) e estorna pontos (`-pontos_gerados`), revertendo em cadeia se alguma etapa falhar.
4. **Comunicação Assíncrona (Outbox Pattern + Worker em Thread):**
   - Após confirmar ou cancelar um ingresso, o `servico_ingressos` grava o evento na tabela `eventos_outbox` (`PENDENTE`) e dispara uma fila em memória (`fila_eventos.py`) que entrega `POST /notificacoes` ao `servico_participantes` em segundo plano com retentativas e chave `evento_externo_id` idempotente.
5. **Recomendações com IA (`servico_participantes` → `servico_eventos` + Gemini/Heurística):**
   - `GET /participantes/<id>/recomendacoes` busca os eventos ativos via HTTP e envia o perfil do participante para a API Gemini (quando `GEMINI_API_KEY` está definida) ou aplica pontuação heurística local como fallback automático.
6. **Observabilidade Padronizada:**
   - Todos os serviços propagam o cabeçalho `X-Correlation-ID` entre chamadas HTTP e gravam logs no formato `[timestamp] [LEVEL] [servico] [cid=<id>] <METHOD> <PATH> -> <STATUS> (<ms>)`.

### 2.4 Estrutura do Repositório

```text
ProjetoArquitetura2/
├── servico_locais/
│   ├── app.py
│   ├── models.py
│   ├── regras.py
│   └── rotas.py
├── servico_eventos/
│   ├── app.py
│   ├── locais_helper.py
│   ├── models.py
│   ├── regras.py
│   └── rotas.py
├── servico_participantes/
│   ├── app.py
│   ├── eventos_helper.py
│   ├── ia_helper.py
│   ├── models.py
│   ├── regras.py
│   └── rotas.py
├── servico_ingressos/
│   ├── app.py
│   ├── eventos_helper.py
│   ├── fila_eventos.py
│   ├── models.py
│   ├── participantes_helper.py
│   ├── regras.py
│   └── rotas.py
├── testes/
│   └── test_integracoes.py
├── render.yaml
├── requirements.txt
├── rodar_todos.py
├── thunder-collection_eventflow.json
└── README.md
```

### 2.5 Principais Endpoints

- **`servico_locais` (`:5001`)**: `GET /health`, `GET /locais`, `GET /locais/<id>`, `POST /locais`, `PUT /locais/<id>`, `PATCH /locais/<id>/status`, `DELETE /locais/<id>`
- **`servico_eventos` (`:5002`)**: `GET /health`, `GET /eventos`, `GET /eventos/<id>`, `POST /eventos`, `PUT /eventos/<id>`, `PATCH /eventos/<id>/vagas`, `PATCH /eventos/<id>/status`, `DELETE /eventos/<id>`
- **`servico_participantes` (`:5003`)**: `GET /health`, `GET /participantes`, `GET /participantes/<id>`, `POST /participantes`, `PUT /participantes/<id>`, `PATCH /participantes/<id>/status`, `PATCH /participantes/<id>/pontos`, `DELETE /participantes/<id>`, `POST /notificacoes`, `GET /participantes/<id>/notificacoes`, `GET /participantes/<id>/recomendacoes`
- **`servico_ingressos` (`:5004`)**: `GET /health`, `GET /ingressos`, `GET /ingressos/<id>`, `POST /ingressos`, `PATCH /ingressos/<id>/cancelar`, `GET /eventos-fila`

---

## 3. Como Executar Localmente

### Opção A — 4 terminais no VS Code (conforme roteiro)
Instale as dependências:
```bash
pip install -r requirements.txt
```
Em quatro terminais separados:
```bash
python servico_locais/app.py
python servico_eventos/app.py
python servico_participantes/app.py
python servico_ingressos/app.py
```

### Opção B — Script único para desenvolvimento local
```bash
python rodar_todos.py
```

---

## 4. Como Testar

### 4.1 Thunder Client (VS Code)
1. Abra a extensão **Thunder Client** no VS Code.
2. Em **Collections**, clique em **Import** e selecione o arquivo [`thunder-collection_eventflow.json`](thunder-collection_eventflow.json).
3. Utilize as pastas individuais para testar o CRUD de cada serviço e execute a pasta **`Integrações`** em ordem numérica (`01` a `12`) para validar todas as buscas, alterações distribuídas, fila assíncrona, recomendações IA e estorno de cancelamento.

### 4.2 Testes Automatizados Ponta a Ponta
Execute a suíte de testes de integração (sobe instâncias isoladas dos 4 microsserviços em bancos temporários e testa todas as integrações e cenários de falha/compensação):
```bash
python -m unittest discover -s testes -v
```

---

## 5. Publicação no Render

O repositório inclui o arquivo [`render.yaml`](render.yaml) configurado com os 4 Web Services Python gratuitos:
- **Build Command:** `pip install -r requirements.txt`
- **Start Commands:**
  - `gunicorn --chdir servico_locais app:app --bind 0.0.0.0:$PORT`
  - `gunicorn --chdir servico_eventos app:app --bind 0.0.0.0:$PORT`
  - `gunicorn --chdir servico_participantes app:app --bind 0.0.0.0:$PORT`
  - `gunicorn --chdir servico_ingressos app:app --bind 0.0.0.0:$PORT`
- **Variáveis de ambiente:** configure `LOCAIS_SERVICE_URL`, `EVENTOS_SERVICE_URL` e `PARTICIPANTES_SERVICE_URL` com as URLs públicas `https://...onrender.com` de cada serviço e `REQUEST_TIMEOUT=15.0` para tolerar o tempo de despertar do plano gratuito.
- Como o disco gratuito do Render é efêmero, `SEED_DB=true` recria automaticamente os dados iniciais de demonstração a cada reinício. Recomenda-se chamar `/health` nos 4 serviços antes da demonstração para acordar as instâncias.
