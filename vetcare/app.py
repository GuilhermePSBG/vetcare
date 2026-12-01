"""Ponto de composição e fachada da API REST do VetCare.

- Instancia os adaptadores e liga as portas de cada módulo (injeção de dependência).
- Converte as `Rota`s dos módulos em rotas Starlette, aplicando autenticação por
  token e autorização por perfil (RBAC) em TODAS as rotas, num só lugar (ADR-003).
- Converte exceções de domínio em erros JSON padronizados.
- Serve o Portal Web (SPA) a partir de vetcare/web/static.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import asyncio
from contextlib import asynccontextmanager

from vetcare.agenda.adaptadores import http as agenda_http
from vetcare.agenda.adaptadores.repositorio_sqlite import ESQUEMA as ESQUEMA_AGENDA
from vetcare.agenda.adaptadores.repositorio_sqlite import COLUNAS_NOVAS as COLUNAS_NOVAS_CONSULTAS
from vetcare.agenda.adaptadores.repositorio_sqlite import RepositorioDeConsultasSQLite
from vetcare.agenda.aplicacao.servicos import AgendamentoService
from vetcare.agenda.api import AgendaPort
from vetcare.agenda.dominio.consulta import DisponibilidadeService, HorarioDeFuncionamento
from vetcare.auditoria.modulo import ESQUEMA as ESQUEMA_AUDITORIA
from vetcare.auditoria.modulo import TrilhaDeAuditoria
from vetcare.cadastro.adaptadores import http as cadastro_http
from vetcare.cadastro.adaptadores.repositorio_sqlite import ESQUEMA as ESQUEMA_CADASTRO
from vetcare.cadastro.adaptadores.repositorio_sqlite import COLUNAS_NOVAS_VETERINARIOS
from vetcare.cadastro.adaptadores.repositorio_sqlite import (
    RepositorioDeAnimaisSQLite,
    RepositorioDeTutoresSQLite,
    RepositorioDeVeterinariosSQLite,
)
from vetcare.cadastro.aplicacao.servicos import AnimalService, TutorService, VeterinarioService
from vetcare.cadastro.api import CadastroPort
from vetcare.clinico.adaptadores import http as clinico_http
from vetcare.clinico.adaptadores.repositorio_sqlite import ESQUEMA as ESQUEMA_CLINICO
from vetcare.clinico.adaptadores.repositorio_sqlite import (
    RepositorioDeAtendimentosSQLite,
    RepositorioDeVacinasSQLite,
)
from vetcare.clinico.aplicacao.servicos import (
    AtendimentoService,
    PrescricaoService,
    ProntuarioService,
    VacinaService,
)
from vetcare.clinico.api import ClinicoPort
from vetcare.comunicacao.adaptadores import http as comunicacao_http
from vetcare.comunicacao.adaptadores.provedores import ProvedorPorCanal, ProvedorSimulado, ProvedorSMTP
from vetcare.comunicacao.adaptadores.repositorio_sqlite import ESQUEMA as ESQUEMA_COMUNICACAO
from vetcare.comunicacao.adaptadores.repositorio_sqlite import RepositorioDeNotificacoesSQLite
from vetcare.comunicacao.aplicacao.servicos import (
    AssinanteDeEventos,
    DespachanteDeNotificacoes,
    NotificacaoService,
)
from vetcare.compartilhado.eventos import BarramentoDeEventos
from vetcare.compartilhado.excecoes import DadosInvalidos, ErroDeDominio, NaoAutenticado
from vetcare.compartilhado.tipos import Perfil
from vetcare.financeiro.adaptadores import http as financeiro_http
from vetcare.financeiro.adaptadores.repositorio_sqlite import ESQUEMA as ESQUEMA_FINANCEIRO
from vetcare.financeiro.adaptadores.repositorio_sqlite import RepositorioDePagamentosSQLite
from vetcare.financeiro.aplicacao.servicos import PagamentoService
from vetcare.financeiro.api import FinanceiroPort
from vetcare.gerencial.adaptadores import http as gerencial_http
from vetcare.gerencial.aplicacao.servicos import DashboardService
from vetcare.identidade.adaptadores import http as identidade_http
from vetcare.identidade.adaptadores.hash_scrypt import HashScrypt
from vetcare.identidade.adaptadores.repositorio_sqlite import ESQUEMA as ESQUEMA_IDENTIDADE
from vetcare.identidade.adaptadores.repositorio_sqlite import RepositorioDeUsuariosSQLite
from vetcare.identidade.adaptadores.token_jwt import TokenJWT
from vetcare.identidade.aplicacao.servicos import AutenticacaoService, UsuarioService
from vetcare.identidade.api import IdentidadeAPI
from vetcare.identidade.dominio.usuario import Usuario
from vetcare.infraestrutura.banco import BancoDeDados
from vetcare.infraestrutura.config import Configuracao
from vetcare.infraestrutura.http import Requisicao, Rota

log = logging.getLogger("vetcare")
PASTA_WEB = Path(__file__).parent / "web" / "static"


@dataclass
class Contexto:
    """Tudo o que foi montado - útil para testes e para o script de dados de exemplo."""

    config: Configuracao
    banco: BancoDeDados
    eventos: BarramentoDeEventos
    identidade: IdentidadeAPI
    usuarios: UsuarioService
    autenticacao: AutenticacaoService
    tutores: TutorService
    animais: AnimalService
    veterinarios: VeterinarioService
    agenda: AgendamentoService
    auditoria: TrilhaDeAuditoria
    rotas: list[Rota]
    atendimentos: AtendimentoService = None
    prontuario: ProntuarioService = None
    vacinas: VacinaService = None
    prescricoes: PrescricaoService = None
    pagamentos: PagamentoService = None
    dashboard: DashboardService = None
    notificacoes: NotificacaoService = None
    despachante: DespachanteDeNotificacoes = None
    cadastro_port: CadastroPort = None
    agenda_port: AgendaPort = None
    clinico_port: ClinicoPort = None


def montar(config: Configuracao | None = None) -> Contexto:
    config = config or Configuracao()
    banco = BancoDeDados(config.caminho_banco)
    # Ordem importa: Agenda referencia tabelas do Cadastro.
    # Ordem importa: tabelas que referenciam outras vêm depois delas.
    banco.aplicar_esquema(ESQUEMA_IDENTIDADE, ESQUEMA_CADASTRO, ESQUEMA_AGENDA)
    # Bancos criados na Etapa 2 ganham as colunas novas (migração simples).
    banco.garantir_colunas("consultas", COLUNAS_NOVAS_CONSULTAS)
    banco.garantir_colunas("veterinarios", COLUNAS_NOVAS_VETERINARIOS)
    banco.aplicar_esquema(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_veterinarios_usuario ON veterinarios(usuario_id);",
        ESQUEMA_CLINICO, ESQUEMA_FINANCEIRO, ESQUEMA_COMUNICACAO, ESQUEMA_AUDITORIA,
    )

    eventos = BarramentoDeEventos()
    auditoria = TrilhaDeAuditoria(banco)
    eventos.inscrever("*", auditoria.registrar)

    # Comunicação: só escuta eventos e grava na Outbox (mesma transação do fato).
    repo_notificacoes = RepositorioDeNotificacoesSQLite(banco)
    AssinanteDeEventos(repo_notificacoes).assinar(eventos)
    simulado = ProvedorSimulado(config.pasta_caixa_saida)
    email = (ProvedorSMTP(config.smtp_host, config.smtp_porta, config.smtp_usuario, config.smtp_senha,
                          config.smtp_remetente) if config.smtp_host else simulado)
    despachante = DespachanteDeNotificacoes(repo_notificacoes, ProvedorPorCanal(email, simulado))
    notificacoes = NotificacaoService(repo_notificacoes, despachante)

    # Identidade e Acesso
    repo_usuarios = RepositorioDeUsuariosSQLite(banco)
    hash_senha = HashScrypt(config.custo_hash_log2)
    usuarios = UsuarioService(repo_usuarios, hash_senha, eventos)
    autenticacao = AutenticacaoService(
        repo_usuarios, hash_senha, TokenJWT(config.segredo_token, config.horas_validade_token),
        eventos, config.max_tentativas_login, config.minutos_bloqueio,
    )
    identidade = IdentidadeAPI(autenticacao)

    # Cadastro (Tutores e Animais + Equipe Clínica)
    repo_tutores = RepositorioDeTutoresSQLite(banco)
    tutores = TutorService(repo_tutores, eventos)
    animais = AnimalService(RepositorioDeAnimaisSQLite(banco), repo_tutores, eventos)
    veterinarios = VeterinarioService(RepositorioDeVeterinariosSQLite(banco), eventos)
    cadastro_port = CadastroPort(tutores, animais, veterinarios)

    # Agenda - consome o Cadastro apenas pela interface pública (CadastroPort)
    repo_consultas = RepositorioDeConsultasSQLite(banco)
    agenda = AgendamentoService(
        repo_consultas,
        cadastro_port,
        DisponibilidadeService(
            HorarioDeFuncionamento(config.hora_abertura, config.hora_fechamento),
            config.duracao_consulta_min,
        ),
        eventos,
        unidade_de_trabalho=banco.transacao,
    )

    agenda_port = AgendaPort(agenda, repo_consultas)

    # Clínico - consome Agenda e Cadastro pelas interfaces públicas
    repo_atendimentos = RepositorioDeAtendimentosSQLite(banco)
    repo_vacinas = RepositorioDeVacinasSQLite(banco)
    atendimentos = AtendimentoService(repo_atendimentos, agenda_port, cadastro_port, eventos,
                                      unidade_de_trabalho=banco.transacao)
    prontuario = ProntuarioService(repo_atendimentos, repo_vacinas, cadastro_port, eventos)
    vacinas = VacinaService(repo_vacinas, cadastro_port, eventos, unidade_de_trabalho=banco.transacao)
    prescricoes = PrescricaoService(repo_atendimentos, cadastro_port, eventos)
    clinico_port = ClinicoPort(repo_atendimentos, repo_vacinas, cadastro_port)

    # Financeiro - consome o Clínico
    repo_pagamentos = RepositorioDePagamentosSQLite(banco)
    pagamentos = PagamentoService(repo_pagamentos, clinico_port, eventos, config.valor_consulta_centavos,
                                  unidade_de_trabalho=banco.transacao)
    financeiro_port = FinanceiroPort(repo_pagamentos)

    # Gerencial - somente leitura (ADR-017)
    dashboard = DashboardService(financeiro_port, clinico_port, agenda_port)

    _garantir_administrador(repo_usuarios, hash_senha, config)

    rotas = [
        *identidade_http.criar_rotas(usuarios, autenticacao),
        *cadastro_http.criar_rotas(tutores, animais, veterinarios),
        *agenda_http.criar_rotas(agenda, cadastro_port),
        *clinico_http.criar_rotas(atendimentos, prontuario, vacinas, prescricoes, cadastro_port),
        *financeiro_http.criar_rotas(pagamentos, clinico_port),
        *gerencial_http.criar_rotas(dashboard),
        *comunicacao_http.criar_rotas(notificacoes),
        *auditoria.rotas(),
    ]
    return Contexto(config, banco, eventos, identidade, usuarios, autenticacao, tutores, animais,
                    veterinarios, agenda, auditoria, rotas, atendimentos, prontuario, vacinas,
                    prescricoes, pagamentos, dashboard, notificacoes, despachante, cadastro_port,
                    agenda_port, clinico_port)


def _garantir_administrador(repo, hash_senha, config: Configuracao) -> None:
    """Na primeira execução cria o administrador inicial (configurável por variáveis de ambiente)."""
    if repo.contar_admins_ativos() == 0 and repo.obter_por_email(config.admin_email) is None:
        repo.salvar(
            Usuario(nome="Administrador", email=config.admin_email, perfil=Perfil.ADMINISTRADOR,
                    hash_senha=hash_senha.gerar(config.admin_senha))
        )
        log.warning("Administrador inicial criado: %s (troque a senha!)", config.admin_email)


# --------------------------------------------------------------------- fachada HTTP
def _erro(status: int, codigo: str, mensagem: str, detalhes: dict | None = None) -> JSONResponse:
    return JSONResponse(
        {"erro": {"codigo": codigo, "mensagem": mensagem, "detalhes": detalhes or {}}}, status_code=status
    )


def _adaptar(rota: Rota, identidade: IdentidadeAPI):
    async def endpoint(request: Request) -> Response:
        try:
            corpo: dict = {}
            if request.method in ("POST", "PUT", "PATCH"):
                bruto = await request.body()
                if bruto:
                    try:
                        corpo = json.loads(bruto)
                    except json.JSONDecodeError:
                        raise DadosInvalidos("Corpo da requisição não é um JSON válido.")
                    if not isinstance(corpo, dict):
                        raise DadosInvalidos("O corpo da requisição deve ser um objeto JSON.")

            usuario = None
            if rota.permissao is not None:
                cabecalho = request.headers.get("authorization", "")
                if not cabecalho.lower().startswith("bearer "):
                    raise NaoAutenticado("Faça login para continuar.")
                usuario = await run_in_threadpool(identidade.autenticar, cabecalho[7:].strip())
                if rota.permissao != "autenticado":
                    identidade.exigir(usuario, rota.permissao)

            req = Requisicao(
                parametros=dict(request.path_params),
                consulta=dict(request.query_params),
                corpo=corpo,
                usuario=usuario,
                ip=request.client.host if request.client else None,
            )
            resposta = await run_in_threadpool(rota.manipulador, req)
            if resposta.status == 204:
                return Response(status_code=204)
            if resposta.media_type:
                cabecalhos = {}
                if resposta.nome_arquivo:
                    cabecalhos["Content-Disposition"] = f'attachment; filename="{resposta.nome_arquivo}"'
                return Response(resposta.corpo, status_code=resposta.status, media_type=resposta.media_type,
                                headers=cabecalhos)
            return JSONResponse(resposta.corpo, status_code=resposta.status)
        except ErroDeDominio as e:
            return _erro(e.status_http, e.codigo, e.mensagem, e.detalhes)
        except Exception:  # noqa: BLE001
            log.exception("Erro inesperado em %s %s", request.method, request.url.path)
            return _erro(500, "ERRO_INTERNO", "Ocorreu um erro inesperado. Tente novamente.")

    return endpoint


class CabecalhosDeSeguranca(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resposta = await call_next(request)
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        resposta.headers["X-Frame-Options"] = "DENY"
        resposta.headers["Referrer-Policy"] = "no-referrer"
        resposta.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
        )
        if request.url.path.startswith("/api/"):
            resposta.headers["Cache-Control"] = "no-store"
        return resposta


def criar_app(config: Configuracao | None = None) -> Starlette:
    ctx = montar(config)

    async def saude(_: Request) -> Response:
        try:
            with ctx.banco.transacao() as c:
                c.execute("SELECT 1")
            return JSONResponse({"status": "ok"})
        except Exception:  # noqa: BLE001
            return JSONResponse({"status": "erro"}, status_code=503)

    async def api_nao_encontrada(request: Request) -> Response:
        return _erro(404, "NAO_ENCONTRADO", "Rota da API não encontrada.")

    rotas_starlette = [Route("/api/saude", saude, methods=["GET"])]
    rotas_starlette += [
        Route(r.caminho, _adaptar(r, ctx.identidade), methods=[r.metodo]) for r in ctx.rotas
    ]
    rotas_starlette += [
        Route("/api/{resto:path}", api_nao_encontrada, methods=["GET", "POST", "PUT", "DELETE", "PATCH"]),
        Mount("/", StaticFiles(directory=PASTA_WEB, html=True), name="web"),
    ]
    @asynccontextmanager
    async def ciclo_de_vida(_app):
        """Despachante da Outbox em segundo plano, no mesmo processo (ADR-018)."""
        tarefa = None
        intervalo = ctx.config.segundos_ciclo_notificacoes
        if intervalo > 0:
            async def laco():
                while True:
                    try:
                        await run_in_threadpool(ctx.despachante.processar)
                    except Exception:  # noqa: BLE001 - o laço nunca morre
                        log.exception("Erro no despachante de notificações")
                    await asyncio.sleep(intervalo)
            tarefa = asyncio.create_task(laco())
        try:
            yield
        finally:
            if tarefa:
                tarefa.cancel()

    app = Starlette(routes=rotas_starlette, middleware=[Middleware(CabecalhosDeSeguranca)],
                    lifespan=ciclo_de_vida)
    app.state.contexto = ctx
    return app
