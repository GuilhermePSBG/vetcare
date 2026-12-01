"""Tabela Outbox de notificações (dona: módulo Comunicação)."""
from __future__ import annotations

import sqlite3
from datetime import datetime

from vetcare.compartilhado.tipos import Pagina, Paginacao
from vetcare.infraestrutura.banco import BancoDeDados

from ..dominio.notificacao import Canal, Notificacao, StatusNotificacao

ESQUEMA = """
CREATE TABLE IF NOT EXISTS notificacoes (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo               TEXT NOT NULL,
    canal              TEXT NOT NULL CHECK (canal IN ('EMAIL','SMS')),
    destinatario       TEXT NOT NULL,
    assunto            TEXT NOT NULL,
    corpo              TEXT NOT NULL,
    referencia         TEXT NOT NULL,
    agendada_para      TEXT NOT NULL,
    sensivel           INTEGER NOT NULL DEFAULT 0,
    status             TEXT NOT NULL CHECK (status IN ('PENDENTE','ENVIADA','FALHOU','CANCELADA')),
    tentativas         INTEGER NOT NULL DEFAULT 0,
    proxima_tentativa  TEXT,
    ultimo_erro        TEXT,
    enviada_em         TEXT,
    criado_em          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_notificacoes_fila ON notificacoes(status, agendada_para);
CREATE INDEX IF NOT EXISTS ix_notificacoes_ref ON notificacoes(referencia);
"""


def _dt(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


def _notificacao(l: sqlite3.Row) -> Notificacao:
    return Notificacao(
        id=l["id"], tipo=l["tipo"], canal=Canal(l["canal"]), destinatario=l["destinatario"],
        assunto=l["assunto"], corpo=l["corpo"], referencia=l["referencia"],
        agendada_para=datetime.fromisoformat(l["agendada_para"]), sensivel=bool(l["sensivel"]),
        status=StatusNotificacao(l["status"]), tentativas=l["tentativas"],
        proxima_tentativa=_dt(l["proxima_tentativa"]), ultimo_erro=l["ultimo_erro"],
        enviada_em=_dt(l["enviada_em"]), criado_em=datetime.fromisoformat(l["criado_em"]),
    )


class RepositorioDeNotificacoesSQLite:
    def __init__(self, banco: BancoDeDados) -> None:
        self._banco = banco

    def criar(self, n: Notificacao) -> Notificacao:
        with self._banco.transacao() as c:
            n.id = c.execute(
                "INSERT INTO notificacoes (tipo, canal, destinatario, assunto, corpo, referencia, agendada_para,"
                " sensivel, status, tentativas, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (n.tipo, n.canal.value, n.destinatario, n.assunto, n.corpo, n.referencia,
                 n.agendada_para.isoformat(), int(n.sensivel), n.status.value, n.tentativas, n.criado_em.isoformat()),
            ).lastrowid
        return n

    def salvar(self, n: Notificacao) -> None:
        with self._banco.transacao() as c:
            c.execute(
                "UPDATE notificacoes SET status=?, tentativas=?, proxima_tentativa=?, ultimo_erro=?, enviada_em=?"
                " WHERE id=?",
                (n.status.value, n.tentativas, n.proxima_tentativa.isoformat() if n.proxima_tentativa else None,
                 n.ultimo_erro, n.enviada_em.isoformat() if n.enviada_em else None, n.id),
            )

    def obter(self, id: int) -> Notificacao | None:
        with self._banco.transacao() as c:
            l = c.execute("SELECT * FROM notificacoes WHERE id=?", (id,)).fetchone()
        return _notificacao(l) if l else None

    def prontas(self, agora: datetime, limite: int) -> list[Notificacao]:
        with self._banco.transacao() as c:
            linhas = c.execute(
                "SELECT * FROM notificacoes WHERE status='PENDENTE' AND agendada_para<=?"
                " AND (proxima_tentativa IS NULL OR proxima_tentativa<=?) ORDER BY agendada_para, id LIMIT ?",
                (agora.isoformat(), agora.isoformat(), limite),
            ).fetchall()
        return [_notificacao(l) for l in linhas]

    def cancelar_pendentes(self, referencia: str, tipos: tuple[str, ...]) -> int:
        marcas = ",".join("?" * len(tipos))
        with self._banco.transacao() as c:
            return c.execute(
                f"UPDATE notificacoes SET status='CANCELADA' WHERE referencia=? AND status='PENDENTE'"
                f" AND tipo IN ({marcas})", (referencia, *tipos)).rowcount

    def listar(self, paginacao: Paginacao, status: str | None) -> Pagina[Notificacao]:
        filtro, args = ("WHERE status=?", [status]) if status else ("", [])
        with self._banco.transacao() as c:
            total = c.execute(f"SELECT COUNT(*) FROM notificacoes {filtro}", args).fetchone()[0]
            linhas = c.execute(f"SELECT * FROM notificacoes {filtro} ORDER BY id DESC LIMIT ? OFFSET ?",
                               [*args, paginacao.tamanho, paginacao.offset]).fetchall()
        return Pagina([_notificacao(l) for l in linhas], total, paginacao.pagina, paginacao.tamanho)

    def contagem_por_status(self) -> dict[str, int]:
        with self._banco.transacao() as c:
            return {l[0]: l[1] for l in c.execute("SELECT status, COUNT(*) FROM notificacoes GROUP BY status")}
