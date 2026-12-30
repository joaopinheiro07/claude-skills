# claude-skills

Skills para o Claude.

## template-reverso

Recebe vários documentos Word prontos e o cadastro de cada um, e descobre o template: variáveis, cláusulas condicionais e a regra de cada uma. Também aponta documento que diverge do cadastro e trecho editado à mão. Roda local.

```bash
cd template-reverso
pip install -r requirements.txt
python scripts/gerar_exemplo.py exemplo/
python scripts/descobrir.py exemplo/documentos --dados exemplo/dados.json --saida exemplo/saida
```

Resultado com regulamentos **fictícios**: aprende com N documentos e gera 30 fundos nunca vistos, em 8 rodadas.

| Documentos usados | Blocos certos | Documentos 100% iguais | Pior rodada |
|---|---|---|---|
| 5 | 90,2% | 38% | 17% |
| 10 | 99,8% | 98% | 90% |
| 20 | 100% | 100% | 100% |
| 40 | 100% | 100% | 100% |

Documento real é mais bagunçado, então espere menos que isso. Para reproduzir: `python scripts/medir.py`. Testes: `pytest tests`.

### Instalar no Claude Code

```bash
cp -r template-reverso ~/.claude/skills/
```

Os limites conhecidos estão no fim do [SKILL.md](template-reverso/SKILL.md).


## agentes-confiaveis

Ajuda a projetar, revisar e depurar agentes de IA em três camadas: harness (o que o agente pode fazer), loop (o que muda entre tentativas) e grafo (o que depende do quê). Traz um roteiro para cada modo e o `fluxo.py`, um código de partida em Python, sem dependências, com estado em disco, versões, limite de tentativas e ação externa sem repetição.

```bash
cp -r agentes-confiaveis ~/.claude/skills/
```

Testes: `pytest agentes-confiaveis/tests`. Baseada nas ideias de [Harness, Loops and Graphs](https://x.com/thedelost/status/2130631025994629299), de delost, com texto e código próprios.

## validador-campos-opensearch

Evita criar campos repetidos ou demais no OpenSearch. Um hook para Claude Code e Copilot confere, no fim de cada turno do agente, os nomes novos contra um catálogo (CSV, JSON ou `_mapping`) e o limite de campos do índice. O mesmo script consulta nomes e roda no CI. Usa só Python e git.

```bash
cp -r validador-campos-opensearch ~/.claude/skills/
```

Depois peça ao agente para instalar o validador no projeto, ou siga o [LEIA-ME.md](validador-campos-opensearch/LEIA-ME.md). Testes: `pytest validador-campos-opensearch/tests`.
