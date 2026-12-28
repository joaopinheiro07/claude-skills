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
