"""PagamentoController (REQ 14)."""
from __future__ import annotations

from vetcare.compartilhado.tipos import validar_data
from vetcare.infraestrutura.http import Requisicao, Resposta, Rota, pagina_para_json

from ..aplicacao.servicos import PagamentoService
from ..dominio.pagamento import Pagamento
from ..dominio.portas import ClinicoLeitura


def criar_rotas(pagamentos: PagamentoService, clinico: ClinicoLeitura) -> list[Rota]:
    def atendimento_json(a) -> dict:
        return {
            "id": a.id, "consulta_id": a.consulta_id, "animal_id": a.animal_id, "animal_nome": a.animal_nome,
            "tutor_id": a.tutor_id, "tutor_nome": a.tutor_nome, "veterinario_nome": a.veterinario_nome,
            "realizado_em": a.realizado_em.isoformat(timespec="minutes"),
            "procedimentos": list(a.procedimentos), "tem_prescricao": a.tem_prescricao,
        }

    def pagamento_json(p: Pagamento, cache: dict | None = None) -> dict:
        cache = cache if cache is not None else {}
        if p.atendimento_id not in cache:
            cache[p.atendimento_id] = clinico.atendimento(p.atendimento_id)
        a = cache[p.atendimento_id]
        return {
            "id": p.id, "atendimento_id": p.atendimento_id,
            "animal_nome": a.animal_nome if a else None, "tutor_nome": a.tutor_nome if a else None,
            "itens": [{"descricao": i.descricao, "valor_centavos": i.valor_centavos} for i in p.itens],
            "total_centavos": p.total_centavos, "forma": p.forma.value, "parcelas": p.parcelas,
            "status": p.status, "registrado_em": p.registrado_em.isoformat(timespec="minutes"),
            "estorno": {"motivo": p.estorno.motivo, "estornado_em": p.estorno.estornado_em.isoformat(timespec="minutes")}
            if p.estorno else None,
        }

    def pendentes(req: Requisicao) -> Resposta:
        return Resposta(200, {"itens": [
            {"atendimento": atendimento_json(x["atendimento"]), "itens_sugeridos": x["itens_sugeridos"]}
            for x in pagamentos.pendentes()
        ]})

    def registrar(req: Requisicao) -> Resposta:
        pagamento, criado = pagamentos.registrar(req.corpo, req.usuario)
        return Resposta(201 if criado else 200, {**pagamento_json(pagamento), "reaproveitado": not criado})

    def estornar(req: Requisicao) -> Resposta:
        return Resposta(200, pagamento_json(pagamentos.estornar(req.id(), req.corpo, req.usuario)))

    def obter(req: Requisicao) -> Resposta:
        return Resposta(200, pagamento_json(pagamentos.obter(req.id())))

    def listar(req: Requisicao) -> Resposta:
        inicio = validar_data(req.consulta["inicio"], "inicio") if req.consulta.get("inicio") else None
        fim = validar_data(req.consulta["fim"], "fim") if req.consulta.get("fim") else None
        cache: dict = {}
        pagina = pagamentos.listar(req.paginacao(), inicio, fim)
        return Resposta(200, pagina_para_json(pagina, lambda p: pagamento_json(p, cache)))

    return [
        Rota("GET", "/api/pagamentos/pendentes", pendentes, "pagamentos:ler"),
        Rota("GET", "/api/pagamentos", listar, "pagamentos:ler"),
        Rota("POST", "/api/pagamentos", registrar, "pagamentos:registrar"),
        Rota("GET", "/api/pagamentos/{id:int}", obter, "pagamentos:ler"),
        Rota("POST", "/api/pagamentos/{id:int}/estorno", estornar, "pagamentos:estornar"),
    ]
