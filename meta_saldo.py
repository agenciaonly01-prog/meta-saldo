#!/usr/bin/env python3
"""Lê as contas de anúncio Meta pela Graph API oficial e gera um relatório
de saldo, status e alertas (CSV + HTML).

Uso:
    python meta_saldo.py

Requer META_ACCESS_TOKEN no arquivo .env na mesma pasta deste script.
Usa somente a biblioteca padrão do Python (não precisa instalar nada).

Observações sobre os campos da Meta:
- balance, amount_spent e spend_cap vêm em centavos (dividimos por 100 para BRL).
- Em contas pré-pagas, balance é o saldo disponível.
- Em contas pós-pagas (is_prepay_account = false), balance é o valor a pagar,
  então "dias restantes" não se aplica; o relatório marca como PÓS-PAGO.
- Gasto dos últimos 7 dias vem do endpoint de insights (já em reais).
"""

import csv
import html
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

API = "https://graph.facebook.com/v21.0"
HERE = Path(__file__).resolve().parent

# Códigos de account_status da Meta
ACCOUNT_STATUS = {
    1: "ATIVA",
    2: "DESATIVADA",
    3: "NAO_PAGA",
    7: "REVISAO_DE_RISCO",
    8: "PENDENTE_ACORDO",
    9: "CARENCIA",
    100: "ENCERRAMENTO_PENDENTE",
    101: "ENCERRADA",
}
BAD_STATUS = {2, 3, 7, 8, 9, 100, 101}

# Ordem de gravidade no relatório (menor = mais urgente)
SEVERITY_ORDER = {
    "STATUS_RUIM": 0,
    "SEM_SALDO": 1,
    "CRITICO": 2,
    "SEM_PAGAMENTO": 3,
    "ATENCAO": 4,
    "SEM_GASTO_7D": 5,
    "POS_PAGO": 6,
    "OK": 7,
}

CRITICAL_DAYS = 3
WARNING_DAYS = 7

FIELDS = ",".join([
    "name",
    "account_status",
    "currency",
    "balance",
    "amount_spent",
    "spend_cap",
    "is_prepay_account",
    "funding_source_details",
    "disable_reason",
    "business_name",
])


def load_env():
    env_file = HERE / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


def get_json(url, params=None):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_all(url, params):
    """Segue a paginação da Graph API (paging.next já traz o token)."""
    data = get_json(url, params)
    rows = list(data.get("data", []))
    while "paging" in data and "next" in data["paging"]:
        data = get_json(data["paging"]["next"])
        rows.extend(data.get("data", []))
    return rows


def money(cents_value):
    """Converte centavos (string ou int) em reais. None se ausente."""
    if cents_value is None or cents_value == "":
        return None
    return int(cents_value) / 100.0


def spend_last_7_days(act_id, token):
    rows = get_json(
        f"{API}/{act_id}/insights",
        {"fields": "spend", "date_preset": "last_7d", "access_token": token},
    ).get("data", [])
    return float(rows[0]["spend"]) if rows else 0.0


def spend_by_day(act_id, token, days=90):
    """Gasto diário (em reais) dos últimos `days` dias, para o painel filtrar por período."""
    rows = fetch_all(
        f"{API}/{act_id}/insights",
        {
            "fields": "spend",
            "date_preset": "last_90d" if days == 90 else "last_30d",
            "time_increment": 1,
            "limit": 100,
            "access_token": token,
        },
    )
    return {r["date_start"]: round(float(r.get("spend", 0) or 0), 2) for r in rows}


def classify(acc, balance, avg_daily):
    """Devolve (situação, dias_restantes ou None)."""
    status_code = acc.get("account_status")
    if status_code in BAD_STATUS:
        return "STATUS_RUIM", None

    if acc.get("is_prepay_account") is False:
        return "POS_PAGO", None

    if balance is not None and balance < 1.0:
        # Menos de R$ 1 é o mesmo que sem saldo na prática.
        return "SEM_SALDO", 0.0

    if avg_daily <= 0:
        return "SEM_GASTO_7D", None

    days = balance / avg_daily if balance is not None else None
    if days is not None and days < CRITICAL_DAYS:
        return "CRITICO", days
    if days is not None and days < WARNING_DAYS:
        return "ATENCAO", days

    if not acc.get("funding_source_details"):
        # Sem dados de pagamento: pode ser permissão, então só sinaliza para conferir.
        return "SEM_PAGAMENTO", days

    return "OK", days


