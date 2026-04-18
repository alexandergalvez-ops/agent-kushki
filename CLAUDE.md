# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Workflow Rules

1. **Antes de implementar cualquier cambio**, mostrar el plan detallado y esperar confirmación explícita del usuario.
2. **Después de implementar**, ejecutar pruebas de confirmación (smoke test del agente con una épica real) y verificar que no se rompieron flujos existentes.
3. **Todo cambio se sube a la rama `dev_qa`** — nunca directo a `main`.

```bash
git checkout -b dev_qa       # si no existe
git checkout dev_qa          # si ya existe
git push origin dev_qa
```

## Entorno y dependencias

```bash
pip3 install -r requirements.txt --break-system-packages
```

Las credenciales se cargan desde `/Users/alexander.galvez/Projects/MCPS/.env`. Variables requeridas:
- `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`
- `QMETRY_BASE_URL`, `CAR_QMETRY_API_KEY`, `TECH_QMETRY_API_KEY`, `OPS_QMETRY_API_KEY`
- `CAR_PROJECT_ID`, `TECH_PROJECT_ID`, `OPS_PROJECT_ID`

## Ejecución

```bash
python3 epic_ready_agent.py <EPIC_KEY>
# Ejemplos:
python3 epic_ready_agent.py CAR-16059
python3 epic_ready_agent.py TECH-1234
```

El proyecto se infiere del prefijo de la epic key (`CAR-*` → proyecto CAR). Proyectos válidos: `CAR`, `TECH`, `OPS`.

## Arquitectura

Un único agente de Claude con loop manual de tool use sobre AWS Bedrock (`us.anthropic.claude-sonnet-4-5-20250929-v1:0` vía `AnthropicBedrock`).

```
run_agent()
  └── loop: client.messages.create(tools=TOOLS)
        ├── tool_use → execute_tool() → resultado JSON → tool_result
        └── end_turn → imprime reporte markdown
```

**Capas:**

| Capa | Qué hace |
|---|---|
| `TOOLS` + `SYSTEM_PROMPT` | Define qué puede hacer el agente y el formato del reporte |
| `execute_tool()` | Router: nombre de herramienta → función Python |
| Funciones `get_*` | Llamadas HTTP reales a Jira y QMetry |
| `jira_post()` / `qmetry_post()` | Clientes HTTP con auth |

**APIs externas:**
- Jira: `POST /rest/api/3/search/jql` (el endpoint `/rest/api/3/search` está deprecado — devuelve 410)
- QMetry: `POST /rest/api/latest/testcycles/search` y `POST /rest/api/latest/testcycles/{id}/testcases/summary` con headers `Authorization: Basic <b64>` + `apiKey: <proyecto_api_key>`

**Lógica de evaluación:**
1. Historias en Done: `statusCategory == "Listo"` o `"done"` en status
2. Ciclos asociados: el `summary` del ciclo contiene la epic key
3. Ciclos aprobados: `counts["Pass"] == total` (sin Fail/Blocked/NotExecuted)

## Pruebas de confirmación

Smoke test con épica conocida:
```bash
python3 epic_ready_agent.py CAR-16059
# Debe retornar: ❌ NO LISTA — ciclo CAR-TR-1624 en On Hold sin ejecuciones
```

Verificar que el agente:
- Llama exactamente 4 herramientas: `get_epic_info`, `get_epic_stories`, `get_epic_test_cycles`, N×`get_cycle_execution_summary`
- Imprime el reporte en formato markdown con tabla y veredicto final
