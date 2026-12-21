#!/usr/bin/env python3
"""UNSEEL · busca os vídeos do canal do YouTube para o Audiovisual da Biblioteca.

Roda no GitHub junto com a publicação do site (a cada 3 horas). Não precisa de senha nem chave:
usa o feed público do YouTube (RSS).

De onde vem a lista:
  • o link do canal em Editar o site → Página inicial → Contato e redes sociais → YouTube;
  • "Vídeos e playlists extras do YouTube" (mesmo lugar): links de vídeos em colaboração
    publicados em outros canais, ou de playlists inteiras, um por linha.

O feed do YouTube só mostra os 15 vídeos mais recentes de cada canal ou playlist. Por isso o
arquivo data/youtube.json vai guardando tudo o que já apareceu: a lista cresce com o tempo.
Vídeos mais antigos que os 15 últimos podem ser colados um a um em "extras".
"""
import json, os, re, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SAIDA = os.path.join(RAIZ, "data", "youtube.json")
UA = {"User-Agent": "Mozilla/5.0 (UNSEEL site bot)", "Accept-Language": "pt-BR,pt;q=0.9",
      "Cookie": "CONSENT=YES+cb; SOCS=CAI"}
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "media": "http://search.yahoo.com/mrss/"}


def baixar(u, timeout=40):
    req = urllib.request.Request(u, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


BASE_YT = {}


def ler_site():
    """Conteúdo editado no site (Supabase) tem prioridade; senão usa data/site.json."""
    site = {}
    try:
        site = json.load(open(os.path.join(RAIZ, "data", "site.json"), encoding="utf-8"))
        BASE_YT["url"] = next((r.get("url", "") for r in site.get("redes", []) if r.get("nome") == "YouTube"), "")
        BASE_YT["id"] = site.get("youtube_canal_id", "")
    except Exception:
        pass
    try:
        cfg = json.load(open(os.path.join(RAIZ, "data", "membros.json"), encoding="utf-8"))
        base, chave = cfg.get("supabase_url", "").rstrip("/"), cfg.get("supabase_anon_key", "")
        if base and chave:
            req = urllib.request.Request(base + "/rest/v1/conteudo?select=dados&chave=eq.site", headers={"apikey": chave})
            with urllib.request.urlopen(req, timeout=30) as r:
                linhas = json.loads(r.read().decode())
            if linhas and isinstance(linhas[0].get("dados"), dict):
                site = {**site, **linhas[0]["dados"]}
    except Exception as e:
        print("conteúdo do Supabase indisponível, usando data/site.json:", e)
    return site


def id_video(u):
    m = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/|/embed/|/live/)([\w-]{11})", u or "")
    return m.group(1) if m else ""


def id_playlist(u):
    m = re.search(r"[?&]list=([\w-]+)", u or "")
    return m.group(1) if m else ""


def id_canal(u):
    m = re.search(r"/channel/(UC[\w-]{22})", u or "")
    if m:
        return m.group(1)
    try:
        html = baixar(u)
    except Exception as e:
        print("não consegui abrir a página do canal:", e); return ""
    for padrao in (r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                   r'"externalId":"(UC[\w-]{22})"', r'<meta itemprop="identifier" content="(UC[\w-]{22})"',
                   r'"browseId":"(UC[\w-]{22})"'):
        m = re.search(padrao, html)
        if m:
            return m.group(1)
    return ""


def ler_feed(xml, origem):
    raiz = ET.fromstring(xml)
    nome_feed = (raiz.findtext("a:author/a:name", default="", namespaces=NS) or "").strip()
    out = []
    for e in raiz.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", default="", namespaces=NS)
        if not vid:
            continue
        out.append({
            "id": vid,
            "titulo": (e.findtext("a:title", default="", namespaces=NS) or "").strip(),
            "data": (e.findtext("a:published", default="", namespaces=NS) or "")[:10],
            "descricao": (e.findtext("media:group/media:description", default="", namespaces=NS) or "").strip()[:600],
            "canal": (e.findtext("a:author/a:name", default="", namespaces=NS) or nome_feed).strip(),
            "origem": origem,
        })
    return nome_feed, out


