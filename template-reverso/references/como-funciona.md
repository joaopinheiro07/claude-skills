# Como funciona

1. **Blocos.** Cada parágrafo ou tabela do corpo é um bloco. Parágrafos dentro de tabela contam como parte dela. Cabeçalho e rodapé recebem só variáveis.
2. **Alinhamento.** Valores do cadastro e números são mascarados, e os documentos são alinhados um a um por semelhança (corte 0,45). `consolidar` junta a mesma cláusula que caiu em duas colunas, desde que nenhuma ordem observada seja contrariada.
3. **Variáveis.** Cada valor do cadastro é procurado em todos os formatos de `filtros.formatos`. Vira tag se aparece em pelo menos 60% dos documentos da coluna com 2 valores distintos ou mais. No empate, ganha o texto mais longo e depois o nome de campo parecido com o contexto.
4. **Divergências.** Um documento que segue o molde da maioria, mas com outro valor no lugar da tag, vai para o relatório. O template usa o cadastro.
5. **Variantes.** Se uma cláusula tem de 2 a 4 redações e cada uma é explicada por uma regra, vira blocos separados.
6. **Condicionais.** Para cada padrão de presença testa, em ordem: booleano, vazio ou zero, categoria, conjunto de categorias, limite numérico, combinação de duas regras. Combinação e limite saem sempre com confiança baixa, porque com poucos documentos quase sempre alguma acerta por acaso.
7. **Edição manual.** Um único documento fora do padrão, sem regra que o explique, é tratado como edição e fica fora do template.
8. **Numeração.** `Art. N` ou `Cláusula N` digitado que muda entre documentos vira contador.
9. **Conferência.** Todos os documentos são gerados de volta e comparados bloco a bloco. A comparação é de texto, não de formatação.

## Quando o resultado parece estranho

| Sintoma | Causa provável |
|---|---|
| Muitas condicionais sem regra | Tipos de documento misturados, ou falta no cadastro o campo que decide |
| Valor conhecido virou `desconhecida_N` | Formato que `filtros.formatos` não prevê: acrescente o filtro |
| Mesmo trecho duas vezes no template | Redação muito diferente entre documentos: padronize ou confirme como variante |
| Regra absurda com confiança média | Poucos exemplos: peça mais documentos em que a cláusula falte ou apareça |
| Formatação errada em um trecho | Veio de outro documento que não o base; veja os avisos |

## Medir

`python scripts/medir.py` aprende com N documentos fictícios e gera 30 fundos novos por semente. Rode depois de mexer no algoritmo: reconstruir os exemplos é fácil, generalizar é o que conta.
