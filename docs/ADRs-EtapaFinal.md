# ADRs da etapa final: desvios e complementos à arquitetura da Etapa 1

As ADR-001 a ADR-009 (Etapa 1) e ADR-010 a ADR-015 (Etapa 2, em `ADRs-Etapa2.md`) continuam
válidas, exceto nos pontos alterados abaixo. A numeração continua a partir da ADR-016.

Nesta etapa foram implementados **15 dos 17 requisitos funcionais (88%)**. Ficaram de fora o
REQ 03 (Recuperar Senha) e o REQ 17 (Gerar Relatórios Gerenciais), ambos de prioridade Média
(ver o final deste documento).

| ADR | Título | Relação com a arquitetura | Status |
|---|---|---|---|
| ADR-016 | Provedor de mensagens simulado, com SMTP opcional | **Desvio**: sem serviço externo de mensagens contratado | Aceita |
| ADR-017 | Gerencial lê agenda e clínico pelas interfaces públicas | **Desvio** da tabela de dependências | Aceita |
| ADR-018 | Despachante da Outbox em segundo plano, no mesmo processo | **Desvio** da ADR-007 / ADR-013 | Aceita |
| ADR-019 | Vínculo entre conta de usuário e veterinário | Complemento (não previsto na Etapa 1) | Aceita |
| ADR-020 | Dashboard síncrono, com período máximo de 1 ano | **Desvio** parcial da ADR-009 | Aceita |
| ADR-021 | Atendimento e prontuário no mesmo pacote, com versões imutáveis | Refinamento dos componentes da Etapa 1 | Aceita |
| ADR-022 | Cache da agenda continua desnecessário após o REQ 09 | Reavaliação da ADR-014 | Aceita |

Medições citadas: banco com cerca de um ano de clínica cheia (5 veterinários, 400 tutores,
3.127 consultas atendidas e pagas), tempo medido na camada de aplicação, sem rede, p95.

---

## ADR-016: Provedor de mensagens simulado, com SMTP opcional

**Status:** Aceita. Desvio: a Etapa 1 previa um serviço externo de mensagens (e-mail/SMS).

**Contexto.** O REQ 16 pede notificar o tutor por e-mail ou SMS. Contratar um provedor de SMS ou WhatsApp exige conta, custo e chaves que o avaliador não
teria ao rodar o projeto.

**Decisão.** O módulo Comunicação depende só da porta `ProvedorDeMensagens`. São entregues três
adaptadores:
- `ProvedorSimulado` (padrão): grava cada mensagem em `caixa_de_saida/` e mostra um resumo na
  janela do servidor.
- `ProvedorSMTP`: envia e-mail de verdade quando `VETCARE_SMTP_HOST` está configurado.
- `ProvedorPorCanal`: e-mail para tutores com e-mail e SMS (simulado) para os demais.

**Alternativas.** Integrar um provedor real de SMS (custo e credenciais); não enviar nada (o
requisito ficaria só no papel).

**Consequências.** Positivas: o fluxo completo (fila, envio, falha, nova tentativa) funciona e pode ser
demonstrado; trocar de provedor é escrever um adaptador. Negativas: em produção é preciso configurar
o SMTP e contratar um provedor de SMS ou WhatsApp.

## ADR-017: Gerencial lê agenda e clínico pelas interfaces públicas

**Status:** Aceita. Desvio da tabela "Pode depender de" (gerencial → financeiro, compartilhado).

**Contexto.** O REQ 15 pede, além dos valores recebidos, a quantidade de atendimentos realizados,
e o dashboard mostra também a taxa de cancelamento. Esses dados pertencem a clínico e agenda, que a
tabela da Etapa 1 não deixava o gerencial consultar.

**Decisão.** O gerencial passa a ler também as interfaces públicas `AgendaPort` e `ClinicoPort`,
sempre somente leitura e nunca as tabelas. A `ClinicoPort` expõe só dados de
faturamento e contagem (animal, veterinário, procedimentos), nunca diagnóstico ou prescrição. A regra
nova está no teste de arquitetura.

**Alternativas.** Um modelo de leitura próprio do gerencial, alimentado por eventos (mais
desacoplado, mas exige reprocessar o histórico e lidar com dados defasados); ou consultar as tabelas
direto (quebra a regra 1 da arquitetura).

**Consequências.** Positivas: indicadores sempre consistentes com os dados de origem; nenhum módulo expõe
suas tabelas. Negativas: o gerencial conhece três interfaces; se elas mudarem, ele é afetado.

## ADR-018: Despachante da Outbox em segundo plano, no mesmo processo

**Status:** Aceita. Desvio da ADR-007/013, que previam um processo separado para o envio.

**Contexto.** A Outbox já garante que a notificação é gravada na mesma transação do fato de origem.
Falta quem envie. Um processo separado exigiria um segundo comando para rodar o sistema.

**Decisão.** Uma tarefa assíncrona dentro do próprio servidor processa a fila a cada 15 segundos
(`VETCARE_CICLO_NOTIFICACOES`), com retentativa e espera crescente: 1, 2, 4 e 8 minutos. Após 5
falhas, a notificação fica como FALHOU e pode ser reenviada pela tela. Também é possível processar a
fila na hora pela tela de Notificações.

