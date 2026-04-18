"""
Agente: ¿Está la épica lista para producción?

Criterios de evaluación:
  1. Todas las historias de usuario están en estado "Done"
  2. Existen ciclos de prueba en QMetry asociados a la épica
  3. Todos los ciclos tienen 100% de ejecuciones en Pass (sin Fail/Blocked/NotExecuted)

Uso:
    python3 epic_ready_agent.py <EPIC_KEY>
    python3 epic_ready_agent.py CAR-16059
    python3 epic_ready_agent.py TECH-1234
"""

import sys
import os
import json
import requests
import anthropic
from base64 import b64encode
from dotenv import load_dotenv

load_dotenv("/Users/alexander.galvez/Projects/MCPS/.env")

JIRA_BASE_URL  = os.environ["JIRA_BASE_URL"].rstrip("/")
JIRA_EMAIL     = os.environ["JIRA_EMAIL"]
JIRA_API_TOKEN = os.environ["JIRA_API_TOKEN"]
QMETRY_BASE    = os.environ["QMETRY_BASE_URL"].rstrip("/")

PROJECTS = {
    "CAR":  {"id": os.environ.get("CAR_PROJECT_ID",  "10809"), "apiKey": os.environ["CAR_QMETRY_API_KEY"]},
    "TECH": {"id": os.environ.get("TECH_PROJECT_ID", "10890"), "apiKey": os.environ["TECH_QMETRY_API_KEY"]},
    "OPS":  {"id": os.environ.get("OPS_PROJECT_ID",  "10807"), "apiKey": os.environ["OPS_QMETRY_API_KEY"]},
}

JIRA_AUTH = b64encode(f"{JIRA_EMAIL}:{JIRA_API_TOKEN}".encode()).decode()
QMETRY_AUTH = b64encode(f"{JIRA_EMAIL}:{JIRA_API_TOKEN}".encode()).decode()

# ──────────────────────────────────────────────
# Clientes HTTP
# ──────────────────────────────────────────────

