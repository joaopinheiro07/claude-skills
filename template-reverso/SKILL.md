---
name: template-reverso
description: Descobre sozinho o template por trás de um conjunto de documentos Word prontos e gera um .docx com tags Jinja (docxtpl), em vez de alguém escrever as tags à mão. Compara os documentos, cruza com os dados cadastrais e acha variáveis, cláusulas condicionais, edições manuais e divergências entre documento e cadastro. Use sempre que o usuário tiver vários .docx parecidos (regulamentos, contratos, propostas, procurações, laudos) e quiser virar template, automatizar a geração, descobrir quais campos mudam ou quando uma cláusula aparece, fazer engenharia reversa de modelo ou auditar documentos contra um banco de dados, mesmo que não fale em Jinja ou template.
---

# Template reverso

Vários documentos prontos entram; sai um `template.docx` com Jinja e a lista do que uma pessoa precisa confirmar.

O script faz o trabalho determinístico: alinhar, achar valores, testar regras e gerar tudo de volta para conferir. Seu papel é o que ele não consegue fazer: preparar os dados, fazer boas perguntas e levar as respostas para o template. Não escreva as tags você mesmo, porque o valor da ferramenta está em cada tag ter evidência nos documentos.

## Passo a passo

### 1. Reunir a entrada

- **Documentos:** uma pasta com `.docx` do mesmo tipo. O mínimo técnico é 3, mas abaixo de 10 as regras são palpites; com 20 ou mais o resultado fica confiável. Se houver tipos misturados, separe antes, porque a mistura gera condicionais falsas.
- **Cadastro:** um registro por documento, em JSON (`{"arquivo.docx": {"campo": valor}}`) ou CSV com a coluna `arquivo`. Datas em ISO, percentual como número (`2.0` ou `0.02`), CNPJ como texto. Aceita campos aninhados.

Sem cadastro o script roda, mas só mostra o que varia: não dá nome às variáveis nem infere regras. Vale pedir o cadastro antes.

Os documentos podem ser confidenciais. O script roda local e não envia nada; não mande trechos para serviços externos, e não grave os documentos nem a pasta de saída em repositório.

### 2. Rodar

```bash
pip install -r requirements.txt
python scripts/descobrir.py DOCS/ --dados dados.json --saida saida/
```

Saem `template.docx`, `relatorio.md` e `relatorio.json`. Para demonstrar sem dados reais: `python scripts/gerar_exemplo.py exemplo/`.

### 3. Ler o relatório

Comece pela **reconstrução**: o script gera cada documento de volta e compara com o original. As diferenças estão em `reconstrucao.*.diferencas`, no JSON. Toda diferença deve ter explicação em outra seção (divergência ou edição manual). Se não tiver, é defeito do template: investigue antes de entregar. Um campo `erro` quer dizer que o template não renderiza.

Reconstrução alta não prova que as regras estão certas. Duas regras podem explicar os mesmos exemplos e divergir no próximo documento, e é por isso que existe o passo 4.

### 4. Perguntar em português, não em Jinja

Quem confirma é da área de negócio. Transforme cada item em uma pergunta curta com a evidência, começando pelo que tem mais consequência:

| No relatório | Pergunta |
|---|---|
| Condicional com alternativas | "A cláusula de performance apareceu em 7 de 20. É porque o fundo tem taxa de performance, ou porque é fechado? Nos exemplos as duas explicações servem." |
| Condicional `sem regra` | "Esta cláusula só está nos documentos X e Y. O que eles têm em comum?" |
| Confiança `baixa` | Diga que é palpite e peça a regra. |
| Exceções | "Pela regra, o documento X deveria ter esta cláusula e não tem. É erro nele ou a regra é outra?" |
| Texto fixo que bate com o cadastro | "Todos usam CDI. Isso muda por fundo ou é sempre CDI?" |
| Varia e o cadastro não explica | "O nome do auditor muda e não está no cadastro. De onde ele vem?" |
| Ordem não comprovada | "Estas duas cláusulas nunca aparecem juntas. Qual vem primeiro?" |

Confiança `alta` pode ser confirmada em bloco. Agrupe as perguntas em uma rodada, em vez de uma por vez.

**Divergências** não são dúvida sobre o template: são documentos que dizem uma coisa e o cadastro outra. Mostre-as em destaque, porque podem ser erro em documento já publicado. Não decida qual lado está certo.

### 5. Aplicar as respostas

Grave `decisoes.json` e rode de novo com `--decisoes decisoes.json`:

```json
{
  "condicoes": {"C3": "tem_performance and publico == \"profissional\""},
  "variaveis": {"desconhecida_1": "auditor"},
  "confirmar_variaveis": ["benchmark"]
}
```

Os IDs `C1`, `C2`... valem para o mesmo conjunto de documentos. Se incluir ou tirar documentos, ou mudar `confirmar_variaveis`, confira os IDs no novo relatório antes de reaproveitar `condicoes`.

### 6. Entregar

Entregue o template e um resumo com: quantos documentos foram usados, a reconstrução, as regras confirmadas e as não confirmadas, e as divergências. Diga claramente o que ainda é palpite.

O template usa filtros próprios (`pct`, `moeda`, `data_extenso`...). O motor que for usá-lo precisa registrá-los:

```python
from docxtpl import DocxTemplate
from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment
from filtros import registrar

t = DocxTemplate("template.docx")
t.render(dados, registrar(SandboxedEnvironment(undefined=StrictUndefined)), autoescape=True)
t.save("documento.docx")
```

`StrictUndefined` faz variável ausente dar erro, em vez de sair em branco no documento.

## Limites

Leia `references/como-funciona.md` quando um resultado parecer estranho ou quando for mexer no script. Em resumo, ainda não trata: listas de tamanho variável (viram condicionais ou trechos sem explicação, e exigem `{% for %}` à mão), linhas de tabela que aparecem só às vezes, numeração `5.3.1` digitada, referências cruzadas ("conforme Art. 12") e valores por extenso com centavos ou percentual.
