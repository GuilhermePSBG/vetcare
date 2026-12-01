"""Serviços do módulo Clínico: atendimento (REQ 10), prontuário (REQ 11),
vacinação (REQ 12) e prescrição (REQ 13)."""
from __future__ import annotations

from contextlib import nullcontext
from datetime import date, datetime
from typing import Callable

from vetcare.compartilhado.eventos import EventoDeDominio, PublicadorDeEventos
from vetcare.compartilhado.excecoes import AcessoNegado, DadosInvalidos, NaoEncontrado
from vetcare.compartilhado.tipos import Perfil, UsuarioAutenticado

from ..dominio.atendimento import Atendimento, ConteudoClinico, VersaoAtendimento
from ..dominio.portas import (
    AgendaLeitura,
    CadastroLeitura,
    RepositorioDeAtendimentos,
    RepositorioDeVacinas,
    UnidadeDeTrabalho,
)
from ..dominio.vacina import CATALOGO, Vacina


class _BaseClinica:
    def __init__(self, cadastro: CadastroLeitura, eventos: PublicadorDeEventos,
                 relogio: Callable[[], datetime]) -> None:
        self._cadastro = cadastro
        self._eventos = eventos
        self._agora = relogio

    def _veterinario_logado(self, autor: UsuarioAutenticado | None):
        """O registro clínico é feito pelo veterinário vinculado à conta logada (ADR-019)."""
        if autor is None or autor.perfil != Perfil.VETERINARIO:
            raise AcessoNegado("Somente veterinários registram informações clínicas.")
        vet = self._cadastro.veterinario_do_usuario(autor.id)
        if vet is None:
            raise AcessoNegado(
                "Sua conta não está vinculada a um veterinário. Peça ao administrador para fazer o vínculo."
            )
        return vet

    def _publicar(self, nome: str, dados: dict, autor: UsuarioAutenticado | None) -> None:
        self._eventos.publicar(EventoDeDominio(nome, dados, autor.id if autor else None))


class AtendimentoService(_BaseClinica):
    def __init__(self, atendimentos: RepositorioDeAtendimentos, agenda: AgendaLeitura,
                 cadastro: CadastroLeitura, eventos: PublicadorDeEventos,
                 unidade_de_trabalho: UnidadeDeTrabalho = nullcontext,
                 relogio: Callable[[], datetime] = datetime.now) -> None:
        super().__init__(cadastro, eventos, relogio)
        self._repo = atendimentos
        self._agenda = agenda
        self._uow = unidade_de_trabalho

    def registrar(self, consulta_id: int, dados: dict, autor: UsuarioAutenticado | None) -> Atendimento:
        """REQ 10. Registra o atendimento de uma consulta agendada, na mesma transação em que a
        Agenda marca a consulta como REALIZADA (operação composta, ADR-004)."""
        vet = self._veterinario_logado(autor)
        conteudo = ConteudoClinico.de_dados(dados)
        consulta = self._agenda.consulta(consulta_id)
        if consulta is None:
            raise NaoEncontrado("Consulta não encontrada.")
        if consulta.veterinario_id != vet.id:
            raise AcessoNegado("Esta consulta está agendada para outro veterinário.")
        agora = self._agora().replace(microsecond=0)
        with self._uow():
            self._agenda.marcar_realizada(consulta_id)
            atendimento = self._repo.criar(Atendimento(
                consulta_id=consulta.id, animal_id=consulta.animal_id, tutor_id=consulta.tutor_id,
                veterinario_id=vet.id, realizado_em=agora, registrado_por=autor.id,
                versoes=[VersaoAtendimento(1, conteudo, autor.id, agora)],
            ))
            self._publicar("AtendimentoRegistrado", {
                "atendimento_id": atendimento.id, "consulta_id": consulta.id,
                "animal_id": consulta.animal_id, "veterinario_id": vet.id,
                "procedimentos": len(conteudo.procedimentos), "itens_prescricao": len(conteudo.prescricao),
            }, autor)
        return atendimento

    def corrigir(self, atendimento_id: int, dados: dict, autor: UsuarioAutenticado | None) -> Atendimento:
        """REQ 11. Correção = nova versão; a anterior é preservada."""
        vet = self._veterinario_logado(autor)
        atendimento = self.obter(atendimento_id)
        conteudo = ConteudoClinico.de_dados(dados)
        versao = atendimento.nova_versao(conteudo, vet.id, autor.id, dados.get("motivo_correcao"), self._agora())
        self._repo.acrescentar_versao(atendimento.id, versao)
        self._publicar("AtendimentoCorrigido", {
            "atendimento_id": atendimento.id, "animal_id": atendimento.animal_id, "versao": versao.versao,
        }, autor)
        return atendimento

    def obter(self, id: int) -> Atendimento:
        atendimento = self._repo.obter(id)
        if atendimento is None:
            raise NaoEncontrado("Atendimento não encontrado.")
        return atendimento


