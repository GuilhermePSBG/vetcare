"""Módulo Comunicação (REQ 16).

`AssinanteDeEventos` transforma eventos em notificações na Outbox (mesma transação).
`DespachanteDeNotificacoes` envia o que está pronto, com retentativa.
A Comunicação só conhece eventos (tabela da Etapa 1: comunicação → compartilhado).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Callable, Protocol

from vetcare.compartilhado.eventos import EventoDeDominio
from vetcare.compartilhado.excecoes import Conflito, NaoEncontrado
from vetcare.compartilhado.tipos import Pagina, Paginacao

from ..dominio.notificacao import Notificacao, StatusNotificacao, escolher_canal

log = logging.getLogger("vetcare.comunicacao")


class RepositorioDeNotificacoes(Protocol):
    def criar(self, n: Notificacao) -> Notificacao: ...
    def salvar(self, n: Notificacao) -> None: ...
    def obter(self, id: int) -> Notificacao | None: ...
    def prontas(self, agora: datetime, limite: int) -> list[Notificacao]: ...
    def cancelar_pendentes(self, referencia: str, tipos: tuple[str, ...]) -> int: ...
    def listar(self, paginacao: Paginacao, status: str | None) -> Pagina[Notificacao]: ...
    def contagem_por_status(self) -> dict[str, int]: ...


class ProvedorDeMensagens(Protocol):
    def enviar(self, n: Notificacao) -> None:
        """Levanta exceção em caso de falha (o despachante agenda nova tentativa)."""
        ...


def _data_br(iso: str) -> str:
    return date.fromisoformat(iso[:10]).strftime("%d/%m/%Y")


class AssinanteDeEventos:
    """Converte eventos de domínio em notificações (gravadas na Outbox)."""

    HORA_LEMBRETE_VACINA = time(9, 0)

    def __init__(self, repo: RepositorioDeNotificacoes, relogio: Callable[[], datetime] = datetime.now,
                 nome_clinica: str = "Clínica VetCare") -> None:
        self._repo = repo
        self._agora = relogio
        self._clinica = nome_clinica

    def assinar(self, barramento) -> None:
        barramento.inscrever("ConsultaAgendada", self.consulta_agendada)
        barramento.inscrever("ConsultaCancelada", self.consulta_cancelada)
        barramento.inscrever("VacinaRegistrada", self.vacina_registrada)

    def _criar(self, tipo, dados, assunto, corpo, referencia, quando, sensivel=False) -> None:
        destino = escolher_canal(dados.get("tutor_email") or dados.get("email"), dados.get("tutor_telefone"))
        if destino is None:
            log.info("Sem contato para notificar (%s, %s)", tipo, referencia)
            return
        canal, endereco = destino
        self._repo.criar(Notificacao(tipo, canal, endereco, assunto, corpo, referencia,
                                     quando.replace(microsecond=0), sensivel))

    # ------------------------------------------------------------ consultas
    def consulta_agendada(self, e: EventoDeDominio) -> None:
        d = e.dados
        inicio = datetime.fromisoformat(d["inicio"])
        quando_txt = f"{inicio.strftime('%d/%m/%Y')} às {inicio.strftime('%H:%M')}"
        saudacao = f"Olá, {d.get('tutor_nome') or 'tutor(a)'}!"
        ref = f"consulta:{d['consulta_id']}"
        self._criar("CONSULTA_CONFIRMACAO", d, f"Consulta de {d.get('animal_nome')} agendada",
                    f"{saudacao} A consulta de {d.get('animal_nome')} com {d.get('veterinario_nome')} "
                    f"está agendada para {quando_txt}. {self._clinica}.", ref, self._agora())
        lembrete = inicio - timedelta(hours=24)
        if lembrete > self._agora():
            self._criar("CONSULTA_LEMBRETE", d, f"Lembrete: consulta de {d.get('animal_nome')} amanhã",
                        f"{saudacao} Lembramos que {d.get('animal_nome')} tem consulta com "
                        f"{d.get('veterinario_nome')} em {quando_txt}. Se não puder comparecer, avise a clínica. "
                        f"{self._clinica}.", ref, lembrete)

    def consulta_cancelada(self, e: EventoDeDominio) -> None:
        d = e.dados
        ref = f"consulta:{d['consulta_id']}"
        self._repo.cancelar_pendentes(ref, ("CONSULTA_LEMBRETE", "CONSULTA_CONFIRMACAO"))
        inicio = datetime.fromisoformat(d["inicio"])
        self._criar("CONSULTA_CANCELAMENTO", d, f"Consulta de {d.get('animal_nome')} cancelada",
                    f"Olá, {d.get('tutor_nome') or 'tutor(a)'}! A consulta de {d.get('animal_nome')} marcada para "
                    f"{inicio.strftime('%d/%m/%Y às %H:%M')} foi cancelada. Para remarcar, fale com a clínica. "
                    f"{self._clinica}.", ref, self._agora())

    # ------------------------------------------------------------ vacinas
    def vacina_registrada(self, e: EventoDeDominio) -> None:
        d = e.dados
        if not d.get("proxima_dose"):
            return
        proxima = date.fromisoformat(d["proxima_dose"])
        ref = f"vacina:{d['vacina_id']}"
        saudacao = f"Olá, {d.get('tutor_nome') or 'tutor(a)'}!"
        self._criar("VACINA_REGISTRADA", d, f"Vacina de {d.get('animal_nome')} registrada",
                    f"{saudacao} Registramos a vacina {d.get('tipo')} de {d.get('animal_nome')} em "
                    f"{_data_br(d['data_aplicacao'])}. Próxima dose prevista para {proxima.strftime('%d/%m/%Y')}. "
                    f"{self._clinica}.", ref, self._agora())
        lembrete = datetime.combine(proxima - timedelta(days=7), self.HORA_LEMBRETE_VACINA)
        if lembrete > self._agora():
            self._criar("VACINA_LEMBRETE", d, f"Lembrete: vacina de {d.get('animal_nome')}",
                        f"{saudacao} A próxima dose da vacina {d.get('tipo')} de {d.get('animal_nome')} está "
                        f"prevista para {proxima.strftime('%d/%m/%Y')}. Agende com a clínica. {self._clinica}.",
                        ref, lembrete)



class DespachanteDeNotificacoes:
    def __init__(self, repo: RepositorioDeNotificacoes, provedor: ProvedorDeMensagens,
                 relogio: Callable[[], datetime] = datetime.now) -> None:
        self._repo = repo
        self._provedor = provedor
        self._agora = relogio

    def processar(self, limite: int = 50) -> dict[str, int]:
        agora = self._agora()
        enviadas = falhas = 0
        for n in self._repo.prontas(agora, limite):
            try:
                self._provedor.enviar(n)
                n.registrar_envio(agora)
                enviadas += 1
            except Exception as erro:  # noqa: BLE001 - qualquer falha do provedor vira retentativa
                n.registrar_falha(f"{type(erro).__name__}: {erro}", agora)
                falhas += 1
                log.warning("Falha ao enviar notificação %s (tentativa %s): %s", n.id, n.tentativas, erro)
            self._repo.salvar(n)
        return {"enviadas": enviadas, "falhas": falhas}


class NotificacaoService:
    def __init__(self, repo: RepositorioDeNotificacoes, despachante: DespachanteDeNotificacoes) -> None:
        self._repo = repo
        self._despachante = despachante

    def listar(self, paginacao: Paginacao, status: str | None) -> Pagina[Notificacao]:
        return self._repo.listar(paginacao, status)

    def resumo(self) -> dict[str, int]:
        return self._repo.contagem_por_status()

    def processar_agora(self) -> dict[str, int]:
        return self._despachante.processar()

    def reenviar(self, id: int) -> Notificacao:
        n = self._repo.obter(id)
        if n is None:
            raise NaoEncontrado("Notificação não encontrada.")
        if n.status != StatusNotificacao.FALHOU:
            raise Conflito("Só notificações com falha podem ser reenviadas.")
        n.reenviar()
        self._repo.salvar(n)
        return n
