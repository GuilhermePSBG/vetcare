"""NotificacaoController: acompanhar a fila de notificações (REQ 16)."""
from __future__ import annotations

from vetcare.infraestrutura.http import Requisicao, Resposta, Rota, pagina_para_json

from ..aplicacao.servicos import NotificacaoService
from ..dominio.notificacao import Notificacao


def notificacao_json(n: Notificacao) -> dict:
    return {
        "id": n.id, "tipo": n.tipo, "canal": n.canal.value, "destinatario": n.destinatario,
        "assunto": n.assunto,
        "corpo": "Conteúdo protegido." if n.sensivel else n.corpo,
        "referencia": n.referencia, "status": n.status.value, "tentativas": n.tentativas,
        "agendada_para": n.agendada_para.isoformat(timespec="minutes"),
        "proxima_tentativa": n.proxima_tentativa.isoformat(timespec="minutes") if n.proxima_tentativa else None,
        "ultimo_erro": n.ultimo_erro,
        "enviada_em": n.enviada_em.isoformat(timespec="minutes") if n.enviada_em else None,
    }


def criar_rotas(notificacoes: NotificacaoService) -> list[Rota]:
    def listar(req: Requisicao) -> Resposta:
        status = (req.consulta.get("status") or "").upper() or None
        pagina = notificacoes.listar(req.paginacao(), status)
        return Resposta(200, {**pagina_para_json(pagina, notificacao_json), "resumo": notificacoes.resumo()})

    def processar(req: Requisicao) -> Resposta:
        return Resposta(200, notificacoes.processar_agora())

    def reenviar(req: Requisicao) -> Resposta:
        return Resposta(200, notificacao_json(notificacoes.reenviar(req.id())))

    return [
        Rota("GET", "/api/notificacoes", listar, "notificacoes:ler"),
        Rota("POST", "/api/notificacoes/processar", processar, "notificacoes:ler"),
        Rota("POST", "/api/notificacoes/{id:int}/reenviar", reenviar, "notificacoes:ler"),
    ]
