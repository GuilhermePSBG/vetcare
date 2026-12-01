# VetCare: Sistema de Gestão para Clínica Veterinária

Trabalho final de Engenharia de Software 1 (UFBA).
Versão final do VetCare, seguindo a arquitetura definida na Etapa 1: **monolito modular com
arquitetura hexagonal (portas e adaptadores) em cada módulo**.

**15 dos 17 requisitos funcionais estão implementados (88%; o mínimo pedido era 80%).**
Ficaram para uma próxima versão o REQ 03 (Recuperar Senha) e o REQ 17 (Relatórios Gerenciais),
ambos de prioridade Média. O motivo está em `docs/ADRs-EtapaFinal.md`.

## Requisitos implementados

| REQ | Requisito | Prioridade | Módulo | Etapa |
|---|---|---|---|---|
| 01 | Manter Usuário | Alta | Identidade e Acesso | 2 |
| 02 | Autenticar Usuário | Alta | Identidade e Acesso | 2 |
| 04 | Manter Tutor | Alta | Cadastro | 2 |
| 05 | Manter Animal | Alta | Cadastro | 2 |
| 06 | Manter Veterinário | Alta | Cadastro | 2 |
| 07 | Agendar Consulta | Alta | Agenda | 2 |
| 08 | Cancelar Consulta | Alta | Agenda | Final |
| 09 | Consultar Agenda (dia, semana, profissional) | Alta | Agenda | Final |
| 10 | Registrar Atendimento | Alta | Clínico | Final |
| 11 | Manter Prontuário | Alta | Clínico | Final |
| 12 | Registrar Vacinação | Média | Clínico (Imunização) | Final |
| 13 | Emitir Prescrição | Média | Clínico | Final |
| 14 | Registrar Pagamento | Alta | Financeiro (Cobrança) | Final |
| 15 | Dashboard Financeiro | Média | Gerencial | Final |
| 16 | Notificar Tutor | Média | Comunicação | Final |

## Como rodar

Pré-requisito: **Python 3.10 ou superior** (no Windows, o `iniciar.bat` instala sozinho se faltar).

### Windows (atalho)

Extraia o projeto (não rode de dentro do `.zip`) e dê dois cliques em **`iniciar.bat`**. Na primeira
vez ele procura um Python 3.10+; se não houver, instala o Python 3.12 só para o usuário atual, sem
senha de administrador (pelo `winget` ou, se não existir, baixando o instalador oficial do
python.org). Em seguida cria o ambiente, instala as dependências e carrega os dados de demonstração.
A primeira vez precisa de internet e leva alguns minutos. Depois ele só sobe o servidor e abre o
navegador. Para voltar aos dados iniciais, feche o sistema e rode **`resetar_dados.bat`**.

> Atualizando da Etapa 2? Rode `resetar_dados.bat` uma vez para carregar o histórico de demonstração
> da versão final. Bancos antigos também funcionam: as colunas novas são criadas automaticamente.

### Qualquer sistema (terminal)

```bash
git clone https://github.com/GuilhermePSBG/vetcare.git
cd vetcare
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m vetcare.dados_exemplo   # dados de demonstração (banco vazio)
python -m vetcare                 # http://127.0.0.1:8000
```

### Usuários de demonstração

| Perfil | E-mail | Senha |
|---|---|---|
| Administrador | `admin@vetcare.local` | `Admin@123` |
| Recepcionista | `recepcao@vetcare.local` | `Senha@123` |
| Veterinário (Dr. Paulo Andrade) | `vet@vetcare.local` | `Senha@123` |
| Veterinária (Dra. Marina Lopes) | `marina@vetcare.local` | `Senha@123` |

Os dados de demonstração trazem 8 semanas de histórico (consultas, atendimentos, vacinas,
pagamentos, cancelamentos e estornos), três consultas **hoje** para o Dr. Paulo atender e
consultas nos próximos dias.

### Roteiro rápido de demonstração

1. **Recepção:** veja a Agenda por dia, semana ou profissional; cancele uma consulta; agende outra.
2. **Veterinário (`vet@`):** na agenda de hoje, clique em **Atender**, registre o atendimento com
   prescrição; no prontuário, corrija o atendimento (gera a versão 2), registre uma vacina e
   imprima a receita.
3. **Recepção:** em **Pagamentos**, registre o pagamento do atendimento; em **Notificações**,
   veja as mensagens enviadas ao tutor.
4. **Administrador:** **Dashboard**, estorno de pagamento e **Auditoria**. Se alguém esquecer a
   senha, o administrador define uma nova em **Usuários**.

### Testes

```bash
pytest
```

São **79 testes**: regras de domínio (sem banco), serviços, fluxos ponta a ponta pela API e
**testes de arquitetura**, que falham se a regra de dependência entre módulos for violada. Eles
também rodam no GitHub Actions.

## Arquitetura no código