**Alternativas.** Processo separado (o desenho original); fila externa como RabbitMQ (infraestrutura
desproporcional).

**Consequências.** Positivas: um comando sobe tudo; uma falha do provedor não afeta o atendimento.
Negativas: se o servidor estiver parado, a fila espera (nada se perde, ela é persistente); com várias
instâncias do servidor seria preciso um bloqueio para não enviar em dobro.

## ADR-019: Vínculo entre conta de usuário e veterinário

**Status:** Aceita. Complemento.

**Contexto.** O REQ 10 pede que o veterinário registre o atendimento. A Etapa 1 tinha "usuário com
perfil Veterinário" (identidade) e "veterinário" (cadastro), sem ligação entre os dois. Sem isso, não dá
para saber quem está atendendo nem impedir que um veterinário registre a consulta de outro.

**Decisão.** O cadastro do veterinário ganha o campo opcional `usuario_id` (único), preenchido pelo
administrador na tela de Veterinários. O módulo clínico consulta `CadastroPort.veterinario_do_usuario()`
e só aceita registros do veterinário responsável pela consulta. O cadastro guarda apenas o número da
conta, sem depender do módulo de identidade.

**Consequências.** Positivas: autoria clínica garantida; o veterinário vê "minha agenda" ao entrar.
Negativas: um passo a mais no cadastro (sem vínculo, o sistema avisa que a conta não está ligada a um
veterinário).

## ADR-020: Dashboard síncrono, com período máximo de 1 ano

**Status:** Aceita. Desvio parcial da ADR-009 ("relatórios isolados e assíncronos").

**Contexto.** A ADR-009 previa consultas gerenciais isoladas e assíncronas para não competirem com o
atendimento. Medições: dashboard de 30 dias em 6,7 ms; de 1 ano em 63 ms.

**Decisão.** O dashboard é uma consulta síncrona, somente leitura, executada fora da thread do
servidor web, com período limitado a 1 ano.

**Alternativas.** Geração assíncrona com fila e aviso de "relatório pronto" (complexidade sem ganho
no volume da clínica).

**Consequências.** Positivas: resposta imediata e implementação simples. Negativas: com muitos anos de
dados ou várias unidades, as consultas longas (e os relatórios do REQ 17, quando forem feitos) devem ser assíncronas ou ir para uma réplica de
leitura, como já previa a ADR-009.

## ADR-021: Atendimento e prontuário no mesmo pacote, com versões imutáveis

**Status:** Aceita. Refinamento dos componentes Atendimento Clínico e Prontuário.

**Contexto.** A Etapa 1 desenhou Atendimento Clínico e Prontuário como componentes separados, mas
no mesmo pacote `clinico`, com o prontuário "só com acréscimos" (ADR-004).

**Decisão.**
- O atendimento (cabeçalho: consulta, animal, veterinário, data) e suas versões ficam em tabelas
  próprias. Uma correção cria a versão N+1, com motivo obrigatório; a versão 1 nunca muda.
- A prescrição faz parte da versão: corrigir uma receita também gera nova versão.
- O prontuário é a visão do animal sobre atendimentos e vacinas: só o veterinário lê, e cada leitura
  gera o evento `ProntuarioAcessado` para a auditoria.
- Gatilhos no banco impedem UPDATE e DELETE em atendimentos, versões, vacinas, pagamentos e estornos.
- Registrar o atendimento e marcar a consulta como REALIZADA acontecem na mesma transação.

**Consequências.** Positivas: histórico clínico preservado inclusive contra erro de programação;
auditoria de acesso. Negativas: o banco cresce a cada correção (pouco, em texto).

## ADR-022: Cache da agenda continua desnecessário após o REQ 09

**Status:** Aceita. Reavalia a ADR-014, que pedia medir de novo após as visões por semana e profissional.

**Contexto.** Com um ano de dados, a agenda da semana de todos os veterinários responde em 1,3 ms (p95)
e o prontuário de um animal com 32 atendimentos em 0,9 ms. A meta da Etapa 1 é 2 s.

**Decisão.** Manter sem cache, com índices e paginação. Reavaliar se a clínica passar a ter várias
unidades.

**Consequências.** Sem risco de mostrar agenda desatualizada; o cache pode entrar depois como
adaptador, sem mudar o domínio.

---

## Requisitos não implementados nesta etapa

| REQ | Requisito | Prioridade | Motivo |
|---|---|---|---|
| 03 | Recuperar Senha | Média | Enquanto não há envio real de e-mail (ADR-016), o administrador redefine a senha do usuário na tela de Usuários (REQ 01). |
| 17 | Gerar Relatórios Gerenciais | Média | O dashboard financeiro (REQ 15) já atende o acompanhamento do período; os relatórios com exportação ficam para uma próxima versão. |

Os dois ficaram de fora por terem prioridade Média e por não serem pré-requisito de nenhum outro
requisito. A arquitetura já prevê onde eles entram, sem mudar o que existe: o REQ 03 no módulo
Identidade e Acesso, usando a Comunicação para enviar o link; o REQ 17 no módulo Gerencial, lendo as
mesmas interfaces públicas que o dashboard (ADR-017).
