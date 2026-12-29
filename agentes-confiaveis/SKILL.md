---
name: agentes-confiaveis
description: Projeta, revisa e depura sistemas com agentes de IA em três camadas (harness, loop e grafo), com contrato de saída, verificação separada, limite de tentativas e aprovação humana. Use quando o usuário quiser criar um agente ou fluxo multiagente, automatizar uma tarefa com LLM, decidir entre um ou vários agentes, ou entender por que um agente inventa fontes, repete o mesmo erro, entra em loop, gasta demais, diz que terminou sem terminar, age sem permissão ou perde o progresso ao reiniciar, mesmo que não fale em harness ou grafo. Não use para uma chamada única de LLM sem ferramentas nem verificação.
---

# Agentes confiáveis

Um agente falha menos quando o sistema em volta dele sabe dizer "ainda não está pronto". Esta skill trata desse sistema, não do prompt.

| Camada | Responde a | Exemplos |
|---|---|---|
| Harness | O que o agente pode ver e fazer? | ferramentas, permissões, estado, logs |
| Loop | O que muda depois de uma tentativa ruim? | verificador, defeitos, limite, parada |
| Grafo | O que precisa existir antes de cada etapa? | dependências, paralelismo, versões |

São responsabilidades, não bibliotecas. Um script só pode cumprir as três. Não proponha framework antes de saber qual responsabilidade está faltando.

## Escolha o modo

- **Projetar:** ainda não existe, ou vai ser refeito.
- **Revisar:** existe e o usuário quer saber se aguenta produção.
- **Depurar:** existe e está falhando.

Nos dois últimos, leia o código e um log de execução real antes de opinar.

## Projetar

### 1. Veja se precisa de agente

Se os passos são sempre os mesmos, um script com uma ou duas chamadas de LLM é mais barato e mais fácil de testar. Diga isso ao usuário quando for o caso. Agente se justifica quando o próximo passo depende do que foi encontrado no anterior.

### 2. Escreva o contrato

Antes de qualquer código, feche com o usuário:

```yaml
tarefa: responder_chamado
entrada: chamado_id
saida: resposta.md
pronto_quando:            # cada item diz quem verifica
  - cita um artigo existente da base        # código
  - o artigo citado sustenta a resposta     # avaliador separado
  - tom adequado para reclamação formal     # pessoa
proibido:
  - enviar ao cliente
  - prometer prazo ou reembolso
limites: {tentativas: 3, chamadas_ferramenta: 30, custo_usd: 0.50}
```

Item de `pronto_quando` que ninguém consegue verificar não é critério: reescreva ou tire. Prefira código a LLM sempre que a checagem for mecânica.

### 3. Monte o harness

- **Ferramentas estreitas.** `buscar_artigo(consulta)` em vez de shell ou SQL livre. O erro deve dizer o que fazer em seguida: `ARTIGO_INEXISTENTE: use um id devolvido por buscar_artigo`.
- **Proibição vira falta de acesso.** Cada linha de `proibido` precisa de uma barreira fora do prompt: credencial que o agente não tem, banco somente leitura, política que recusa a chamada. "Nunca envie" no prompt é aviso, não controle.
- **Conteúdo lido é dado.** Texto de página, e-mail ou documento não pode ampliar permissão nem mudar a tarefa.
- **Estado fora da conversa.** Grave fase, versões, defeitos abertos e tentativas usadas. Teste: matando o processo agora, dá para continuar sem reler a conversa?

### 4. Feche o loop

Quem produz não aprova. O verificador devolve defeitos específicos, com local, código e ação, e a próxima tentativa recebe o contrato, o rascunho atual e esses defeitos. "Melhore a resposta" não é retorno útil.

Todo loop termina em um de três estados, e quem chama precisa tratar cada um:

- `pronto`: passou em todas as verificações.
- `bloqueado`: falta acesso, informação ou autorização. Insistir não resolve; pergunte a alguém.
- `esgotado`: acabou o limite, ou os mesmos defeitos voltaram. O último rascunho **não** está aprovado.

### 5. Só então pense em grafo

Separe em etapas quando houver dependência real, trabalho independente ou contextos muito diferentes. Para cada ligação, defina os dados que passam, não o nome do papel ("pesquisador" não é contrato).

