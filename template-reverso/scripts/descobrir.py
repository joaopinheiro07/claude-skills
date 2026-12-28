#!/usr/bin/env python3
"""Descobre um template .docx com Jinja a partir de documentos prontos.

    python descobrir.py DOCS/ --dados dados.json --saida saida/ [--decisoes decisoes.json]

Tudo aqui é determinístico e roda local: nenhum trecho sai da máquina.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).parent))
from filtros import formatos, registrar  # noqa: E402

ARTIGO = re.compile(r"^\s*(?:Art\.|Artigo|ARTIGO|Cláusula|CLÁUSULA)\s*(\d+)([ºª°]?)")
STOP = set("de da do das dos e o a os as em no na por para que ser tem com um uma".split())


# ---------------------------------------------------------------- leitura
class Bloco:
    """Parágrafo ou tabela. `chars` liga cada caractere do texto ao seu <w:t>."""

    def __init__(self, el):
        self.el = el
        self.chars, txt, primeiro = [], [], True
        for n in el.iter():
            if n.tag == qn("w:p"):
                if not primeiro:
                    txt.append("\n")
                    self.chars.append(None)
                primeiro = False
            elif n.tag == qn("w:t"):
                for i, c in enumerate(n.text or ""):
                    txt.append(c)
                    self.chars.append((n, i))
            elif n.tag in (qn("w:tab"), qn("w:br")) and n.getparent().tag == qn("w:r"):
                txt.append("\t" if n.tag == qn("w:tab") else "\n")
                self.chars.append(None)
        self.texto = "".join(txt)

    def com_tags(self, trocas):
        """Cópia do XML com [(ini, fim, tag)] aplicadas; a tag herda a formatação do início."""
        novo = copy.deepcopy(self.el)
        mapa = dict(zip(self.el.iter(qn("w:t")), novo.iter(qn("w:t"))))
        letras = {t: list(t.text or "") for t in self.el.iter(qn("w:t"))}
        for ini, fim, tag in trocas:
            posta = False
            for c in self.chars[ini:fim]:
                if c is None:
                    continue
                letras[c[0]][c[1]] = "" if posta else tag
                posta = True
        for velho, ls in letras.items():
            mapa[velho].text = "".join(ls)
            mapa[velho].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        return novo


def ler_blocos(doc):
    return [b for b in (Bloco(e) for e in doc.element.body
                        if e.tag in (qn("w:p"), qn("w:tbl"))) if b.texto.strip()]


def partes_hf(doc):
    """Cabeçalhos e rodapés próprios de cada seção."""
    for i, s in enumerate(doc.sections):
        for nome in ("header", "footer", "first_page_header", "first_page_footer"):
            hf = getattr(s, nome)
            if not hf.is_linked_to_previous:
                for j, e in enumerate(hf._element):
                    if e.tag in (qn("w:p"), qn("w:tbl")):
                        yield (i, nome, j), e


def _valor_csv(s):
    s = s.strip()
    if s == "":
        return None
    if s.lower() in ("true", "sim", "verdadeiro"):
        return True
    if s.lower() in ("false", "não", "nao", "falso"):
        return False
    if re.fullmatch(r"-?(0|[1-9]\d{0,9})(\.\d+)?", s):
        return float(s) if "." in s else int(s)
    return s


def _achatar(d, pre=""):
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(_achatar(v, f"{pre}{k}."))
        else:
            out[pre + k] = v
    return out


def ler_dados(caminho):
    p = Path(caminho)
    if p.suffix.lower() == ".csv":
        txt = p.read_text(encoding="utf-8-sig")
        sep = ";" if txt.split("\n", 1)[0].count(";") > txt.split("\n", 1)[0].count(",") else ","
        linhas = [{k: _valor_csv(v or "") for k, v in r.items()}
                  for r in csv.DictReader(txt.splitlines(), delimiter=sep)]
        bruto = {r.pop("arquivo"): r for r in linhas}
    else:
        bruto = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(bruto, list):
            bruto = {r["arquivo"]: {k: v for k, v in r.items() if k != "arquivo"} for r in bruto}
    return bruto


# ---------------------------------------------------------------- alinhamento
def _norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def assinatura(texto, rec):
    """Texto sem valores conhecidos e sem números: sobra o que identifica a cláusula."""
    vals = sorted({t for v in rec.values() for _, t in formatos(v) if len(t) >= 4},
                  key=len, reverse=True)
    for v in vals:
        texto = re.sub(rf"(?<!\w){re.escape(v)}(?!\w)", " valorx ", texto)
    tk = re.findall(r"\w+", re.sub(r"\d[\d.,/%-]*", " numx ", _norm(texto)))
    return frozenset(Counter(tk + [a + "_" + b for a, b in zip(tk, tk[1:])]).items())


_cache = {}


def semelhanca(a, b):
    if a == b:
        return 1.0
    k = (a, b)
    if k not in _cache:
        da, db = dict(a), dict(b)
        tot = sum(da.values()) + sum(db.values())
        _cache[k] = 2 * sum(min(n, db.get(t, 0)) for t, n in da.items()) / tot if tot else 1.0
    return _cache[k]


def alinhar(docs, assin, corte=0.45):
    """Alinhamento progressivo. Devolve colunas {doc: índice do bloco}, em ordem."""
    ordem = sorted(docs, key=lambda d: -len(docs[d]))
    cols = [{ordem[0]: i} for i in range(len(docs[ordem[0]]))]
    for d in ordem[1:]:
        m, n = len(cols), len(docs[d])
        S = [[max(semelhanca(assin[e][i], assin[d][j]) for e, i in list(c.items())[:4])
              for j in range(n)] for c in cols]
        T = [[0.0] * (n + 1) for _ in range(m + 1)]
        for i in range(m - 1, -1, -1):
            for j in range(n - 1, -1, -1):
                T[i][j] = max(T[i + 1][j], T[i][j + 1],
                              T[i + 1][j + 1] + S[i][j] - corte + 0.01 if S[i][j] >= corte else 0)
        novo, i, j = [], 0, 0
        while i < m or j < n:
            if (i < m and j < n and S[i][j] >= corte
                    and abs(T[i][j] - (T[i + 1][j + 1] + S[i][j] - corte + 0.01)) < 1e-9):
                cols[i][d] = j
                novo.append(cols[i])
                i, j = i + 1, j + 1
            elif i < m and (j == n or T[i][j] == T[i + 1][j]):
                novo.append(cols[i])
                i += 1
            else:
                novo.append({d: j})
                j += 1
        cols = novo
    return cols


def _ordenar(cols):
    """Ordem que respeita todos os documentos, ou None se eles se contradizem."""
    dono = {(d, i): k for k, c in enumerate(cols) for d, i in c.items()}
    antes = defaultdict(set)
    por_doc = defaultdict(list)
    for d, i in sorted(dono):
        por_doc[d].append(dono[(d, i)])
    for seq in por_doc.values():
        for a, b in zip(seq, seq[1:]):
            antes[b].add(a)
    ordem, feitos = [], set()
    while len(ordem) < len(cols):
        k = next((k for k in range(len(cols)) if k not in feitos and antes[k] <= feitos), None)
        if k is None:
            return None
        ordem.append(k)
        feitos.add(k)
    return [cols[k] for k in ordem]


def consolidar(cols, assin):
    """Junta a mesma cláusula que caiu em duas colunas porque a ordem ainda era desconhecida."""
    i = 0
    while i < len(cols):
        for j in range(i + 1, len(cols)):
            a, b = cols[i], cols[j]
            if set(a) & set(b):
                continue
            (da, ia), (db, ib) = next(iter(a.items())), next(iter(b.items()))
            if semelhanca(assin[da][ia], assin[db][ib]) < 0.9:
                continue
            nova = _ordenar(cols[:i] + [{**a, **b}] + cols[i + 1:j] + cols[j + 1:])
            if nova:
                cols, i = nova, -1
                break
        i += 1
    return cols


# ---------------------------------------------------------------- variáveis
@dataclass
class Coluna:
    membros: dict                       # doc -> Bloco
    trocas: dict = field(default_factory=lambda: defaultdict(list))  # doc -> [(ini, fim, tag)]
    rep: str = ""
    cond: str | None = None
    cid: str | None = None

    def livre(self, d, a, b):
        return all(b <= i or a >= f for i, f, _ in self.trocas[d])

    def molde(self, d):
        """Texto do doc com as tags já no lugar, como lista de tokens (tok, ini, fim)."""
        t, out, p = self.membros[d].texto, [], 0
        for i, f, tag in sorted(self.trocas[d]) + [(len(t), len(t), None)]:
            out += [(x.group(), p + x.start(), p + x.end())
                    for x in re.finditer(r"\w+|\W", t[p:i])]
            if tag:
                out.append((tag, i, f))
            p = f
        return out

    def chave(self, d):
        return "".join(re.sub(r"\s", " ", x[0]) for x in self.molde(d))


def _palavras(s):
    return {w[:6] for w in re.findall(r"[a-z]{3,}", _norm(s.replace("_", " "))) if w not in STOP}


def achar_variaveis(col, dados, rel, confirmadas=()):
    docs = list(col.membros)
    while True:
        cand = {}
        for d in docs:
            texto = col.membros[d].texto
            for var, v in dados[d].items():
                for suf, t in formatos(v):
                    pos = [m.span() for m in re.finditer(
                        rf"(?<![\w]){'(?<![0-9][.,/-])' if t[0].isdigit() else ''}{re.escape(t)}"
                        rf"(?!\w){'(?![.,/-][0-9]|%)' if t[-1].isdigit() else ''}", texto)
                        if col.livre(d, *m.span())]
                    if pos:
                        cand.setdefault((var, suf), {})[d] = (t, pos)
        bons = [(k, o) for k, o in cand.items()
                if (len(o) >= max(2, 0.6 * len(docs)) and len({t for t, _ in o.values()}) >= 2)
                or (k[0] in confirmadas and len(o) == len(docs))]
        if not bons:
            # valor igual em todos os exemplos: pode ser variável ou texto fixo, só o usuário sabe
            for (var, suf), o in cand.items():
                t = next(iter(o.values()))[0]
                if len(o) == len(docs) and (len(t) >= 4 or "%" in t) and "extenso" not in suf:
                    d, (_, pos) = next(iter(o.items()))
                    rel["valores_fixos"].append({
                        "variavel": var, "valor": t, "documentos": len(docs),
                        "contexto": col.membros[d].texto[max(0, pos[0][0] - 45):pos[0][1]].strip()})
            return

        def nota(item):
            (var, _), o = item
            ctx = " ".join(col.membros[d].texto[max(0, p[0][0] - 45):p[0][0]]
                           for d, (_, p) in o.items())
            return (len(o), sum(len(t) for t, _ in o.values()) / len(o),
                    len(_palavras(var) & _palavras(ctx)))

        bons.sort(key=nota, reverse=True)
        (var, suf), o = bons[0]
        moda = Counter(len(p) for _, p in o.values()).most_common(1)[0][0]
        ctxs = [col.membros[d].texto[max(0, a - 25):a]
                for d, (_, p) in o.items() if len(p) == moda for a, _ in p]
        tag = "{{ %s%s }}" % (var, suf)
        for d, (t, pos) in o.items():
            if len(pos) > moda:  # o mesmo valor também aparece como texto fixo
                pos = sorted(pos, key=lambda s: -max(SequenceMatcher(
                    None, c, col.membros[d].texto[max(0, s[0] - 25):s[0]]).ratio()
                    for c in ctxs))[:moda]
            col.trocas[d] += [(a, b, tag) for a, b in pos]
        gemeas = sorted({v2 for (v2, _), o2 in bons[1:] if v2 != var
                         and {d: p for d, (_, p) in o2.items()} == {d: p for d, (_, p) in o.items()}})
        rel["variaveis"].append({"tag": tag, "variavel": var, "documentos": len(o),
                                 "de": len(docs), "tambem_poderia_ser": gemeas,
                                 "contexto": ctxs[0].strip()})


def divergencias(col, dados, rel):
    """Docs que seguem o molde da maioria, mas com valor diferente do cadastro."""
    if len(col.membros) < 3:
        return
    maior, n = Counter(col.chave(d) for d in col.membros).most_common(1)[0]
    if n < 2 or "{{" not in maior:
        return
    ref = next(d for d in col.membros if col.chave(d) == maior)
    toks = col.molde(ref)
    rx = re.compile("".join(f"(.{{1,200}}?)" if t.startswith("{{") else
                            (r"\s" if t.isspace() else re.escape(t)) for t, _, _ in toks), re.S)
    tags = [t for t, _, _ in toks if t.startswith("{{")]
    for d in col.membros:
        if col.chave(d) == maior:
            continue
        m = rx.fullmatch(col.membros[d].texto)
        if not m:
            continue
        trocas = []
        for k, tag in enumerate(tags, 1):
            trocas.append((*m.span(k), tag))
            var, _, suf = tag[3:-3].partition("|")
            if tag.startswith("{{ num_auto"):
                continue
            esperado = dict((s.lstrip("|"), t) for s, t in formatos(dados[d].get(var))).get(suf)
            if m.group(k) != esperado:
                item = {"documento": d, "variavel": var, "no_documento": m.group(k),
                        "no_cadastro": esperado}
                if item not in rel["divergencias"]:
                    rel["divergencias"].append(item)
        col.trocas[d] = trocas


# ---------------------------------------------------------------- condicionais
def predicados(dados):
    """[(expressão, prioridade, variável, {doc: bool})]"""
    docs, out = list(dados), []

    def add(expr, pri, var, f):
        v = {d: bool(f(dados[d][var])) for d in docs}
        if len(set(v.values())) == 2:
            out.append((expr, pri, var, v))

    for var in dados[docs[0]]:
        vals = [dados[d][var] for d in docs]
        cheios = [v for v in vals if v is not None]
        if not cheios:
            continue
        if len(cheios) < len(vals):
            add(f"{var} is not none", 1, var, lambda v: v is not None)
            add(f"{var} is none", 1, var, lambda v: v is None)
        if any(isinstance(v, bool) for v in cheios):
            add(var, 0, var, bool)
            add(f"not {var}", 0, var, lambda v: not v)
        elif all(isinstance(v, (int, float)) for v in cheios):
            if len(cheios) == len(vals):
                add(f"{var} > 0", 1, var, lambda v: v > 0)
                add(f"{var} == 0", 1, var, lambda v: v == 0)
                for t in sorted(set(cheios))[1:]:
                    add(f"{var} >= {t}", 5, var, lambda v, t=t: v >= t)
                    add(f"{var} < {t}", 5, var, lambda v, t=t: v < t)
        elif all(isinstance(v, list) for v in cheios):
            add(var, 1, var, bool)
            add(f"not {var}", 1, var, lambda v: not v)
        elif all(isinstance(v, str) for v in cheios):
            cats = sorted(set(cheios))
            if len(cats) <= max(2, min(8, len(docs) // 2)):
                for c in cats:
                    lit = json.dumps(c, ensure_ascii=False)
                    add(f"{var} == {lit}", 2, var, lambda v, c=c: v == c)
                    add(f"{var} != {lit}", 3, var, lambda v, c=c: v != c)
                if len(cats) > 3:
                    for a, b in combinations(cats, 2):
                        add(f"{var} in {json.dumps([a, b], ensure_ascii=False)}", 4, var,
                            lambda v, a=a, b=b: v in (a, b))
    return out


def inferir(presenca, preds, texto):
    """Regra mais simples que explica em quais documentos a cláusula aparece."""
    pos = sum(presenca.values())
    neg = len(presenca) - pos
    raro = min(pos, neg)

    def erros(v):
        return [d for d in presenca if v[d] != presenca[d]]

    ok = [p for p in preds if not erros(p[3])
          and not (raro == 1 and p[1] > 1) and not (raro < 3 and p[1] > 3)]
    alvo = _palavras(texto)
    if ok:
        ok.sort(key=lambda p: (p[1] >= 4, not _palavras(p[0]) & alvo, p[1],
                               -len(_palavras(p[0]) & alvo), len(p[0])))
        outras = []
        for p in ok[1:]:
            if p[2] != ok[0][2] and p[1] < 5 and p[2] not in [o[1] for o in outras]:
                outras.append((p[0], p[2]))
        conf = "baixa" if ok[0][1] == 5 else "alta" if raro >= 3 and not outras else "média"
        return {"expr": ok[0][0], "confianca": conf, "alternativas": [o[0] for o in outras][:6],
                "excecoes": []}
    if len(presenca) >= 10 and raro >= 3:
        quase = sorted(((len(erros(p[3])), -len(_palavras(p[0]) & alvo), p[1], p[0], p)
                        for p in preds if p[1] < 4), key=lambda x: x[:4])
        if quase and quase[0][0] <= max(1, len(presenca) // 10):
            p = quase[0][4]
            return {"expr": p[0], "confianca": "média", "alternativas": [],
                    "excecoes": erros(p[3])}
    if raro >= 3:
        base = [p for p in preds if p[1] <= 2]
        for a, b in combinations(base, 2):
            if a[2] == b[2]:
                continue
            for op, f in (("and", lambda x, y: x and y), ("or", lambda x, y: x or y)):
                if all(f(a[3][d], b[3][d]) == presenca[d] for d in presenca):
                    return {"expr": f"{a[0]} {op} {b[0]}", "confianca": "baixa",
                            "alternativas": [], "excecoes": []}
    return None


def separar_variantes(col, preds, todos, rel):
    """Mesma cláusula com duas ou três redações, cada uma ligada a uma regra."""
    grupos = defaultdict(list)
    for d in col.membros:
        grupos[col.chave(d)].append(d)
    if not 2 <= len(grupos) <= 4 or min(map(len, grupos.values())) < 2:
        return [col]
    for ds in grupos.values():
        pres = {d: d in ds for d in todos}
        r = inferir(pres, [p for p in preds if p[1] < 4], "")
        if not r or r["excecoes"] or r["confianca"] == "baixa":
            return [col]
    partes, vivas = [], set()
    for ds in grupos.values():
        trocas = defaultdict(list)
        for k in range(len(col.trocas[ds[0]])):  # mesma chave, logo mesmas tags na mesma ordem
            ks = [(d, sorted(col.trocas[d])[k]) for d in ds]
            fixo = len({col.membros[d].texto[a:b] for d, (a, b, _) in ks}) == 1
            if fixo and ks[0][1][2] != "{{ num_auto }}":
                continue                         # a própria regra já determina o valor
            vivas.add(ks[0][1][2])
            for d, t in ks:
                trocas[d].append(t)
        partes.append(Coluna({d: col.membros[d] for d in ds}, trocas))
    inicio = rel["_ini"]
    rel["variaveis"][inicio:] = [v for v in rel["variaveis"][inicio:] if v["tag"] in vivas]
    return partes


def lacunas(col, rel):
    """O que ainda varia e nenhum campo do cadastro explica."""
    cont = Counter(col.chave(d) for d in col.membros)
    maior = cont.most_common(1)[0][0]
    col.rep = next(d for d in col.membros if col.chave(d) == maior)
    if len(cont) == 1:
        return
    toks = col.molde(col.rep)
    base = [re.sub(r"\s", " ", t[0]) for t in toks]
    muda = defaultdict(dict)
    for d in col.membros:
        o = [re.sub(r"\s", " ", t[0]) for t in col.molde(d)]
        for op, i1, i2, j1, j2 in SequenceMatcher(None, base, o, autojunk=False).get_opcodes():
            if op != "equal":
                if i1 == i2:                     # inserção: ancora no token vizinho
                    i1 = max(0, i1 - 1)
                    j1 = max(0, j1 - 1)
                muda[(i1, max(i2, i1 + 1))][d] = "".join(o[j1:j2])
    faixas = []
    for (a, b), ds in sorted(muda.items(), key=lambda x: x[0]):
        if faixas and not re.search(r"\w", "".join(base[faixas[-1][1]:a])):
            faixas[-1][1] = max(faixas[-1][1], b)
            faixas[-1][2].update(ds)
        else:
            faixas.append([a, b, dict(ds)])
    for a, b, ds in faixas:
        trecho = "".join(base[a:b])
        if len(ds) == 1 and len(col.membros) >= 4 or "{{" in trecho:
            for d, t in ds.items():
                rel["edicoes_manuais"].append({"documento": d, "padrao": trecho, "no_documento": t,
                                               "clausula": col.membros[col.rep].texto[:90]})
            continue
        nome = f"desconhecida_{len(rel['desconhecidas']) + 1}"
        antes = "".join(base[max(0, a - 12):a])
        rel["desconhecidas"].append({
            "nome": nome, "contexto": antes.strip(),
            "exemplos": sorted({trecho, *ds.values()})[:6],
            "dica": "parece referência cruzada a artigo" if re.search(
                r"(art\.|artigo|cláusula)\s*$", antes, re.I) else None})
        col.trocas[col.rep].append((toks[a][1], toks[b - 1][2], "{{ %s }}" % nome))


# ---------------------------------------------------------------- escrita
def _par(txt):
    p, r, t = OxmlElement("w:p"), OxmlElement("w:r"), OxmlElement("w:t")
    t.text = txt
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    r.append(t)
    p.append(r)
    return p


def descobrir(docs_dir, dados_arq, saida, decisoes=None):
    _cache.clear()
    dec = decisoes or {}
    confirmadas = dec.get("confirmar_variaveis", [])
    bruto = ler_dados(dados_arq) if dados_arq else {}
    arqs = sorted(p for p in Path(docs_dir).glob("*.docx") if not p.name.startswith("~$"))
    sem = [p.name for p in arqs if bruto and p.name not in bruto]
    arqs = [p for p in arqs if p.name not in sem]
    if len(arqs) < 3:
        raise SystemExit(f"Preciso de pelo menos 3 documentos com cadastro; achei {len(arqs)}. "
                         f"Sem cadastro: {sem}")
    docx = {p.name: Document(str(p)) for p in arqs}
    plano = {d: _achatar(bruto.get(d, {})) for d in docx}
    chaves = list(dict.fromkeys(k for r in plano.values() for k in r))
    dados = {d: {k: plano[d].get(k) for k in chaves} for d in docx}
    rel = {"documentos": len(docx), "sem_cadastro": sem, "variaveis": [], "condicionais": [],
           "desconhecidas": [], "valores_fixos": [], "divergencias": [], "edicoes_manuais": [], "avisos": []}

    blocos = {d: ler_blocos(x) for d, x in docx.items()}
    assin = {d: [assinatura(b.texto, dados[d]) for b in bs] for d, bs in blocos.items()}
    cols = [Coluna({d: blocos[d][i] for d, i in c.items()}) 
            for c in consolidar(alinhar(blocos, assin), assin)]

    # numeração digitada que muda de documento para documento vira contador
    nums = [c for c in cols if all(ARTIGO.match(b.texto) for b in c.membros.values())]
    contador = any(len({ARTIGO.match(b.texto)[1] for b in c.membros.values()}) > 1 for c in nums)
    if contador:
        for c in nums:
            for d, b in c.membros.items():
                m = ARTIGO.match(b.texto)
                c.trocas[d].append((m.start(1), m.end(2), "{{ num_auto }}"))
        ordinal = any(ARTIGO.match(b.texto)[2] for c in nums for b in c.membros.values())
        rel["avisos"].append("A numeração dos artigos era digitada e virou contador automático.")

    preds = predicados(dados) if chaves else []
    finais = []
    for c in cols:
        rel["_ini"] = len(rel["variaveis"])
        achar_variaveis(c, dados, rel, confirmadas)
        divergencias(c, dados, rel)
        partes = separar_variantes(c, preds, dados, rel)
        for p in partes:
            lacunas(p, rel)
        finais += partes

    rel.pop("_ini", None)

    # condicionais: colunas vizinhas com a mesma presença formam uma cláusula só
    n, usadas, ant = len(docx), [], None
    for c in finais:
        pres = {d: d in c.membros for d in docx}
        if ant and ant[0] == pres:
            c.cid, c.cond = ant[1], ant[2]
            if not ant[3]:
                usadas.append(c)
            if c.cid:
                next(x for x in rel["condicionais"] if x["id"] == c.cid)["paragrafos"] += 1
            continue
        pos, texto, omitir = len(c.membros), c.membros[c.rep].texto, False
        if pos < n:
            r = inferir(pres, preds, texto)
            faltam = [d for d in docx if d not in c.membros]
            if not r and len(faltam) <= max(1, n // 10) and n >= 4:
                rel["edicoes_manuais"] += [{"documento": d, "padrao": texto[:90],
                                            "no_documento": "(cláusula ausente)",
                                            "clausula": texto[:90]} for d in faltam]
            elif not r and pos == 1 and n >= 4:
                rel["edicoes_manuais"].append({"documento": c.rep, "padrao": "(não existe)",
                                               "no_documento": texto[:90], "clausula": texto[:90]})
                omitir = True
            else:
                c.cid = f"C{len(rel['condicionais']) + 1}"
                expr = dec.get("condicoes", {}).get(c.cid)
                c.cond = expr or (r["expr"] if r else f"regra_{c.cid}")
                rel["condicionais"].append({
                    "id": c.cid, "regra": c.cond, "clausula": texto[:140], "paragrafos": 1,
                    "aparece_em": pos, "nao_aparece_em": n - pos,
                    "confianca": "confirmada" if expr else r["confianca"] if r else "sem regra",
                    "alternativas": [] if expr or not r else r["alternativas"],
                    "excecoes": [] if expr or not r else r["excecoes"],
                    "docs_com": sorted(c.membros) if not r else []})
        ant = (pres, c.cid, c.cond, omitir)
        if not omitir:
            usadas.append(c)

    for a, b in zip(usadas, usadas[1:]):
        if a.cid and b.cid and a.cid != b.cid and not set(a.membros) & set(b.membros) \
                and len(a.membros) + len(b.membros) < n:
            rel["avisos"].append(f"As cláusulas {a.cid} e {b.cid} nunca aparecem no mesmo documento; "
                                 "confirme a ordem entre elas.")
    if n < 10:
        rel["avisos"].append(f"Só {n} documentos: com menos de 10, regras e variáveis são palpites.")

    base = max(docx, key=lambda d: (sum(c.rep == d or d in c.membros for c in usadas), d))
    modelo = docx[base]
    corpo = modelo.element.body
    estilos = {s.style_id for s in modelo.styles}
    novos, aberta = [], None
    if contador:
        novos.append(_par("{%p set num = namespace(art=0) %}"))
    for c in usadas:
        if c.cid != aberta:
            if aberta:
                novos.append(_par("{%p endif %}"))
            if c.cid:
                novos.append(_par("{%p if " + c.cond + " %}"))
            aberta = c.cid
        d = base if base in c.membros and c.chave(base) == c.chave(c.rep) else c.rep
        trocas = []
        for a, b, tag in c.trocas[c.rep if d == c.rep else d]:
            if tag == "{{ num_auto }}":
                tag = "{% set num.art = num.art + 1 %}{{ num.art }}" + (
                    "{{ 'º' if num.art < 10 else '' }}" if ordinal else "")
            for velho, novo in dec.get("variaveis", {}).items():
                tag = tag.replace("{{ %s }}" % velho, "{{ %s }}" % novo)
            trocas.append((a, b, tag))
        el = c.membros[d].com_tags(trocas)
        if d != base:
            xml_ids = {v for e in el.iter() for k, v in e.attrib.items()
                       if "officeDocument/2006/relationships" in k}
            if xml_ids:
                rel["avisos"].append(f"Trecho de {d} tem imagem ou link; confira no template: "
                                     f"{c.membros[d].texto[:60]!r}")
            if el.find(".//" + qn("w:numPr")) is not None:
                rel["avisos"].append(f"Trecho de {d} usa lista numerada do Word; confira a "
                                     f"numeração: {c.membros[d].texto[:60]!r}")
            for e in list(el.iter(qn("w:pStyle"), qn("w:rStyle"), qn("w:tblStyle"))):
                if e.get(qn("w:val")) not in estilos:
                    rel["avisos"].append(f"Estilo {e.get(qn('w:val'))!r} não existe em {base}.")
                    e.getparent().remove(e)
        novos.append(el)
    if aberta:
        novos.append(_par("{%p endif %}"))

    # parágrafos vazios e quebras do documento base ficam antes do bloco que os seguia
    meus = {id(b.el): b for b in blocos[base]}
    origem = {}
    for c in usadas:
        if base in c.membros:
            origem[id(c.membros[base].el)] = c
    vazios, pend = defaultdict(list), []
    for e in list(corpo):
        if e.tag == qn("w:sectPr"):
            continue
        if id(e) in meus:
            if id(e) in origem:
                vazios[id(origem[id(e)])] += pend
                pend = []
        else:
            pend.append(copy.deepcopy(e))
        corpo.remove(e)
    fim = corpo.find(qn("w:sectPr"))

    def por(e):
        fim.addprevious(e) if fim is not None else corpo.append(e)

    it = iter(usadas)
    for e in novos:
        txt = "".join(t.text or "" for t in e.iter(qn("w:t")))
        if not txt.startswith("{%p"):
            for v in vazios.pop(id(next(it)), []):
                por(v)
        por(e)
    for v in pend:
        por(v)

    # cabeçalhos e rodapés: só variáveis
    hfs = {d: {k: Bloco(e) for k, e in partes_hf(x)} for d, x in docx.items()}
    for k, b in hfs[base].items():
        c = Coluna({d: h[k] for d, h in hfs.items() if k in h and h[k].texto.strip()})
        if base in c.membros:
            achar_variaveis(c, dados, rel, confirmadas)
            divergencias(c, dados, rel)
            b.el.getparent().replace(b.el, b.com_tags(c.trocas[base]))

    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)
    modelo.save(str(saida / "template.docx"))
    rel["base"] = base
    rel["reconstrucao"] = conferir(saida / "template.docx", docx, dados, arqs)
    (saida / "relatorio.json").write_text(json.dumps(rel, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    (saida / "relatorio.md").write_text(em_markdown(rel), encoding="utf-8")
    return rel


def aninhar(rec):
    out = {}
    for k, v in rec.items():
        *pais, fim = k.split(".")
        o = out
        for p in pais:
            o = o.setdefault(p, {})
        o[fim] = v
    return out


def conferir(template, docx, dados, arqs):
    """Gera cada documento de volta pelo template e compara com o original."""
    import io

    from docxtpl import DocxTemplate
    from jinja2.sandbox import SandboxedEnvironment
    out = {}
    for p in arqs:
        orig = [re.sub(r"\s+", " ", b.texto).strip() for b in ler_blocos(Document(str(p)))]
        t = DocxTemplate(str(template))
        try:
            t.render(aninhar(dados[p.name]), registrar(SandboxedEnvironment()), autoescape=True)
        except Exception as e:  # o template saiu inválido: isso precisa aparecer no relatório
            out[p.name] = {"iguais": 0, "total": len(orig), "erro": f"{type(e).__name__}: {e}",
                           "diferencas": []}
            continue
        buf = io.BytesIO()
        t.save(buf)
        buf.seek(0)
        novo = [re.sub(r"\s+", " ", b.texto).strip() for b in ler_blocos(Document(buf))]
        sm = SequenceMatcher(None, orig, novo, autojunk=False)
        iguais = sum(b.size for b in sm.get_matching_blocks())
        dif = [{"original": " | ".join(orig[a:b])[:240], "gerado": " | ".join(novo[c:d])[:240]}
               for op, a, b, c, d in sm.get_opcodes() if op != "equal"]
        out[p.name] = {"iguais": iguais, "total": max(len(orig), len(novo)), "diferencas": dif}
    return out


def em_markdown(r):
    rec = r["reconstrucao"].values()
    ig, tot = sum(x["iguais"] for x in rec), sum(x["total"] for x in rec)
    perf = sum(x["iguais"] == x["total"] for x in rec)
    L = ["# Template descoberto", "",
         f"- Documentos analisados: {r['documentos']}",
         f"- Reconstrução: {ig} de {tot} blocos idênticos ({100 * ig / max(tot, 1):.1f}%); "
         f"{perf} de {r['documentos']} documentos idênticos",
         f"- Variáveis: {len({v['variavel'] for v in r['variaveis']})} · Condicionais: "
         f"{len(r['condicionais'])} · Trechos sem explicação: {len(r['desconhecidas'])}"]
    if r["sem_cadastro"]:
        L.append(f"- Ignorados por não terem cadastro: {', '.join(r['sem_cadastro'])}")
    erros = {x["erro"] for x in rec if x.get("erro")}
    L += [f"- **Erro ao gerar:** {e}" for e in erros]

    def tab(titulo, cab, linhas):
        if linhas:
            L.extend(["", f"## {titulo}", "", "| " + " | ".join(cab) + " |",
                      "|" + "---|" * len(cab)])
            L.extend("| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ")
                                       for c in ln) + " |" for ln in linhas)

    tab("Condicionais para confirmar", ["ID", "Regra", "Confiança", "Aparece", "Cláusula",
                                        "Também explicariam", "Exceções"],
        [(c["id"], f"`{c['regra']}`", c["confianca"],
          f"{c['aparece_em']} de {c['aparece_em'] + c['nao_aparece_em']}", c["clausula"],
          "; ".join(f"`{a}`" for a in c["alternativas"]) or "-", ", ".join(c["excecoes"]) or "-")
         for c in r["condicionais"]])
    tab("Documento diferente do cadastro", ["Documento", "Variável", "No documento", "No cadastro"],
        [tuple(x.values()) for x in r["divergencias"]])
    tab("Prováveis edições manuais", ["Documento", "Padrão", "Neste documento", "Cláusula"],
        [tuple(x.values()) for x in r["edicoes_manuais"]])
    tab("Varia e o cadastro não explica", ["Nome", "Contexto", "Exemplos", "Dica"],
        [(x["nome"], x["contexto"], "; ".join(x["exemplos"]), x["dica"] or "-")
         for x in r["desconhecidas"]])
    tab("Texto fixo que bate com o cadastro", ["Variável", "Valor", "Contexto", "Documentos"],
        [(v["variavel"], v["valor"], v["contexto"], v["documentos"]) for v in r["valores_fixos"]])
    tab("Variáveis", ["Tag", "Documentos", "Contexto", "Também poderia ser"],
        [(f"`{v['tag']}`", f"{v['documentos']} de {v['de']}", v["contexto"],
          ", ".join(v["tambem_poderia_ser"]) or "-") for v in r["variaveis"]])
    if r["avisos"]:
        L += ["", "## Avisos", ""] + [f"- {a}" for a in r["avisos"]]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("docs")
    ap.add_argument("--dados", help="JSON ou CSV com um registro por documento (campo 'arquivo')")
    ap.add_argument("--saida", default="saida")
    ap.add_argument("--decisoes", help="JSON com 'condicoes', 'variaveis' e 'confirmar_variaveis'")
    a = ap.parse_args()
    dec = json.loads(Path(a.decisoes).read_text(encoding="utf-8")) if a.decisoes else None
    print(em_markdown(descobrir(a.docs, a.dados, a.saida, dec)))


if __name__ == "__main__":
    main()