```
vetcare/
├── app.py            ponto de composição + fachada REST (token e RBAC em todas as rotas)
├── compartilhado/    eventos de domínio, exceções, tipos comuns
├── infraestrutura/   banco (SQLite + migração), configuração, contrato HTTP
├── identidade/       REQ 01, 02       usuários, login, perfis
├── cadastro/         REQ 04, 05, 06   tutores, animais, veterinários
├── agenda/           REQ 07, 08, 09   agendar, cancelar, consultar agenda
├── clinico/          REQ 10 a 13      atendimento, prontuário versionado, vacinas, prescrição
├── financeiro/       REQ 14           pagamentos idempotentes e estornos
├── gerencial/        REQ 15           dashboard financeiro (somente leitura)
├── comunicacao/      REQ 16           notificações com Outbox e retentativa
├── auditoria/        trilha somente de inserção, alimentada por eventos
└── web/static/       Portal Web (SPA)
```

Cada módulo tem `dominio/` (regras, sem banco nem web), `aplicacao/` (serviços), `adaptadores/`
(SQLite e HTTP) e expõe só o `api.py`. As decisões estão em `docs/ADRs-Etapa2.md` e
`docs/ADRs-EtapaFinal.md`.

### Garantias de integridade

- **Consulta:** índice único veterinário + horário ativo impede dupla marcação; cancelar libera o horário.
- **Prontuário:** só aceita acréscimos. Corrigir gera nova versão, e gatilhos no banco impedem
  UPDATE/DELETE em atendimentos, versões e vacinas.
- **Pagamento:** valores em centavos; chave de idempotência (clique duplo não cobra duas vezes);
  pagamento nunca é editado, e a correção é feita por estorno.
- **Notificação:** gravada na mesma transação do fato (Outbox) e enviada depois, com até 5 tentativas.

## Perfis e permissões

| Funcionalidade | Administrador | Recepcionista | Veterinário |
|---|:-:|:-:|:-:|
| Usuários, auditoria, estorno | ✔ | | |
| Tutores, animais, agendar e cancelar consultas | ✔ | ✔ | |
| Agenda (consultar) | ✔ | ✔ | ✔ |
| Atendimento, prontuário, registrar vacina | | | ✔ |
| Imprimir receita | | ✔ | ✔ |
| Pagamentos | ✔ | ✔ | |
| Dashboard financeiro | ✔ | | |
| Notificações | ✔ | ✔ | |

## Principais rotas da API

Todas exigem `Authorization: Bearer <token>`, exceto login e saúde. Os erros
seguem o formato `{"erro": {"codigo", "mensagem", "detalhes"}}`.

| Método | Rota | REQ |
|---|---|---|
| POST | `/api/auth/login` | 02 |
| GET/POST/PUT/DELETE | `/api/usuarios`, `/api/tutores`, `/api/animais`, `/api/veterinarios` | 01, 04-06 |
| POST | `/api/consultas` · GET `/api/agenda/horarios-livres` | 07 |
| POST | `/api/consultas/{id}/cancelar` | 08 |
| GET | `/api/consultas?data=` ou `?inicio=&fim=&veterinario_id=` | 09 |
| POST | `/api/consultas/{id}/atendimento` · `/api/atendimentos/{id}/correcoes` | 10, 11 |
| GET | `/api/animais/{id}/prontuario` · `/api/atendimentos/{id}` | 11 |
| GET/POST | `/api/animais/{id}/vacinas` · GET `/api/vacinas/catalogo`, `/api/vacinas/previstas` | 12 |
| GET | `/api/atendimentos/{id}/receita` | 13 |
| GET/POST | `/api/pagamentos`, `/api/pagamentos/pendentes` · POST `/api/pagamentos/{id}/estorno` | 14 |
| GET | `/api/dashboard?inicio=&fim=` | 15 |
| GET | `/api/notificacoes` · POST `/api/notificacoes/processar`, `/api/notificacoes/{id}/reenviar` | 16 |

## Configuração (variáveis de ambiente)

| Variável | Padrão | Descrição |
|---|---|---|
| `VETCARE_DB` | `vetcare.db` | Arquivo do banco |
| `VETCARE_SEGREDO` | aleatório | Segredo dos tokens (**defina em produção**) |
| `VETCARE_VALOR_CONSULTA` | `15000` | Valor sugerido da consulta, em centavos |
| `VETCARE_SMTP_HOST`, `_PORTA`, `_USUARIO`, `_SENHA`, `_REMETENTE` | vazio | E-mail real (senão, envio simulado) |
| `VETCARE_CAIXA_SAIDA` | `caixa_de_saida` | Pasta das mensagens simuladas |
| `VETCARE_CICLO_NOTIFICACOES` | `15` | Segundos entre ciclos de envio (0 desliga) |
| `VETCARE_CUSTO_HASH` | `17` | Custo do scrypt (mínimo OWASP) |
| `VETCARE_TOKEN_HORAS` | `8` | Validade da sessão, em horas |

## Documentação

- `docs/VetCare_Trabalho_Final.pdf`: documento da etapa final (ABNT)
- `docs/VetCare_Trabalho_Final_Apresentacao.pptx`: apresentação
- `docs/ADRs-Etapa2.md` e `docs/ADRs-EtapaFinal.md`: decisões arquiteturais
