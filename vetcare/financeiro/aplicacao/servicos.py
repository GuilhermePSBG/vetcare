"""PagamentoService (REQ 14): registrar, consultar e estornar pagamentos."""
from __future__ import annotations

from contextlib import nullcontext
from datetime import date, datetime, timedelta
from typing import Callable

from vetcare.compartilhado.eventos import EventoDeDominio, PublicadorDeEventos
from vetcare.compartilhado.excecoes import Conflito, DadosInvalidos, NaoEncontrado
from vetcare.compartilhado.tipos import Pagina, Paginacao, UsuarioAutenticado, inteiro_positivo

from ..dominio.pagamento import Pagamento
from ..dominio.portas import ClinicoLeitura, RepositorioDePagamentos, UnidadeDeTrabalho


class PagamentoService:
    def __init__(self, pagamentos: RepositorioDePagamentos, clinico: ClinicoLeitura,
                 eventos: PublicadorDeEventos, valor_consulta_centavos: int,
                 unidade_de_trabalho: UnidadeDeTrabalho = nullcontext,
                 relogio: Callable[[], datetime] = datetime.now) -> None:
        self._repo = pagamentos
        self._clinico = clinico
        self._eventos = eventos
        self._valor_consulta = valor_consulta_centavos
        self._uow = unidade_de_trabalho
        self._agora = relogio

    def pendentes(self, dias: int = 60) -> list[dict]:
        """Atendimentos realizados nos últimos `dias` que ainda não foram pagos,
        com os itens sugeridos (consulta + procedimentos) para a recepção completar."""
        hoje = self._agora().date()
        atendimentos = self._clinico.atendimentos_no_periodo(hoje - timedelta(days=dias), hoje)
        pagos = self._repo.atendimentos_pagos([a.id for a in atendimentos])
        resultado = []
        for a in sorted(atendimentos, key=lambda x: x.realizado_em, reverse=True):
            if a.id in pagos:
                continue
            sugestao = [{"descricao": "Consulta veterinária", "valor_centavos": self._valor_consulta}]
            sugestao += [{"descricao": p, "valor_centavos": None} for p in a.procedimentos]
            resultado.append({"atendimento": a, "itens_sugeridos": sugestao})
        return resultado

    def registrar(self, dados: dict, autor: UsuarioAutenticado | None) -> tuple[Pagamento, bool]:
        """Devolve (pagamento, criado). Com a mesma chave de idempotência, devolve o
        pagamento já existente em vez de cobrar de novo (criado = False)."""
        atendimento_id = inteiro_positivo(dados.get("atendimento_id"), "atendimento_id")
        chave = str(dados.get("chave_idempotencia") or "").strip()
        with self._uow():
            existente = self._repo.por_chave(chave) if chave else None
            if existente:
                if existente.atendimento_id != atendimento_id:
                    raise Conflito("Esta chave de idempotência já foi usada em outro pagamento.")
                return existente, False
            atendimento = self._clinico.atendimento(atendimento_id)
            if atendimento is None:
                raise NaoEncontrado("Atendimento não encontrado.")
            if self._repo.valido_do_atendimento(atendimento_id):
                raise Conflito("Este atendimento já está pago. Para corrigir, estorne o pagamento.")
            pagamento = Pagamento.novo(dados, atendimento_id, atendimento.tutor_id,
                                       autor.id if autor else None, self._agora())
            pagamento = self._repo.criar(pagamento)
            self._eventos.publicar(EventoDeDominio("PagamentoRegistrado", {
                "pagamento_id": pagamento.id, "atendimento_id": atendimento_id,
                "valor_centavos": pagamento.total_centavos, "forma": pagamento.forma.value,
            }, autor.id if autor else None))
        return pagamento, True

    def estornar(self, id: int, dados: dict, autor: UsuarioAutenticado | None) -> Pagamento:
        with self._uow():
            pagamento = self.obter(id)
            estorno = pagamento.estornar(dados.get("motivo"), autor.id if autor else None, self._agora())
            self._repo.registrar_estorno(pagamento.id, estorno)
            self._eventos.publicar(EventoDeDominio("PagamentoEstornado", {
                "pagamento_id": pagamento.id, "valor_centavos": pagamento.total_centavos,
                "motivo": estorno.motivo,
            }, autor.id if autor else None))
        return pagamento

    def obter(self, id: int) -> Pagamento:
        pagamento = self._repo.obter(id)
        if pagamento is None:
            raise NaoEncontrado("Pagamento não encontrado.")
        return pagamento

    def listar(self, paginacao: Paginacao, inicio: date | None = None, fim: date | None = None) -> Pagina[Pagamento]:
        if inicio and fim and fim < inicio:
            raise DadosInvalidos("Período inválido.")
        ini = datetime.combine(inicio, datetime.min.time()) if inicio else None
        fi = datetime.combine(fim, datetime.min.time()) + timedelta(days=1) if fim else None
        return self._repo.listar(paginacao, ini, fi)