def jira_post(path: str, body: dict) -> dict:
    r = requests.post(
        f"{JIRA_BASE_URL}/{path}",
        headers={"Authorization": f"Basic {JIRA_AUTH}", "Content-Type": "application/json"},
        json=body,
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def qmetry_post(path: str, proyecto: str, body: dict, params: dict = None) -> dict:
    proj = PROJECTS[proyecto.upper()]
    r = requests.post(
        f"{QMETRY_BASE}/rest/api/latest{path}",
        headers={
            "Authorization": f"Basic {QMETRY_AUTH}",
            "apiKey": proj["apiKey"],
            "Content-Type": "application/json",
        },
        json=body,
        params=params,
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


# ──────────────────────────────────────────────
# Implementación de herramientas
# ──────────────────────────────────────────────

def get_epic_info(epic_key: str) -> dict:
    """Obtiene estado e info básica de la épica desde Jira."""
    r = requests.get(
        f"{JIRA_BASE_URL}/rest/api/3/issue/{epic_key}",
        headers={"Authorization": f"Basic {JIRA_AUTH}"},
        params={"fields": "summary,status"},
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    return {
        "key": epic_key,
        "summary": data["fields"]["summary"],
        "status": data["fields"]["status"]["name"],
    }


def get_epic_stories(epic_key: str) -> dict:
    """Obtiene historias de la épica via Jira REST v3 /search/jql (POST)."""
    proyecto = epic_key.split("-")[0]
    jql = f'project = {proyecto} AND "Epic Link" = {epic_key} ORDER BY created ASC'
    data = jira_post(
        "rest/api/3/search/jql",
        {"jql": jql, "fields": ["summary", "status", "issuetype"], "maxResults": 100},
    )
    stories = []
    for issue in data.get("issues", []):
        stories.append({
            "key": issue["key"],
            "summary": issue["fields"]["summary"],
            "status": issue["fields"]["status"]["name"],
            "statusCategory": issue["fields"]["status"]["statusCategory"]["name"],
        })

    not_done = [s for s in stories if s["statusCategory"].lower() != "listo" and "done" not in s["status"].lower()]
    done_count = len(stories) - len(not_done)

    return {
        "epic_key": epic_key,
        "total_stories": len(stories),
        "done_count": done_count,
        "not_done_count": len(not_done),
        "not_done": not_done,
        "all_done": len(not_done) == 0 and len(stories) > 0,
        "stories": stories,
    }


def get_epic_test_cycles(epic_key: str, proyecto: str) -> dict:
    """Busca ciclos QMetry cuyo summary contiene la epic key."""
    proj = PROJECTS[proyecto.upper()]
    data = qmetry_post(
        "/testcycles/search",
        proyecto,
        {"filter": {"projectId": int(proj["id"])}},
        params={"maxResults": 200, "fields": "id,key,summary,status"},
    )
    all_cycles = data.get("data", data.get("values", data.get("results", [])))

    matching = []
    for c in all_cycles:
        summary = c.get("summary", "") or ""
        if epic_key.upper() in summary.upper():
            status = c.get("status", {})
            status_name = status.get("name") if isinstance(status, dict) else str(status)
            matching.append({
                "id": c.get("id"),
                "key": c.get("key"),
                "summary": summary,
                "status": status_name,
            })

    return {
        "epic_key": epic_key,
        "total_found": len(matching),
        "cycles": matching,
        "has_cycles": len(matching) > 0,
    }


def get_cycle_execution_summary(cycle_id: str, cycle_key: str, proyecto: str) -> dict:
    """Resumen de ejecuciones de un ciclo: Pass/Fail/Blocked/NotExecuted."""
    data = qmetry_post(
        f"/testcycles/{cycle_id}/testcases/summary",
        proyecto,
        {"filter": {}},
    )
    summary_items = data.get("data", data if isinstance(data, list) else [])

    counts = {"Pass": 0, "Fail": 0, "Blocked": 0, "NotExecuted": 0}
    for item in summary_items:
        result = item.get("executionResult", {})
        name = result.get("name", result.get("defaultName", ""))
        count = item.get("count", 0)
        if name in counts:
            counts[name] = count

    total = sum(counts.values())
    all_pass = total > 0 and counts["Pass"] == total

    return {
        "cycle_id": cycle_id,
        "cycle_key": cycle_key,
        "counts": counts,
        "total": total,
        "all_pass": all_pass,
        "pass_rate": f"{counts['Pass']}/{total}" if total > 0 else "0/0",
    }


# ──────────────────────────────────────────────
# Definición de herramientas para Claude
# ──────────────────────────────────────────────

TOOLS = [
    {
        "name": "get_epic_info",
        "description": "Obtiene nombre y estado actual de la épica en Jira.",
        "input_schema": {
            "type": "object",
            "properties": {
                "epic_key": {"type": "string", "description": "Key de la épica. Ej: CAR-16059"},
            },
            "required": ["epic_key"],
        },
    },
    {
        "name": "get_epic_stories",
        "description": (
            "Obtiene todas las historias de usuario de la épica y sus estados. "
            "Indica cuántas están en Done y cuáles no lo están."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "epic_key": {"type": "string", "description": "Key de la épica. Ej: CAR-16059"},
            },
            "required": ["epic_key"],
        },
    },
    {
        "name": "get_epic_test_cycles",
        "description": (
            "Busca en QMetry ciclos de prueba cuyo nombre contiene la epic key. "
            "Usa el proyecto extraído del prefijo de la epic key (CAR, TECH u OPS)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "epic_key": {"type": "string", "description": "Key de la épica. Ej: CAR-16059"},
                "proyecto": {"type": "string", "description": "Proyecto: CAR, TECH u OPS"},
            },
            "required": ["epic_key", "proyecto"],
        },
    },
    {
        "name": "get_cycle_execution_summary",
        "description": (
            "Obtiene conteos de Pass/Fail/Blocked/NotExecuted de un ciclo de prueba. "
            "Un ciclo está aprobado si Pass == total (sin Fail, Blocked ni NotExecuted)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "cycle_id": {"type": "string", "description": "ID del ciclo (campo id de get_epic_test_cycles)"},
                "cycle_key": {"type": "string", "description": "Key del ciclo. Ej: CAR-TR-1626"},
                "proyecto": {"type": "string", "description": "Proyecto: CAR, TECH u OPS"},
            },
            "required": ["cycle_id", "cycle_key", "proyecto"],
        },
    },
]


