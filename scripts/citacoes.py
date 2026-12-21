#!/usr/bin/env python3
"""UNSEEL · conta quantas vezes cada material com DOI foi citado (OpenAlex, gratuito, sem chave).

Lê os DOIs de:
  • data/publicacoes.json e data/publicacoes-manuais.json (o que tem link doi.org);
  • a Biblioteca (o que foi editado no site, ou data/biblioteca.json): campo "doi" ou link doi.org.
Grava data/citacoes.json no formato {"citacoes": {"10.xxxx/yyy": 12, ...}}.
Roda toda segunda-feira junto com a busca de publicações (e quando alguém sobe arquivos novos).
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SAIDA = os.path.join(RAIZ, "data", "citacoes.json")
EMAIL = os.environ.get("OPENALEX_EMAIL", "")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>]+", re.I)


def doi_de(*textos):
    for t in textos:
        m = DOI_RE.search(urllib.parse.unquote(str(t or "")))
        if m:
            return m.group(0).rstrip(".,;)").lower()
    return ""


def ler(nome):
    try:
        return json.load(open(os.path.join(RAIZ, "data", nome), encoding="utf-8"))
    except Exception:
        return {}


def biblioteca():
    b = ler("biblioteca.json")
    try:
        cfg = ler("membros.json")
        base, chave = cfg.get("supabase_url", "").rstrip("/"), cfg.get("supabase_anon_key", "")
        if base and chave:
            req = urllib.request.Request(base + "/rest/v1/conteudo?select=dados&chave=eq.biblioteca", headers={"apikey": chave})
            with urllib.request.urlopen(req, timeout=30) as r:
                linhas = json.loads(r.read().decode())
            if linhas and isinstance(linhas[0].get("dados"), dict):
                b = linhas[0]["dados"]
    except Exception as e:
        print("Biblioteca do Supabase indisponível, usando data/biblioteca.json:", e)
    return b.get("itens", []) if isinstance(b, dict) else []


def main():
    dois = set()
    for nome in ("publicacoes.json", "publicacoes-manuais.json"):
        d = ler(nome)
        for p in (d.get("itens") or d.get("publicacoes") or []) if isinstance(d, dict) else []:
            x = doi_de(p.get("doi"), p.get("url"))
            if x:
                dois.add(x)
    for it in biblioteca():
        x = doi_de(it.get("doi"), it.get("link"))
        if x:
            dois.add(x)
    print("DOIs encontrados:", len(dois))
    if not dois:
        return
    contagem, lista = {}, sorted(dois)
    for i in range(0, len(lista), 40):
        lote = lista[i:i + 40]
        filtro = "doi:" + "|".join("https://doi.org/" + d for d in lote)
        u = "https://api.openalex.org/works?per-page=50&select=doi,cited_by_count&filter=" + urllib.parse.quote(filtro, safe=":|/")
        if EMAIL:
            u += "&mailto=" + urllib.parse.quote(EMAIL)
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "UNSEEL site bot"}), timeout=60) as r:
                for w in json.loads(r.read().decode()).get("results", []):
                    d = (w.get("doi") or "").lower().replace("https://doi.org/", "")
                    if d:
                        contagem[d] = int(w.get("cited_by_count") or 0)
        except Exception as e:
            print("OpenAlex falhou neste lote:", e)
        time.sleep(0.3)
    antigo = ler("citacoes.json").get("citacoes", {})
    for d in dois:              # se o OpenAlex falhar, mantém o número anterior
        if d not in contagem and d in antigo:
            contagem[d] = antigo[d]
    if contagem == antigo:
        print("Citações sem mudança."); return
    json.dump({"_como_editar": "Arquivo gerado sozinho por scripts/citacoes.py (OpenAlex).",
               "atualizado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "citacoes": dict(sorted(contagem.items()))},
              open(SAIDA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("data/citacoes.json:", len(contagem), "materiais com DOI no OpenAlex")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:   # nunca derruba a publicação do site
        print("Citações: erro inesperado:", e)
        sys.exit(0)
