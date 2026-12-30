#!/usr/bin/env python3
"""Barra nomes de campo que não estão no catálogo do OpenSearch.

    validar_campos.py                  confere as alterações do git
    validar_campos.py --base REF       compara com REF (útil no CI)
    validar_campos.py customerId ...   consulta nomes antes de criar
    validar_campos.py --hook           modo hook (evento Stop, Claude e Copilot)

Saída: 0 tudo certo, 1 há problema, 2 erro de configuração.
Só biblioteca padrão, Python 3.8+.
"""
import argparse
import csv
import difflib
import fnmatch
import io
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

CONFIG = Path(__file__).with_suffix(".json")
COLUNAS_NOME = ("campo", "nome", "name", "field")
COLUNAS_TIPO = ("tipo", "type")
COLUNAS_INDICE = ("indice", "índice", "index")


class Erro(Exception):
    pass


# --- git -----------------------------------------------------------------

def git(raiz, *args, obrigatorio=True):
    r = subprocess.run(["git", *args], cwd=raiz, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode:
        if obrigatorio:
            raise Erro(f"git {args[0]}: {r.stderr.decode('utf-8', 'replace').strip()}")
        return None
    return r.stdout.decode("utf-8", "replace")


def achar_base(raiz, pedida):
    if pedida:
        return git(raiz, "merge-base", pedida, "HEAD").strip()
    # Compara com a branch principal, para um commit no meio do turno não esconder nada.
    for ref in ("origin/HEAD", "origin/main", "origin/master"):
        base = git(raiz, "merge-base", ref, "HEAD", obrigatorio=False)
        if base:
            return base.strip()
    head = git(raiz, "rev-parse", "--verify", "HEAD", obrigatorio=False)
    return head.strip() if head else None


def arquivos_alterados(raiz, base):
    if base:
        saida = git(raiz, "diff", "--name-only", "--no-renames", "-z", base, "--")
    else:
        saida = git(raiz, "ls-files", "-z")
    saida += git(raiz, "ls-files", "--others", "--exclude-standard", "-z")
    return sorted({a for a in saida.split("\0") if a and (raiz / a).is_file()})


def combina(caminho, padroes):
    return any(fnmatch.fnmatchcase(caminho, p.replace("**/", "*")) for p in padroes)


# --- leitura de nomes ----------------------------------------------------

def achar_mappings(doc, indice=""):
    """Aceita mapping puro, corpo de PUT, template e resposta de GET _mapping."""
    if not isinstance(doc, dict):
        return
    if isinstance(doc.get("mappings"), dict):
        yield indice, doc["mappings"]
    elif isinstance(doc.get("properties"), dict):
        yield indice, doc
    else:
        for chave, valor in doc.items():
            yield from achar_mappings(valor, chave)


def ler_properties(no, prefixo=""):
    """Gera (caminho, tipo). Multi-field sai com tipo 'multi:<tipo>'."""
    for nome, corpo in (no.get("properties") or {}).items():
        if not isinstance(corpo, dict):
            continue
        caminho = prefixo + nome
        yield caminho, corpo.get("type", "object")
        yield from ler_properties(corpo, caminho + ".")
        for sub, corpo_sub in (corpo.get("fields") or {}).items():
            yield f"{caminho}.{sub}", "multi:" + corpo_sub.get("type", "")


def prefixos(nome):
    """cliente.endereco.cep -> cliente, cliente.endereco (cada nível conta no limite)."""
    partes = nome.split(".")
    return [".".join(partes[:i]) for i in range(1, len(partes))]


class Catalogo:
    def __init__(self, texto, extensao, filtro_indice):
        self.tipos = {}
        self.por_indice = {}
        linhas = self._csv(texto) if extensao == ".csv" else self._json(texto)
        for indice, nome, tipo in linhas:
            nome = nome.strip()
            if not nome or (indice and not fnmatch.fnmatchcase(indice, filtro_indice)):
                continue
            grupo = self.por_indice.setdefault(indice, set())
            for p in prefixos(nome):
                self.tipos.setdefault(p, "object")
                grupo.add(p)
            grupo.add(nome)
            if tipo or nome not in self.tipos:
                self.tipos[nome] = tipo
        if not self.tipos:
            raise Erro("o catálogo não tem nenhum campo (confira o arquivo e o filtro 'indice')")

    @staticmethod
    def _csv(texto):
        cabecalho = texto.split("\n", 1)[0]
        separador = ";" if cabecalho.count(";") > cabecalho.count(",") else ","
        linhas = [l for l in csv.reader(io.StringIO(texto), delimiter=separador) if any(l)]
        if not linhas:
            return
        colunas = [c.strip().lower() for c in linhas[0]]

        def posicao(opcoes):
            return next((i for i, c in enumerate(colunas) if c in opcoes), None)

        nome, tipo, indice = map(posicao, (COLUNAS_NOME, COLUNAS_TIPO, COLUNAS_INDICE))
        if nome is None:
            if len(colunas) > 1:
                raise Erro(f"CSV sem coluna de nome; use uma destas: {', '.join(COLUNAS_NOME)}")
            nome, corpo = 0, linhas
        else:
            corpo = linhas[1:]

        def pega(linha, i):
            return linha[i].strip() if i is not None and i < len(linha) else ""

        for l in corpo:
            yield pega(l, indice), pega(l, nome), pega(l, tipo)

    @staticmethod
    def _json(texto):
        doc = json.loads(texto)
        if isinstance(doc, dict) and isinstance(doc.get("campos"), list):
            doc = doc["campos"]
        if isinstance(doc, list):
            for item in doc:
                if isinstance(item, str):
                    yield "", item, ""
                    continue
                if not isinstance(item, dict):
                    raise Erro("a lista do catálogo deve ter textos ou objetos")

                def pega(opcoes):
                    return str(next((item[c] for c in opcoes if item.get(c)), ""))

                nome = pega(COLUNAS_NOME)
                if not nome:
                    raise Erro(f"item do catálogo sem nome: {item}")
                yield pega(COLUNAS_INDICE), nome, pega(COLUNAS_TIPO)
            return
        for indice, mapping in achar_mappings(doc):
            for nome, tipo in ler_properties(mapping):
                yield indice, nome, tipo

    def conhece(self, nome):
        # Dentro de flat_object, chave nova não cria campo.
        return nome in self.tipos or any(
            self.tipos.get(p) == "flat_object" for p in prefixos(nome)
        )

    def maior_indice(self):
        return max(((len(c), i) for i, c in self.por_indice.items()), default=(0, ""))


# --- nomes parecidos -----------------------------------------------------

def normalizar(nome, sinonimos):
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    separado = re.sub(r"([a-z0-9])([A-Z])|([A-Z])([A-Z][a-z])", r"\1\3 \2\4", sem_acento)
    palavras = re.findall(r"[a-z0-9]+", separado.lower())
    return tuple(sorted(sinonimos.get(p, p) for p in palavras))


def parecidos(nome, catalogo, sinonimos):
    alvo = normalizar(nome, sinonimos)
    notas = []
    for outro, tipo in catalogo.tipos.items():
        if tipo.startswith("multi:"):
            continue
        chave = normalizar(outro, sinonimos)
        if "".join(chave) == "".join(alvo):
            nota = 1.0
        else:
            nota = difflib.SequenceMatcher(None, " ".join(alvo), " ".join(chave)).ratio()
        if nota >= 0.8:
            notas.append((-nota, outro))
    return [n for _, n in sorted(notas)[:3]]


# --- conferência ---------------------------------------------------------

def carregar_config():
    try:
        c = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise Erro(f"não consegui ler {CONFIG.name}: {e}")
    if not c.get("mappings") and not c.get("codigo"):
        raise Erro(f"{CONFIG.name} não diz onde procurar: preencha 'mappings' ou 'codigo'")
    try:
        for regra in c.get("codigo", []):
            if re.compile(regra["regex"]).groups != 1:
                raise Erro(f"a regex deve ter exatamente um grupo: {regra['regex']}")
            regra["arquivos"]
    except (re.error, KeyError, TypeError) as e:
        raise Erro(f"regra inválida em 'codigo': {e!r}")
    return c


def carregar_catalogo(raiz, config):
    caminho = raiz / config["catalogo"]
    try:
        texto = caminho.read_text(encoding="utf-8-sig")
        return Catalogo(texto, caminho.suffix.lower(), config.get("indice", "*"))
    except (OSError, ValueError) as e:
        raise Erro(f"não consegui ler o catálogo {config['catalogo']}: {e}")


def extrair(caminho, texto, config):
    """Devolve {nome: tipo}. Tipo None: veio do código, não dá para saber."""
    nomes = {}
    for regra in config.get("codigo", []):
        padroes = regra["arquivos"]
        if combina(caminho, [padroes] if isinstance(padroes, str) else padroes):
            nomes.update((n, None) for n in re.findall(regra["regex"], texto, re.M) if n)
    if combina(caminho, config.get("mappings", [])):
        for _, mapping in achar_mappings(json.loads(texto)):
            nomes.update(ler_properties(mapping))
    return nomes


def nomes_novos(raiz, base, config):
    """{nome: (tipo, arquivo)} do que existe agora e não existia na base."""
    novos = {}
    for caminho in arquivos_alterados(raiz, base):
        if caminho == config["catalogo"]:
            continue
        texto = (raiz / caminho).read_text(encoding="utf-8-sig", errors="replace")
        try:
            agora = extrair(caminho, texto, config)
        except ValueError as e:
            raise Erro(f"{caminho} não é um JSON válido: {e}")
        if not agora:
            continue
        antigo = git(raiz, "show", f"{base}:{caminho}", obrigatorio=False) if base else None
        try:
            antes = extrair(caminho, (antigo or "").lstrip("\ufeff"), config) if antigo else {}
        except ValueError:
            antes = {}
        for nome, tipo in agora.items():
            if nome not in antes:
                novos.setdefault(nome, (tipo, caminho))
    return novos


def conferir(novos, catalogo, config):
    """Devolve (problemas {chave: texto}, resumo)."""
    grupos = config.get("sinonimos", [])
    sinonimos = {p.lower(): g[0].lower() for g in grupos for p in g}
    fora = {n: v for n, v in novos.items() if not catalogo.conhece(n)}

    custo, contados = 0, set()
    for nome, (tipo, _) in fora.items():
        for p in prefixos(nome):
            if p not in fora and p not in contados and not catalogo.conhece(p):
                contados.add(p)
                custo += 1
        custo += config.get("custo_campo_novo", 2) if tipo is None else 1

    problemas = {}
    for nome, (tipo, arquivo) in sorted(fora.items()):
        if tipo == "object" and any(o.startswith(nome + ".") for o in fora):
            continue
        if tipo and tipo.startswith("multi:") and nome.rpartition(".")[0] in fora:
            continue
        opcoes = parecidos(nome, catalogo, sinonimos)
        texto = f"'{nome}'" + (f" ({arquivo})" if arquivo else "") + " não está no catálogo."
        if opcoes:
            texto += " Parecidos que já existem: " + ", ".join(opcoes) + "."
        problemas[nome] = texto

    usados, indice = catalogo.maior_indice()
    limite = config.get("limite", 1000)
    total = usados + custo
    onde = f" no índice {indice}" if indice else ""
    resumo = f"Uso{onde}: {usados} de {limite}"
    resumo += f", iria para cerca de {total}." if custo else "."
    if total > limite:
        problemas["#limite"] = f"Passa do limite de campos. {resumo}"
    elif total >= limite * config.get("alerta_percentual", 90) / 100:
        resumo += " ATENÇÃO: perto do limite."
    return problemas, resumo


# --- hook ----------------------------------------------------------------

def responder(**campos):
    print(json.dumps(campos))  # ASCII puro: não depende da codificação do terminal


def rodar_hook():
    entrada = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    raiz = None
    try:
        raiz = achar_raiz(entrada.get("cwd"))
        config = carregar_config()
        catalogo = carregar_catalogo(raiz, config)
        problemas, resumo = conferir(
            nomes_novos(raiz, achar_base(raiz, config.get("base")), config), catalogo, config
        )
    except Erro as e:
        problemas, resumo = {f"#erro {e}": f"A validação não rodou: {e}"}, ""
    if not problemas:
        return

    texto = "\n".join(f"- {t}" for t in problemas.values()) + (f"\n{resumo}" if resumo else "")
    # Cada problema barra uma vez por sessão. Depois vira aviso, para o agente
    # poder parar e perguntar em vez de ficar preso.
    sessao = entrada.get("session_id", "")
    memoria, vistos = None, set()
    if raiz:
        memoria = raiz / git(raiz, "rev-parse", "--git-path", "validar-campos.json").strip()
        try:
            salvo = json.loads(memoria.read_text(encoding="utf-8"))
            vistos = set(salvo["vistos"]) if salvo["sessao"] == sessao else set()
        except (OSError, ValueError, KeyError):
            pass
    barrar = bool(set(problemas) - vistos)
    if memoria is None:
        barrar = not entrada.get("stop_hook_active")
    elif barrar:
        try:
            memoria.write_text(
                json.dumps({"sessao": sessao, "vistos": sorted(vistos | set(problemas))}),
                encoding="utf-8",
            )
        except OSError:
            barrar = not entrada.get("stop_hook_active")
    if not barrar:
        responder(systemMessage=f"Campos do OpenSearch ainda pendentes:\n{texto}")
        return
    if any(chave.startswith("#erro") for chave in problemas):
        responder(decision="block", reason=(
            f"Validação de campos do OpenSearch:\n{texto}\n\n"
            "Se foi a sua alteração que causou isso, corrija. Se não, avise a pessoa: até "
            "resolver, nenhum campo novo está sendo conferido."
        ))
        return
    responder(decision="block", reason=(
        f"Validação de campos do OpenSearch:\n{texto}\n\n"
        "Troque por um campo existente se o significado for o mesmo. Se for mesmo um dado novo, "
        "pare e peça aprovação à pessoa, dizendo o nome e o motivo. Não altere o catálogo, a "
        "configuração nem o limite por conta própria."
    ))


def achar_raiz(pasta=None):
    return Path(git(pasta or ".", "rev-parse", "--show-toplevel").strip())


def main():
    ap = argparse.ArgumentParser(description="Confere campos contra o catálogo do OpenSearch.")
    ap.add_argument("nomes", nargs="*", help="nomes para consultar")
    ap.add_argument("--base", help="ref do git para comparar")
    ap.add_argument("--hook", action="store_true", help="lê o evento do agente pela entrada padrão")
    args = ap.parse_args()
    if args.hook:
        rodar_hook()
        return 0
    for fluxo in (sys.stdout, sys.stderr):
        fluxo.reconfigure(encoding="utf-8")
    try:
        raiz = achar_raiz()
        config = carregar_config()
        catalogo = carregar_catalogo(raiz, config)
        if args.nomes:
            novos = {n: (None, "") for n in args.nomes}
        else:
            base = achar_base(raiz, args.base or config.get("base"))
            novos = nomes_novos(raiz, base, config)
        problemas, resumo = conferir(novos, catalogo, config)
    except Erro as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    for texto in problemas.values():
        print(f"- {texto}")
    print(resumo if problemas else f"OK. {resumo}")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
