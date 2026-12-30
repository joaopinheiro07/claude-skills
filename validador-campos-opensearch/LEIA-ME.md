# Validador de campos do OpenSearch

No fim de cada turno do agente, o hook compara o que mudou no git com o catálogo de campos. Se aparecer um nome fora do catálogo, ou se o total passar do limite, o agente recebe o problema e precisa corrigir ou pedir aprovação.

## Instalar

1. Copie `.claude/` e `opensearch/` para a raiz do repositório. Se já existir um `.claude/settings.json`, junte o bloco `Stop` ao que está lá, sem substituir o arquivo.
2. Troque `opensearch/campos.csv` pelo catálogo real.
3. Ajuste `.claude/hooks/validar_campos.json`.
4. Confira: `python3 .claude/hooks/validar_campos.py customerId`. Com o catálogo de exemplo, ele sugere `cliente_id`.

Precisa de Python 3.8+ e git. No Windows, se `python3` não existir, troque por `python` no `settings.json`.

O Claude Code lê o `.claude/settings.json`. O Copilot CLI e o VS Code (sessão Copilot) também leem. O agente do Copilot que roda no GitHub usa `.github/hooks/*.json`, que não está neste pacote.

## Catálogo

O mais confiável é a resposta do próprio OpenSearch, porque traz objetos e subcampos, que também contam no limite:

```bash
curl -s "$OPENSEARCH_URL/meu-indice/_mapping" > opensearch/catalogo.json
```

Depois aponte `catalogo` para esse arquivo. Também aceita CSV com a coluna `campo`, `nome`, `name` ou `field` (e, se quiser, `tipo` e `indice`) ou uma lista JSON. Se a lista não trouxer os `.keyword`, a contagem fica abaixo da real.

## Configuração

| Chave | Para que serve |
|---|---|
| `catalogo` | caminho do CSV ou JSON |
| `indice` | filtro por índice, como `pedidos-*`; vale o índice mais cheio |
| `limite` | o `index.mapping.total_fields.limit` do índice |
| `alerta_percentual` | a partir de quanto avisar que está perto |
| `custo_campo_novo` | quanto conta um campo vindo do código; 2 supõe texto dinâmico (`text` + `.keyword`) |
| `mappings` | arquivos JSON de mapping |
| `codigo` | regras para achar nomes no código |
| `sinonimos` | palavras tratadas como iguais ao sugerir nomes |
| `base` | opcional; branch de comparação (padrão: a principal do `origin`) |

**`codigo` vem vazio: sem preencher, só arquivos de mapping são conferidos.** Cada regra tem uma regex com um grupo, que captura o nome:

```json
"codigo": [
  {"arquivos": "src/Documentos/**/*.cs", "regex": "JsonPropertyName\\(\"([^\"]+)\"\\)"},
  {"arquivos": ["logs/**/*.py"], "regex": "log_campo\\(\"([^\"]+)\""}
]
```

A regex vê o nome como está escrito, sem o objeto pai. Se o campo for aninhado, `cep` não casa com `cliente.cep`.

## Aprovar um campo novo

Uma pessoa inclui o nome no catálogo, e a mudança aparece no diff do PR. O hook pede ao agente que não faça isso sozinho, mas não impede: revise alterações no catálogo.

## Limites

- Cada problema barra uma vez por sessão; depois vira aviso, para o agente poder parar e perguntar.
- Para garantir de verdade, rode também no CI, com o histórico completo do git: `python3 .claude/hooks/validar_campos.py --base origin/main` (sai com 1 se houver problema).
- Não vê nomes montados em tempo de execução. Para esses, use `dynamic: strict` ou `flat_object` no índice.
