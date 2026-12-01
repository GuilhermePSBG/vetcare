"""Controlador do Gerencial: dashboard financeiro (REQ 15)."""
from __future__ import annotations

from datetime import date, timedelta

from vetcare.compartilhado.tipos import validar_data
from vetcare.infraestrutura.http import Requisicao, Resposta, Rota

from ..aplicacao.servicos import DashboardService


def _periodo(req: Requisicao, dias_padrao: int = 30) -> tuple[date, date]:
    fim = validar_data(req.consulta["fim"], "fim") if req.consulta.get("fim") else date.today()
    inicio = validar_data(req.consulta["inicio"], "inicio") if req.consulta.get("inicio") \
        else fim - timedelta(days=dias_padrao - 1)
    return inicio, fim


def criar_rotas(dashboard: DashboardService) -> list[Rota]:
    def obter_dashboard(req: Requisicao) -> Resposta:
        return Resposta(200, dashboard.calcular(*_periodo(req)))

    return [Rota("GET", "/api/dashboard", obter_dashboard, "financeiro:dashboard")]