def oembed(vid):
    try:
        j = json.loads(baixar("https://www.youtube.com/oembed?format=json&url=" +
                              urllib.parse.quote("https://www.youtube.com/watch?v=" + vid)))
        return {"titulo": j.get("title", ""), "canal": j.get("author_name", "")}
    except Exception as e:
        print("oEmbed falhou para", vid, e); return None


def main():
    site = ler_site()
    canal_url = next((r.get("url", "") for r in site.get("redes", []) if r.get("nome") == "YouTube" and r.get("url")), "") or BASE_YT.get("url", "")
    if canal_url.rstrip("/").lower() == BASE_YT.get("url", "").rstrip("/").lower() and BASE_YT.get("id"):
        canal_url_id = BASE_YT["id"]
    else:
        canal_url_id = ""
    extras = [x.strip() for x in (site.get("youtube_extras") or []) if str(x).strip()]
    if not canal_url and not extras:
        print("Nenhum canal do YouTube cadastrado no site. Nada a fazer."); return

    try:
        antigo = json.load(open(SAIDA, encoding="utf-8"))
    except Exception:
        antigo = {}
    guardados = {v["id"]: v for v in antigo.get("videos", [])}
    novos, canal = {}, dict(antigo.get("canal") or {})

    if canal_url:
        cid = canal_url_id or (canal.get("id") if canal.get("url") == canal_url and canal.get("id") else id_canal(canal_url))
        if cid:
            try:
                nome, vids = ler_feed(baixar("https://www.youtube.com/feeds/videos.xml?channel_id=" + cid), "canal")
                canal = {"id": cid, "url": canal_url, "nome": nome}
                for v in vids:
                    novos[v["id"]] = v
                print(f"canal {nome}: {len(vids)} vídeos no feed")
            except Exception as e:
                print("feed do canal falhou:", e)
        else:
            print("não achei o identificador do canal em", canal_url)

    extras_ids = set()
    for u in extras:
        pl, vid = id_playlist(u), id_video(u)
        if pl and not vid:
            try:
                _, vids = ler_feed(baixar("https://www.youtube.com/feeds/videos.xml?playlist_id=" + pl), "extra")
                for v in vids:
                    novos.setdefault(v["id"], v); extras_ids.add(v["id"])
                print(f"playlist {pl}: {len(vids)} vídeos")
            except Exception as e:
                print("playlist falhou:", pl, e)
        elif vid:
            extras_ids.add(vid)
            if vid in novos:
                continue
            if vid in guardados and guardados[vid].get("titulo"):
                novos[vid] = {**guardados[vid], "origem": "extra"}; continue
            info = oembed(vid)
            if info:
                novos[vid] = {"id": vid, "titulo": info["titulo"], "data": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                              "descricao": "", "canal": info["canal"], "origem": "extra"}

    # guarda o que já tinha aparecido no canal (o feed só mostra os 15 últimos);
    # extras que foram tirados da lista no editor saem do site
    for vid, v in guardados.items():
        if vid in novos:
            if not novos[vid].get("data") and v.get("data"):
                novos[vid]["data"] = v["data"]
            continue
        if v.get("origem") == "canal" and canal.get("id") and v.get("canal_id", canal.get("id")) == canal.get("id"):
            novos[vid] = v
        elif v.get("origem") == "extra" and vid in extras_ids:
            novos[vid] = v
    for v in novos.values():
        if v.get("origem") == "canal":
            v["canal_id"] = canal.get("id", "")

    videos = sorted(novos.values(), key=lambda v: v.get("data", ""), reverse=True)
    dados = {"_como_editar": "Arquivo gerado sozinho por scripts/youtube.py. Para mudar, use Editar o site → Página inicial → Contato e redes sociais.",
             "canal": canal, "videos": videos}
    if {k: v for k, v in dados.items()} == {k: v for k, v in antigo.items() if k != "atualizado_em"}:
        print("Sem vídeos novos."); return
    dados["atualizado_em"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    json.dump(dados, open(SAIDA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("data/youtube.json:", len(videos), "vídeos")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:   # nunca derruba a publicação do site
        print("YouTube: erro inesperado:", e)
        sys.exit(0)
