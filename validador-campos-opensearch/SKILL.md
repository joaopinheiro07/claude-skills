---
name: validador-campos-opensearch
description: Evita criar campos repetidos ou demais no OpenSearch. Instala num repositório um hook para Claude Code e Copilot que confere cada alteração contra um catálogo de campos (CSV, JSON ou _mapping) e o limite total_fields, e consulta nomes antes de criar. Use quando o usuário for criar ou renomear campo de índice, mexer em mapping ou em log estruturado enviado ao OpenSearch, receber "Limit of total fields has been exceeded", ou quiser padronizar nomes de campos, mesmo que não fale em hook.
---

# Validador de campos do OpenSearch

O script compara e conta; não confira o catálogo lendo a lista por conta própria. Detalhes de configuração estão no [LEIA-ME.md](LEIA-ME.md).

## Se o projeto já tem o validador

Existe `.claude/hooks/validar_campos.py` na raiz. Antes de criar um campo, consulte:

```bash
python3 .claude/hooks/validar_campos.py nome_do_campo outro_campo
```

- **Está no catálogo:** use exatamente esse nome.
- **Há parecido:** veja se o significado é o mesmo. Se for, use o existente. Na dúvida, pergunte.
- **Não há nada parecido:** pare e peça aprovação à pessoa, com o nome, o motivo e o uso do limite que o script mostrou.

Só altere catálogo, configuração ou limite quando a pessoa pedir.

## Se ainda não tem: instalar

1. Confirme que os nomes a controlar são campos. Para nomes de índice, este validador não serve, porque o limite é outro.
2. Copie `.claude/hooks/` desta pasta para a raiz do projeto. Junte o bloco `Stop` do `.claude/settings.json` ao que já existir, sem apagar nada.
3. Peça o catálogo real e aponte `catalogo` para ele. Prefira a resposta de `GET indice/_mapping`. O `opensearch/campos.csv` daqui é só exemplo.
4. Confirme o `limite` com o `index.mapping.total_fields.limit` do índice.
5. Veja como o projeto declara os campos e preencha `mappings` e `codigo`. Com `codigo` vazio, só arquivos de mapping são conferidos.
6. Teste: consulte um nome existente e um inventado, depois ponha um campo inventado num arquivo coberto, rode o script sem argumentos, veja se ele acusa e desfaça.

Diga ao usuário o que ficou de fora: o hook orienta o agente, mas só o CI garante, e nomes montados em tempo de execução não são vistos.
