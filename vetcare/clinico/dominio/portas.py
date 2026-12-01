"""Portas do módulo Clínico.

Consumidas: AgendaLeitura (ligada à AgendaPort) e CadastroLeitura (ligada à
CadastroPort), conforme a tabela de dependências da Etapa 1 (clínico → agenda, cadastro).
"""
from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import date, datetime
from typing import Callable, Protocol

from .atendimento import Atendimento, VersaoAtendimento
from .vacina import Vacina


class ConsultaInfo(Protocol):
    id: int
    animal_id: int
    tutor_id: int
    veterinario_id: int
    inicio: datetime
    status: str


class AgendaLeitura(Protocol):
    def consulta(self, id: int) -> ConsultaInfo | None: ...
    def marcar_realizada(self, id: int) -> ConsultaInfo: ...


class CadastroLeitura(Protocol):
    def animal(self, id: int): ...
    def veterinario(self, id: int): ...
    def veterinario_do_usuario(self, usuario_id: int): ...


class RepositorioDeAtendimentos(Protocol):
    def criar(self, atendimento: Atendimento) -> Atendimento:
        """Grava o atendimento e a versão 1. Levanta Conflito se a consulta já tiver atendimento."""
        ...

    def acrescentar_versao(self, atendimento_id: int, versao: VersaoAtendimento) -> None: ...
    def obter(self, id: int) -> Atendimento | None: ...
    def do_animal(self, animal_id: int) -> list[Atendimento]: ...
    def no_periodo(self, inicio: datetime, fim: datetime) -> list[Atendimento]: ...


class RepositorioDeVacinas(Protocol):
    def criar(self, vacina: Vacina) -> Vacina: ...
    def do_animal(self, animal_id: int) -> list[Vacina]: ...
    def previstas_entre(self, inicio: date, fim: date) -> list[Vacina]: ...
    def aplicadas_entre(self, inicio: date, fim: date) -> list[Vacina]: ...


UnidadeDeTrabalho = Callable[[], AbstractContextManager]
