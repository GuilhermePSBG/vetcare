"""Cálculo dos indicadores do dashboard (REQ 15). Funções puras: recebem os dados
já lidos pelas interfaces públicas dos outros módulos e devolvem os números."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

from vetcare.compartilhado.excecoes import DadosInvalidos

DIAS_MAXIMOS = 366


def validar_periodo(inicio: date, fim: date) -> None:
    if fim < inicio:
        raise DadosInvalidos("A data final deve ser igual ou posterior à inicial.", {"campo": "fim"})
    if (fim - inicio).days > DIAS_MAXIMOS:
        raise DadosInvalidos("O período máximo é de 1 ano.", {"campo": "fim"})


def semanas(inicio: date, fim: date) -> list[date]:
    """Segundas-feiras das semanas que cobrem o período."""
    atual = inicio - timedelta(days=inicio.weekday())
    lista = []
    while atual <= fim:
        lista.append(atual)
        atual += timedelta(days=7)
    return lista


def calcular_dashboard(inicio: date, fim: date, pagamentos: list, atendimentos: list,
                       consultas_por_status: dict[str, int]) -> dict:
    validos = [p for p in pagamentos if not p.estornado]
    estornados = [p for p in pagamentos if p.estornado]
    recebido = sum(p.total_centavos for p in validos)
    pagos = {p.atendimento_id for p in validos}

    por_semana: dict[date, dict] = {s: {"recebido_centavos": 0, "atendimentos": 0} for s in semanas(inicio, fim)}
    segunda = lambda d: d - timedelta(days=d.weekday())  # noqa: E731
    for p in validos:
        por_semana[segunda(p.registrado_em.date())]["recebido_centavos"] += p.total_centavos
    for a in atendimentos:
        por_semana[segunda(a.realizado_em.date())]["atendimentos"] += 1

    por_forma: dict[str, int] = defaultdict(int)
    for p in validos:
        por_forma[p.forma] += p.total_centavos

    por_vet = Counter(a.veterinario_nome or f"#{a.veterinario_id}" for a in atendimentos)
    total_consultas = sum(consultas_por_status.values())
    canceladas = consultas_por_status.get("CANCELADA", 0)
    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "recebido_centavos": recebido,
        "estornado_centavos": sum(p.total_centavos for p in estornados),
        "pagamentos_qtd": len(validos),
        "estornos_qtd": len(estornados),
        "ticket_medio_centavos": round(recebido / len(validos)) if validos else 0,
        "atendimentos_qtd": len(atendimentos),
        "atendimentos_sem_pagamento": sum(1 for a in atendimentos if a.id not in pagos),
        "consultas": {s: consultas_por_status.get(s, 0) for s in ("AGENDADA", "REALIZADA", "CANCELADA")},
        "taxa_cancelamento": round(canceladas / total_consultas, 4) if total_consultas else 0,
        "por_semana": [{"inicio": s.isoformat(), **v} for s, v in sorted(por_semana.items())],
        "por_forma": [{"forma": f, "centavos": c} for f, c in sorted(por_forma.items(), key=lambda x: -x[1])],
        "por_veterinario": [{"nome": n, "atendimentos": q} for n, q in por_vet.most_common()],
    }