class ProntuarioService(_BaseClinica):
    """REQ 11 - Manter Prontuário: histórico clínico do animal. Toda leitura é auditada."""

    def __init__(self, atendimentos: RepositorioDeAtendimentos, vacinas: RepositorioDeVacinas,
                 cadastro: CadastroLeitura, eventos: PublicadorDeEventos,
                 relogio: Callable[[], datetime] = datetime.now) -> None:
        super().__init__(cadastro, eventos, relogio)
        self._atendimentos = atendimentos
        self._vacinas = vacinas

    def do_animal(self, animal_id: int, autor: UsuarioAutenticado | None) -> dict:
        self._veterinario_logado(autor)
        animal = self._cadastro.animal(animal_id)
        if animal is None:
            raise NaoEncontrado("Animal não encontrado.")
        atendimentos = self._atendimentos.do_animal(animal_id)
        vacinas = self._vacinas.do_animal(animal_id)
        self._publicar("ProntuarioAcessado", {"animal_id": animal_id}, autor)
        return {"animal": animal, "atendimentos": atendimentos, "vacinas": vacinas}

    def atendimento(self, atendimento_id: int, autor: UsuarioAutenticado | None) -> Atendimento:
        self._veterinario_logado(autor)
        atendimento = self._atendimentos.obter(atendimento_id)
        if atendimento is None:
            raise NaoEncontrado("Atendimento não encontrado.")
        self._publicar("ProntuarioAcessado", {
            "animal_id": atendimento.animal_id, "atendimento_id": atendimento_id,
        }, autor)
        return atendimento


class VacinaService(_BaseClinica):
    """REQ 12 - Registrar Vacinação. Publica VacinaRegistrada com a próxima dose,
    que o módulo Comunicação usa para lembrar o tutor (REQ 16)."""

    def __init__(self, vacinas: RepositorioDeVacinas, cadastro: CadastroLeitura,
                 eventos: PublicadorDeEventos, unidade_de_trabalho: UnidadeDeTrabalho = nullcontext,
                 relogio: Callable[[], datetime] = datetime.now) -> None:
        super().__init__(cadastro, eventos, relogio)
        self._repo = vacinas
        self._uow = unidade_de_trabalho

    @staticmethod
    def catalogo(especie: str | None = None) -> list[dict]:
        return [
            {"nome": t.nome, "intervalo_dias": t.intervalo_dias, "especies": sorted(t.especies)}
            for t in CATALOGO if not especie or not t.especies or especie in t.especies
        ]

    def registrar(self, animal_id: int, dados: dict, autor: UsuarioAutenticado | None) -> Vacina:
        vet = self._veterinario_logado(autor)
        animal = self._cadastro.animal(animal_id)
        if animal is None:
            raise NaoEncontrado("Animal não encontrado.")
        vacina = Vacina.nova(dados, animal_id, animal.especie, vet.id, autor.id, self._agora().date())
        with self._uow():
            vacina = self._repo.criar(vacina)
            self._publicar("VacinaRegistrada", {
                "vacina_id": vacina.id, "animal_id": animal_id, "animal_nome": animal.nome,
                "tutor_id": animal.tutor_id, "tutor_nome": animal.tutor_nome,
                "tutor_email": animal.tutor_email, "tutor_telefone": animal.tutor_telefone,
                "tipo": vacina.tipo, "data_aplicacao": vacina.data_aplicacao.isoformat(),
                "proxima_dose": vacina.proxima_dose.isoformat() if vacina.proxima_dose else None,
            }, autor)
        return vacina

    def do_animal(self, animal_id: int) -> list[Vacina]:
        if self._cadastro.animal(animal_id) is None:
            raise NaoEncontrado("Animal não encontrado.")
        return self._repo.do_animal(animal_id)

    def previstas(self, inicio: date, fim: date) -> list[Vacina]:
        if fim < inicio or (fim - inicio).days > 366:
            raise DadosInvalidos("Período inválido (máximo de 1 ano).")
        return self._repo.previstas_entre(inicio, fim)


class PrescricaoService:
    """REQ 13 - Emitir Prescrição: disponibiliza a receita da versão atual do atendimento
    (sem diagnóstico nem anotações clínicas), para impressão e entrega ao tutor."""

    def __init__(self, atendimentos: RepositorioDeAtendimentos, cadastro: CadastroLeitura,
                 eventos: PublicadorDeEventos) -> None:
        self._repo = atendimentos
        self._cadastro = cadastro
        self._eventos = eventos

    def receita(self, atendimento_id: int, autor: UsuarioAutenticado | None) -> dict:
        atendimento = self._repo.obter(atendimento_id)
        if atendimento is None:
            raise NaoEncontrado("Atendimento não encontrado.")
        conteudo = atendimento.atual.conteudo
        if not conteudo.prescricao:
            raise NaoEncontrado("Este atendimento não tem prescrição.")
        self._eventos.publicar(EventoDeDominio(
            "PrescricaoEmitida", {"atendimento_id": atendimento_id, "versao": atendimento.atual.versao},
            autor.id if autor else None,
        ))
        return {
            "atendimento": atendimento,
            "animal": self._cadastro.animal(atendimento.animal_id),
            "veterinario": self._cadastro.veterinario(atendimento.veterinario_id),
            "itens": conteudo.prescricao,
            "orientacoes": conteudo.orientacoes,
        }
