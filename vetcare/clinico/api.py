"""Interface pública do módulo Clínico (ClinicoPort).

Consumida pelo Financeiro (localizar o atendimento a cobrar) e, somente para
leitura, pelo Gerencial (ADR-017). Expõe apenas dados de faturamento e contagem:
diagnóstico, anotações e prescrição nunca saem do módulo por aqui.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .dominio.atendimento import Atendimento
from .dominio.portas import CadastroLeitura, RepositorioDeAtendimentos, RepositorioDeVacinas


@dataclass(frozen=True)
class AtendimentoResumo:
    id: int
    consulta_id: int
    animal_id: int
    animal_nome: str | None
    animal_especie: str | None
    tutor_id: int
    tutor_nome: str | None
    veterinario_id: int
    veterinario_nome: str | None
    realizado_em: datetime
    procedimentos: tuple[str, ...]
    tem_prescricao: bool


class ClinicoPort:
    def __init__(self, atendimentos: RepositorioDeAtendimentos, vacinas: RepositorioDeVacinas,
                 cadastro: CadastroLeitura) -> None:
        self._atendimentos = atendimentos
        self._vacinas = vacinas
        self._cadastro = cadastro

    def _resumo(self, a: Atendimento, cache: dict) -> AtendimentoResumo:
        if ("a", a.animal_id) not in cache:
            cache[("a", a.animal_id)] = self._cadastro.animal(a.animal_id)
        if ("v", a.veterinario_id) not in cache:
            cache[("v", a.veterinario_id)] = self._cadastro.veterinario(a.veterinario_id)
        animal, vet = cache[("a", a.animal_id)], cache[("v", a.veterinario_id)]
        conteudo = a.atual.conteudo
        return AtendimentoResumo(
            a.id, a.consulta_id, a.animal_id, animal.nome if animal else None,
            animal.especie if animal else None, a.tutor_id, animal.tutor_nome if animal else None,
            a.veterinario_id, vet.nome if vet else None, a.realizado_em, conteudo.procedimentos,
            bool(conteudo.prescricao),
        )

    def atendimento(self, id: int) -> AtendimentoResumo | None:
        a = self._atendimentos.obter(id)
        return self._resumo(a, {}) if a else None

    def atendimentos_no_periodo(self, inicio: date, fim: date) -> list[AtendimentoResumo]:
        ini = datetime.combine(inicio, time(0))
        cache: dict = {}
        return [self._resumo(a, cache)
                for a in self._atendimentos.no_periodo(ini, datetime.combine(fim, time(0)) + timedelta(days=1))]

    def vacinas_aplicadas(self, inicio: date, fim: date) -> list[dict]:
        return [{"tipo": v.tipo, "data_aplicacao": v.data_aplicacao, "animal_id": v.animal_id}
                for v in self._vacinas.aplicadas_entre(inicio, fim)]