# ──────────────────────────────────────────────
# Router de herramientas
# ──────────────────────────────────────────────

def execute_tool(name: str, tool_input: dict) -> str:
    try:
        if name == "get_epic_info":
            result = get_epic_info(**tool_input)
        elif name == "get_epic_stories":
            result = get_epic_stories(**tool_input)
        elif name == "get_epic_test_cycles":
            result = get_epic_test_cycles(**tool_input)
        elif name == "get_cycle_execution_summary":
            result = get_cycle_execution_summary(**tool_input)
        else:
            result = {"error": f"Herramienta desconocida: {name}"}
    except Exception as e:
        result = {"error": str(e), "tool": name}

    return json.dumps(result, ensure_ascii=False, indent=2)


# ──────────────────────────────────────────────
# System prompt
# ──────────────────────────────────────────────

SYSTEM_PROMPT = """Eres un agente de calidad que evalúa si una épica está lista para pasar a producción.

Para estar LISTA debe cumplir los 3 criterios:

**Criterio 1 — Historias en Done**
Usa get_epic_stories. Todas las historias deben estar en Done (statusCategory = "Listo" o status contiene "done"/"finaliz").

**Criterio 2 — Ciclos de prueba existentes**
Usa get_epic_test_cycles con el proyecto correcto (prefijo de la epic key).
Debe existir al menos un ciclo asociado.

**Criterio 3 — Ciclos 100% en Pass**
Para CADA ciclo encontrado usa get_cycle_execution_summary.
Un ciclo está aprobado si all_pass = true (Pass == total, sin Fail/Blocked/NotExecuted).

Al finalizar presenta exactamente este reporte:

---
## 📋 Reporte de Producción: <EPIC_KEY>
**<nombre de la épica>** | Estado: <estado>

### Criterios

| # | Criterio | Estado | Detalle |
|---|---|---|---|
| 1 | Historias en Done | ✅/❌ | X de Y historias completadas |
| 2 | Ciclos de prueba | ✅/❌ | X ciclos encontrados |
| 3 | Ejecuciones en Pass | ✅/❌ | X de Y ciclos 100% Pass |

### Bloqueos
<Si todos los criterios pasan: "Ninguno ✅">
<Si hay bloqueos: lista con key, nombre y estado de cada elemento que falla>

### 🎯 Veredicto
**✅ LISTA PARA PRODUCCIÓN** o **❌ NO LISTA PARA PRODUCCIÓN**
*<motivo principal si no está lista>*
---"""


# ──────────────────────────────────────────────
# Agente
# ──────────────────────────────────────────────

def run_agent(epic_key: str) -> str:
    proyecto = epic_key.split("-")[0].upper()

    client = anthropic.AnthropicBedrock(aws_region="us-east-1")

    messages = [
        {
            "role": "user",
            "content": f"Evalúa si la épica {epic_key} del proyecto {proyecto} está lista para producción.",
        }
    ]

    print(f"\n🔍 Evaluando épica {epic_key}...\n")
    print("=" * 60)

    while True:
        response = client.messages.create(
            model="us.anthropic.claude-sonnet-4-5-20250929-v1:0",
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        tool_results = []

        for block in response.content:
            if block.type == "text" and block.text and response.stop_reason == "end_turn":
                print("\n" + "=" * 60)
                print(block.text)
                return block.text
            elif block.type == "tool_use":
                print(f"🔧 {block.name}({json.dumps(block.input, ensure_ascii=False)})")
                result = execute_tool(block.name, block.input)
                preview = result[:200].replace("\n", " ")
                print(f"   ↳ {preview}{'...' if len(result) > 200 else ''}\n")
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

        if tool_results:
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": tool_results})
        elif response.stop_reason == "end_turn":
            break

    return "El agente finalizó sin producir un reporte."


# ──────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    run_agent(sys.argv[1].upper())
