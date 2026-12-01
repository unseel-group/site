#!/usr/bin/env python3
"""UNSEEL · envia os avisos por e-mail da Área de membros.

Roda no GitHub a cada 15 minutos (.github/workflows/avisos.yml).
Precisa de três segredos no GitHub (Settings → Secrets and variables → Actions):
  SUPABASE_SECRET_KEY  – chave secreta do Supabase (Project Settings → API Keys → Secret keys)
  GMAIL_USER           – unseel.group@gmail.com
  GMAIL_APP_PASSWORD   – senha de app do Gmail (16 letras)
"""
import json, os, smtplib, ssl, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

SITE = os.environ.get("SITE_URL", "https://unseel-group.github.io/site/")
cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "data", "membros.json"), encoding="utf-8"))
BASE = cfg.get("supabase_url", "").rstrip("/")
CHAVE = os.environ.get("SUPABASE_SECRET_KEY", "")
GUSER = os.environ.get("GMAIL_USER", "")
GSENHA = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
if not (BASE and CHAVE and GUSER and GSENHA):
    print("Avisos por e-mail ainda não configurados (faltam segredos no GitHub). Nada a fazer.")
    sys.exit(0)

def api(metodo, caminho, corpo=None):
    req = urllib.request.Request(BASE + "/rest/v1/" + caminho, method=metodo,
                                 data=None if corpo is None else json.dumps(corpo).encode(),
                                 headers={"apikey": CHAVE, "Content-Type": "application/json", "Prefer": "return=minimal"})
    with urllib.request.urlopen(req, timeout=60) as r:
        txt = r.read().decode() or "null"
        return json.loads(txt)

def em(ids):
    return "in.(" + ",".join(str(i) for i in ids) + ")"

print("lembretes novos:", api("POST", "rpc/gerar_lembretes", {}))
fila = api("GET", "notificacoes?enviado_em=is.null&order=id&limit=300&select=*")
if not fila:
    print("Nenhum aviso pendente.")
    sys.exit(0)

pessoas = {p["id"]: p for p in api("GET", "perfis?select=id,nome,email,avisos_email&id=" + em({n["para"] for n in fila} | {n["de"] for n in fila if n["de"]}))}
ativs = {a["id"]: a for a in api("GET", "atividades?select=id,titulo,descricao,inicio,fim,hora_inicio,hora_fim,local,link_meet&id=" + em({n["atividade_id"] for n in fila if n["atividade_id"]}))}
coms_ids = {n["comentario_id"] for n in fila if n["comentario_id"]}
coms = {c["id"]: c for c in api("GET", "atividade_comentarios?select=id,texto&id=" + em(coms_ids))} if coms_ids else {}

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
def quando(a):
    def d(s):
        y, m, dd = s.split("-"); return f"{int(dd)} {MESES[int(m) - 1]} {y}"
    t = d(a["inicio"])
    if a.get("fim") and a["fim"] != a["inicio"]: t += " a " + d(a["fim"])
    if a.get("hora_inicio"): t += ", " + a["hora_inicio"][:5] + (("–" + a["hora_fim"][:5]) if a.get("hora_fim") else "")
    return t

def item(n):
    a = ativs.get(n["atividade_id"]) or {}
    quem = (pessoas.get(n["de"]) or {}).get("nome") or "Alguém"
    tit = a.get("titulo", "(atividade)")
    frase = {
        "participante": f"{quem} marcou você na atividade",
        "responsavel": f"{quem} colocou você como responsável pela atividade",
        "mencao": f"{quem} mencionou você num comentário em",
        "lembrete": "Lembrete: amanhã tem",
    }[n["tipo"]]
    link = SITE + "#/membros?atv=" + urllib.parse.quote(n["atividade_id"] or "")
    extra = ""
    if n["tipo"] == "mencao" and n["comentario_id"] in coms:
        extra = coms[n["comentario_id"]]["texto"]
    det = quando(a) if a else ""
    if a.get("local"): det += " · " + a["local"]
    sobre = " ".join((a.get("descricao") or "").split())
    if len(sobre) > 220: sobre = sobre[:217].rsplit(" ", 1)[0] + "…"
    return frase, tit, det, extra, link, a.get("link_meet") or "", sobre

por_pessoa = {}
for n in fila:
    por_pessoa.setdefault(n["para"], []).append(n)

enviados, ctx = [], ssl.create_default_context()
with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx) as smtp:
    smtp.login(GUSER, GSENHA)
    for pid, ns in por_pessoa.items():
        p = pessoas.get(pid) or {}
        ids = [n["id"] for n in ns]
        if not p.get("email") or p.get("avisos_email") is False:
            enviados += ids; continue
        itens = [item(n) for n in ns]
        if len(itens) == 1:
            assunto = f"[UNSEEL] {itens[0][0]} “{itens[0][1]}”"
        else:
            assunto = f"[UNSEEL] Você tem {len(itens)} avisos nas atividades"
        txt = [f"Olá, {p.get('nome', '').split(' ')[0] or 'tudo bem'}!", ""]
        html = [f"<p>Olá, {escape(p.get('nome', '').split(' ')[0])}!</p>"]
        for frase, tit, det, extra, link, meet, sobre in itens:
            txt += [f"• {frase} “{tit}”", f"  {det}" if det else None, f"  Sobre: {sobre}" if sobre else None, f"  “{extra}”" if extra else None, f"  Abrir: {link}", f"  Meet: {meet}" if meet else None, ""]
            html.append('<div style="border-left:4px solid #176F80;padding:8px 14px;margin:14px 0;background:#F4F8F9">'
                        f'<p style="margin:0 0 4px">{escape(frase)} <b>“{escape(tit)}”</b></p>'
                        + (f'<p style="margin:0 0 4px;color:#4A5A6A">{escape(det)}</p>' if det else "")
                        + (f'<p style="margin:0 0 4px"><b>Sobre:</b> {escape(sobre)}</p>' if sobre else "")
                        + (f'<p style="margin:0 0 6px;font-style:italic">“{escape(extra)}”</p>' if extra else "")
                        + f'<p style="margin:6px 0 0"><a href="{escape(link)}" style="color:#13294B;font-weight:bold">Abrir no site</a>'
                        + (f' · <a href="{escape(meet)}">Entrar no Meet</a>' if meet else "") + "</p></div>")
        rod = "Você recebe este e-mail porque participa das atividades do UNSEEL. Para não receber mais, desmarque “Receber avisos por e-mail” em Área de membros → Meu perfil."
        txt += ["—", rod]
        html.append(f'<p style="color:#6B7A8C;font-size:12px;margin-top:24px">{escape(rod)}</p>')
        msg = EmailMessage()
        msg["Subject"] = assunto
        msg["From"] = formataddr(("UNSEEL", GUSER))
        msg["To"] = p["email"]
        msg.set_content("\n".join(x for x in txt if x is not None))
        msg.add_alternative('<div style="font-family:Arial,sans-serif;font-size:15px;color:#1B2733;max-width:560px">' + "".join(html) + "</div>", subtype="html")
        try:
            smtp.send_message(msg); enviados += ids
            print("enviado para", p["email"], len(ids), "aviso(s)")
        except Exception as e:
            print("falhou para", p.get("email"), e)

if enviados:
    agora = datetime.now(timezone.utc).isoformat()
    for i in range(0, len(enviados), 100):
        api("PATCH", "notificacoes?id=" + em(enviados[i:i + 100]), {"enviado_em": agora})
print("concluído:", len(enviados), "aviso(s) marcados como enviados")
