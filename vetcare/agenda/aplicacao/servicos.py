"""Agenda: agendar (REQ 07), cancelar (REQ 08) e consultar por dia, semana ou profissional (REQ 09)."""
from __future__ import annotations

from contextlib import nullcontext
from datetime import date, datetime, time, timedelta
from typing import Callable

from vetcare.compartilhado.eventos import EventoDeDominio, PublicadorDeEventos
from vetcare.compartilhado.excecoes import DadosInvalidos, NaoEncontrado
from vetcare.compartilhado.tipos import (
    UsuarioAutenticado,
    inteiro_positivo,
    texto_obrigatorio,
    texto_opcional,
    validar_data_hora,
)

from ..dominio.consulta import Consulta, DisponibilidadeService
from ..dominio.portas import CadastroLeitura, RepositorioDeConsultas, UnidadeDeTrabalho


def _dia(d: date) -> tuple[datetime, datetime]:
    inicio = datetime.combine(d, time(0))
    return inicio, inicio + timedelta(days=1)


class AgendamentoService:
    def __init__(
        self,
        consultas: RepositorioDeConsultas,
        cadastro: CadastroLeitura,
        disponibilidade: DisponibilidadeService,
        eventos: PublicadorDeEventos,
        unidade_de_trabalho: UnidadeDeTrabalho = nullcontext,
        relogio: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._repo = consultas
        self._cadastro = cadastro
        self._disp = disponibilidade
        self._eventos = eventos
        self._uow = unidade_de_trabalho
        self._agora = relogio

    def agendar(self, dados: dict, autor: UsuarioAutenticado | None) -> Consulta:
        animal_id = inteiro_positivo(dados.get("animal_id"), "animal_id")
        veterinario_id = inteiro_positivo(dados.get("veterinario_id"), "veterinario_id")
        inicio = validar_data_hora(dados.get("inicio"), "inicio")
        motivo = texto_opcional(dados.get("motivo"), "motivo", 250)

        animal = self._cadastro.animal(animal_id)
        if animal is None:
            raise DadosInvalidos("Animal não encontrado.", {"campo": "animal_id"})
        tutor_id = dados.get("tutor_id")
        if tutor_id not in (None, "") and int(tutor_id) != animal.tutor_id:
            raise DadosInvalidos("O animal não pertence ao tutor informado.", {"campo": "tutor_id"})
        vet = self._cadastro.veterinario(veterinario_id)
        if vet is None:
            raise DadosInvalidos("Veterinário não encontrado.", {"campo": "veterinario_id"})
        if not vet.ativo:
            raise DadosInvalidos("Veterinário inativo não pode receber consultas.", {"campo": "veterinario_id"})

        consulta = Consulta(
            animal_id=animal.id,
            tutor_id=animal.tutor_id,
            veterinario_id=vet.id,
            inicio=inicio,
            duracao_min=self._disp.duracao_min,
            motivo=motivo,
            criado_por=autor.id if autor else None,
        )
        # Verificação + gravação na mesma transação; a restrição única no banco
        # é a última barreira contra dupla marcação simultânea (ADR-004).
        with self._uow():
            ini_dia, fim_dia = _dia(inicio.date())
            self._disp.validar(
                inicio,
                self._agora(),
                self._repo.do_veterinario(vet.id, ini_dia, fim_dia),
                self._repo.do_animal(animal.id, ini_dia, fim_dia),
            )
            consulta = self._repo.salvar(consulta)
            self._eventos.publicar(
                EventoDeDominio("ConsultaAgendada", self._dados_evento(consulta), autor.id if autor else None)
            )
        return consulta

    def obter(self, id: int) -> Consulta:
        consulta = self._repo.obter(id)
        if consulta is None:
            raise NaoEncontrado("Consulta não encontrada.")
        return consulta

    def cancelar(self, id: int, dados: dict, autor: UsuarioAutenticado | None) -> Consulta:
        """REQ 08 - Cancelar Consulta. Libera o horário (o índice único só vale para AGENDADA)
        e publica ConsultaCancelada, que cancela os lembretes e avisa o tutor."""
        motivo = texto_obrigatorio(dados.get("motivo"), "motivo", 250)
        if len(motivo) < 3:
            raise DadosInvalidos("Descreva o motivo do cancelamento.", {"campo": "motivo"})
        with self._uow():
            consulta = self.obter(id)
            consulta.cancelar(motivo, self._agora(), autor.id if autor else None)
            self._repo.salvar(consulta)
            self._eventos.publicar(
                EventoDeDominio(
                    "ConsultaCancelada",
                    {**self._dados_evento(consulta), "motivo": motivo},
                    autor.id if autor else None,
                )
            )
        return consulta

    def marcar_realizada(self, id: int) -> Consulta:
        """Usado pelo módulo Clínico (pela interface pública) ao registrar o atendimento."""
        consulta = self.obter(id)
        consulta.marcar_realizada(self._agora())
        return self._repo.salvar(consulta)

    def do_dia(self, dia: date, veterinario_id: int | None = None) -> list[Consulta]:
        return self._repo.no_periodo(*_dia(dia), veterinario_id)

    def no_periodo(
        self, inicio: date, fim: date, veterinario_id: int | None = None, status: str | None = None
    ) -> list[Consulta]:
        """REQ 09 - consulta por dia, semana ou profissional (período de até 31 dias)."""
        if fim < inicio:
            raise DadosInvalidos("A data final deve ser igual ou posterior à inicial.", {"campo": "fim"})
        if (fim - inicio).days > 31:
            raise DadosInvalidos("Consulte no máximo 31 dias por vez.", {"campo": "fim"})
        return self._repo.no_periodo(_dia(inicio)[0], _dia(fim)[1], veterinario_id, status)

    def _dados_evento(self, c: Consulta) -> dict:
        """Dados que os consumidores precisam (Comunicação), para não consultarem a Agenda."""
        animal = self._cadastro.animal(c.animal_id)
        vet = self._cadastro.veterinario(c.veterinario_id)
        return {
            "consulta_id": c.id,
            "animal_id": c.animal_id,
            "animal_nome": animal.nome if animal else None,
            "tutor_id": c.tutor_id,
            "tutor_nome": animal.tutor_nome if animal else None,
            "tutor_email": getattr(animal, "tutor_email", None) if animal else None,
            "tutor_telefone": getattr(animal, "tutor_telefone", None) if animal else None,
            "veterinario_id": c.veterinario_id,
            "veterinario_nome": vet.nome if vet else None,
            "inicio": c.inicio.isoformat(timespec="minutes"),
        }

    def horarios_livres(self, veterinario_id: int, dia: date) -> list[datetime]:
        if self._cadastro.veterinario(veterinario_id) is None:
            raise NaoEncontrado("Veterinário não encontrado.")
        return self._disp.horarios_livres(
            dia, self._agora(), self._repo.do_veterinario(veterinario_id, *_dia(dia))
        )