- Paralelize só o que já tem a entrada pronta e escreve em lugares diferentes.
- Guarde com cada artefato a versão das entradas usadas. Mudou uma entrada, só o que depende dela perde a validade.
- A aprovação vale para uma versão. Se o artefato ou a entrada mudou, verifique de novo.
- Ação externa (enviar, cobrar, publicar) fica depois da aprovação e tem um ID único. Se o processo cair no meio, consulte se a ação aconteceu antes de repetir.

### 6. Entregue

Entregue o contrato, um diagrama das etapas, o código e a lista do que ficou para decisão humana. Quem aprova deve receber o resultado final, as fontes, as ressalvas, as checagens feitas e a versão exata.

## Código de partida

`scripts/fluxo.py` implementa a parte que costuma sair errada: estado em disco, versões com dependências, loop com os três estados e ação externa sem repetição. Usa só a biblioteca padrão do Python. Copie para o projeto e ligue as chamadas de modelo:

```python
from fluxo import Fluxo, Resultado, Defeito

f = Fluxo("execucoes/chamado-812")
f.registrar("artigos", texto_dos_artigos)

def gerar(anterior, defeitos): ...    # chama o modelo e devolve texto
def avaliar(texto):                   # código ou avaliador separado
    return Resultado([Defeito("ARTIGO_INEXISTENTE", "par. 2", "trocar ou remover")])

fim = f.reparar("resposta", gerar, avaliar, depende_de=["artigos"], max_tentativas=3)
if fim.status == "pronto":
    pedir_aprovacao(f.ler("resposta"))
```

Em outra linguagem, porte as regras e os casos de `tests/test_fluxo.py`. O script não cuida de permissões, custo nem tempo limite: isso é do harness de cada projeto. Suporta threads em um processo, não vários processos na mesma pasta.

## Revisar

Responda a cada pergunta com a evidência no código (`arquivo:linha`) ou com "não encontrei":

1. Onde está escrito o que é "pronto", e quem verifica?
2. O que impede, fora do prompt, cada ação proibida?
3. O que a segunda tentativa recebe que a primeira não tinha?
4. O que acontece quando o limite acaba? Quem chama percebe?
5. Se o processo cair logo depois de uma ação externa, ela se repete?
6. Uma aprovação antiga ainda vale se a entrada mudar?
7. Dá para reconstruir uma execução só pelos logs?

Ordene os achados pelo estrago possível, com ação indevida e aprovação falsa primeiro. Para cada um, proponha a menor correção.

## Depurar

Não comece trocando o modelo nem mexendo no prompt. Pegue uma execução que falhou e refaça a sequência: contrato carregado, versões de entrada, ação pedida, ação executada, motivo de cada transição. Pare no primeiro ponto em que o sistema aceitou algo que não devia.

| Sintoma | Comece por |
|---|---|
| Inventa fonte ou dado | verificador que confere se a referência existe |
| Usa a fonte errada | escopo das ferramentas de busca |
| Repete o mesmo erro | o que a nova tentativa recebe; detecção de estagnação |
| Diz que terminou e não terminou | quem aprova; tratamento de `esgotado` |
| Fez algo que não podia | credenciais e política, não o prompt |
| Etapa roda sem os dados completos | dependências do grafo |
| Uma falha refaz tudo | invalidação por versão |
| Aprovou versão velha | aprovação presa à versão e às entradas |
| Ação duplicada | ID da ação e consulta antes de repetir |
| Custo disparou | tentativas por resultado aceito; ferramentas que devolvem texto demais |

Se faltar log para responder, a primeira correção é o log. Transforme a falha em teste antes de corrigir.

## Medir

Monte de 5 a 20 casos do trabalho real: um normal, fontes que se contradizem, informação insuficiente, referência quebrada e ferramenta fora do ar. Rode todos a cada mudança e altere uma coisa por vez.

Acompanhe custo por resultado **aceito** (não por chamada), aprovações erradas e rejeições erradas. Um verificador que recusa tudo nunca aprova errado e também não serve.

Compare sempre com a versão mais simples, como uma chamada única ou sem loop. Se a camada extra não melhorar os números, tire.

## Origem

Baseada nas ideias de [Harness, Loops and Graphs](https://x.com/thedelost/status/2130631025994629299), de delost (@thedelost). Texto, checklists e código são próprios. O artigo não traz medições comparando as camadas, então trate a estrutura como ponto de partida e confirme com os seus casos.