def build_rows(token):
    accounts = fetch_all(
        f"{API}/me/adaccounts",
        {"fields": FIELDS, "limit": 100, "access_token": token},
    )
    print(f"Contas encontradas: {len(accounts)}")

    rows = []
    for acc in accounts:
        act_id = acc["id"]
        balance = money(acc.get("balance"))
        spent_7d = spend_last_7_days(act_id, token)
        avg_daily = spent_7d / 7.0

        situation, days = classify(acc, balance, avg_daily)
        status_code = acc.get("account_status")

        rows.append({
            "situacao": situation,
            "conta": acc.get("name", ""),
            "negocio": acc.get("business_name", ""),
            "id_conta": act_id,
            "status_meta": ACCOUNT_STATUS.get(status_code, str(status_code)),
            "motivo_desativacao": acc.get("disable_reason", ""),
            "tipo": "pré-paga" if acc.get("is_prepay_account") else "pós-paga",
            "saldo_r$": "" if balance is None else f"{balance:.2f}",
            "limite_r$": "" if money(acc.get("spend_cap")) in (None, 0.0) else f"{money(acc.get('spend_cap')):.2f}",
            "gasto_total_r$": "" if money(acc.get("amount_spent")) is None else f"{money(acc.get('amount_spent')):.2f}",
            "gasto_7d_r$": f"{spent_7d:.2f}",
            "media_diaria_r$": f"{avg_daily:.2f}",
            "dias_restantes": "" if days is None else f"{days:.1f}",
            "_diario": spend_by_day(act_id, token),
        })

    rows.sort(key=lambda r: (SEVERITY_ORDER.get(r["situacao"], 99), r["conta"].lower()))
    return rows


def write_csv(rows, path):
    if not rows:
        return
    campos = [k for k in rows[0].keys() if not k.startswith("_")]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=campos, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_html(rows, path):
    colors = {
        "STATUS_RUIM": "#f8d7da",
        "SEM_SALDO": "#f8d7da",
        "CRITICO": "#f8d7da",
        "SEM_PAGAMENTO": "#fff3cd",
        "ATENCAO": "#fff3cd",
        "SEM_GASTO_7D": "#e2e3e5",
        "POS_PAGO": "#e2e3e5",
        "OK": "#d1e7dd",
    }
    head = [
        "Situação", "Conta", "Negócio", "ID", "Status Meta", "Tipo",
        "Saldo R$", "Limite R$", "Gasto 7d R$", "Média/dia R$", "Dias restantes",
    ]
    keys = [
        "situacao", "conta", "negocio", "id_conta", "status_meta", "tipo",
        "saldo_r$", "limite_r$", "gasto_7d_r$", "media_diaria_r$", "dias_restantes",
    ]
    body = []
    for r in rows:
        color = colors.get(r["situacao"], "#ffffff")
        cells = "".join(f"<td>{html.escape(str(r[k]))}</td>" for k in keys)
        body.append(f'<tr style="background:{color}">{cells}</tr>')
    head_html = "".join(f"<th>{html.escape(h)}</th>" for h in head)
    page = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Contas Meta - saldo e status</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 24px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
th, td {{ border: 1px solid #ccc; padding: 6px 8px; text-align: left; }}
th {{ background: #343a40; color: #fff; position: sticky; top: 0; }}
</style></head><body>
<h2>Contas Meta: saldo e status</h2>
<p>Gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')} · {len(rows)} contas</p>
<table><thead><tr>{head_html}</tr></thead><tbody>
{''.join(body)}
</tbody></table></body></html>"""
    Path(path).write_text(page, encoding="utf-8")


def save_to_firestore(rows):
    """Grava o estado atual e um registro no histórico do Firestore.

    Só roda se FIREBASE_SERVICE_ACCOUNT_JSON estiver definido (no GitHub Actions,
    ou em um .env local). Precisa do pacote google-cloud-firestore.
    """
    sa_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    if not sa_json:
        return False

    from google.cloud import firestore
    from google.oauth2 import service_account

    info = json.loads(sa_json)
    creds = service_account.Credentials.from_service_account_info(info)
    db = firestore.Client(credentials=creds, project=info["project_id"])

    # Firestore não aceita "$" em nomes de campo; trocamos por "rs".
    contas = [{k.replace("$", "rs"): v for k, v in r.items()} for r in rows]
    for c in contas:
        c["gastos_diarios"] = c.pop("_diario", {})
    agora = datetime.now().isoformat(timespec="seconds")
    resumo = {}
    for c in contas:
        resumo[c["situacao"]] = resumo.get(c["situacao"], 0) + 1

    payload = {"atualizado_em": agora, "resumo": resumo, "contas": contas}
    db.collection("contas_meta").document("atual").set(payload)
    db.collection("historico_meta").add(payload)
    return True


def main():
    load_env()
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    if not token:
        print("Falta META_ACCESS_TOKEN. Crie o arquivo .env ao lado deste script.")
        sys.exit(1)

    rows = build_rows(token)
    csv_path = HERE / "relatorio_meta.csv"
    html_path = HERE / "relatorio_meta.html"
    write_csv(rows, csv_path)
    write_html(rows, html_path)

    if save_to_firestore(rows):
        print("Dados gravados no Firestore.")

    counts = {}
    for r in rows:
        counts[r["situacao"]] = counts.get(r["situacao"], 0) + 1
    print("Resumo:", counts)
    print(f"CSV:  {csv_path}")
    print(f"HTML: {html_path}")


if __name__ == "__main__":
    main()
