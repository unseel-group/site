#!/usr/bin/env python3
"""UNSEEL · envia os avisos por e-mail da Área de membros.

Roda no GitHub a cada 5 minutos (.github/workflows/avisos.yml).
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
    return "in.(" + ",".join(str(i) for i in ids if i) + ")"

def lista(caminho, ids):
    """Busca vários registros por id; nunca quebra (devolve [] se der erro)."""
    ids = [i for i in ids if i]
    if not ids:
        return []
    try:
        return api("GET", caminho + em(ids)) or []
    except Exception as e:
        print("aviso: não consegui ler", caminho.split("?")[0], "-", e)
        return []

def conectar_gmail():
    """Tenta a porta 465 (SSL) e depois a 587 (STARTTLS), duas vezes cada. Diz em que etapa falhou."""
    import time
    erros = []
    for tentativa in range(2):
        for porta in (465, 587):
            etapa = "conectar"
            try:
                if porta == 465:
                    smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=60)
                else:
                    smtp = smtplib.SMTP("smtp.gmail.com", 587, timeout=60)
                    smtp.ehlo(); etapa = "STARTTLS"; smtp.starttls(context=ssl.create_default_context()); smtp.ehlo()
                etapa = "login"
                smtp.login(GUSER, GSENHA)
                print(f"Gmail: login aceito (porta {porta}).")
                return smtp
            except smtplib.SMTPAuthenticationError:
                raise
            except Exception as e:
                erros.append(f"porta {porta}, etapa {etapa}: {type(e).__name__}: {e}")
                print("Gmail:", erros[-1])
        time.sleep(5)
    raise ConnectionError(" | ".join(erros))

# ---------- diagnóstico: o motivo de qualquer erro aparece como "anotação" no GitHub ----------
import urllib.error
def falha(msg):
    print("::error title=Avisos por e-mail::" + " ".join(str(msg).split()))
    sys.exit(1)
def _gancho(tipo, valor, tb):
    import traceback
    traceback.print_exception(tipo, valor, tb)
    print("::error title=Avisos por e-mail (erro inesperado)::" + " ".join((tipo.__name__ + ": " + str(valor)).split())[:600])
sys.excepthook = _gancho

try:
    api("GET", "perfis?select=id&limit=1")
    print("Supabase: chave aceita.")
except urllib.error.HTTPError as e:
    corpo = ""
    try: corpo = e.read().decode()[:200]
    except Exception: pass
    falha(f"O Supabase recusou a chave secreta (HTTP {e.code}) {corpo}. Crie uma chave nova em Supabase → Project Settings → API Keys → Secret keys e cole no segredo SUPABASE_SECRET_KEY do GitHub.")
except Exception as e:
    falha(f"Não consegui falar com o Supabase ({BASE}): {e}")

try:
    conectar_gmail().quit()
except smtplib.SMTPAuthenticationError as e:
    texto = e.smtp_error.decode(errors="replace") if isinstance(e.smtp_error, bytes) else str(e.smtp_error)
    falha(f"O Gmail recusou o login de '{GUSER}' (código {e.smtp_code}): {texto[:250]} | A senha precisa ser uma SENHA DE APP de 16 letras (myaccount.google.com/apppasswords), com a verificação em duas etapas ativada, e o segredo GMAIL_USER precisa ser exatamente o e-mail da conta.")
except Exception as e:
    falha(f"Não consegui conectar no Gmail ({len(GSENHA)} caracteres na senha, usuário '{GUSER}'): {e}")

# ---------- convites para quem ainda não tem conta ----------
def enviar_convites():
    try:
        convites = api("GET", "convites?enviado_em=is.null&aceito_em=is.null&order=criado_em&limit=50&select=*")
    except Exception as e:
        print("convites: tabela ainda não existe (rode o etapa8.sql)", e); return
    if not convites:
        print("Nenhum convite pendente."); return
    autores = {p["id"]: p for p in lista("perfis?select=id,nome&id=", {c.get("criado_por") for c in convites})}
    logo = SITE + "assets/logo/carcara/carcara-240.png"
    ok = []
    with conectar_gmail() as smtp:
        for c in convites:
          try:
              primeiro = (c.get("nome") or "").split(" ")[0]
              quem = (autores.get(c.get("criado_por")) or {}).get("nome") or "A coordenação do UNSEEL"
              link = SITE + "#/membros?convite=" + c["id"]
              recado = " ".join((c.get("mensagem") or "").split())
              txt = [f"Olá{', ' + primeiro if primeiro else ''}!", "",
                     f"{quem} convidou você para fazer parte da Área de membros do site do UNSEEL – Understanding Socioenvironmental Extremes Lab (Cemaden/INPE/Unesp).",
                     "", f"Recado: “{recado}”" if recado else None, "" if recado else None,
                     "Com a sua conta você mantém o seu perfil atualizado na página da Equipe (foto, tema de pesquisa, Lattes, ORCID), acompanha as atividades e a agenda do grupo e recebe avisos quando for marcado(a).",
                     "", "Para criar a sua conta, abra o link abaixo e use este mesmo e-mail (" + c["email"] + "):", link, "",
                     "Depois de criar a conta, confirme o e-mail que o site vai mandar. Pronto: você já entra aprovado(a).", "", "Até já!", "Equipe UNSEEL",
                     "", "—", "Se você não esperava este convite, é só ignorar este e-mail."]
              html = (
                  '<div style="background:#EEF3F4;padding:24px 0;font-family:Arial,Helvetica,sans-serif">'
                  '<div style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:8px;overflow:hidden;border:1px solid #D9E2E6">'
                  '<div style="background:#13294B;padding:22px 28px;text-align:left">'
                  f'<img src="{escape(logo)}" alt="UNSEEL" width="96" style="display:inline-block;vertical-align:middle;border:0">'
                  '<span style="display:inline-block;vertical-align:middle;margin-left:14px;color:#ffffff;font-size:22px;font-weight:bold;letter-spacing:1px">'
                  '<span style="color:#8FD0DC">UN</span>SEEL</span></div>'
                  '<div style="height:4px;background:linear-gradient(90deg,#8FD0DC 0 20%,#176F80 20% 40%,#427568 40% 60%,#2F5E86 60% 80%,#EF7A0A 80%)"></div>'
                  '<div style="padding:28px;color:#16202E;font-size:15px;line-height:1.6">'
                  f'<p style="margin:0 0 14px;font-size:18px;color:#13294B"><b>Olá{", " + escape(primeiro) if primeiro else ""}!</b></p>'
                  f'<p style="margin:0 0 14px"><b>{escape(quem)}</b> convidou você para fazer parte da <b>Área de membros</b> do site do UNSEEL – Understanding Socioenvironmental Extremes Lab (Cemaden/INPE/Unesp).</p>'
                  + (f'<div style="border-left:4px solid #EF7A0A;background:#FFF6EE;padding:10px 14px;margin:0 0 16px;font-style:italic">“{escape(recado)}”</div>' if recado else "")
                  + '<p style="margin:0 0 18px">Com a sua conta você mantém o seu perfil atualizado na página da Equipe (foto, tema de pesquisa, Lattes, ORCID), acompanha as atividades e a agenda do grupo e recebe avisos quando for marcado(a).</p>'
                  f'<p style="text-align:center;margin:26px 0"><a href="{escape(link)}" style="background:#176F80;color:#ffffff;text-decoration:none;font-weight:bold;padding:14px 28px;border-radius:6px;display:inline-block">Criar minha conta</a></p>'
                  f'<p style="margin:0 0 8px;font-size:14px;color:#4A5568">Use este mesmo e-mail no cadastro: <b>{escape(c["email"])}</b>. Depois, confirme o e-mail que o site vai mandar e pronto: você já entra aprovado(a).</p>'
                  f'<p style="margin:0;font-size:12px;color:#6B7A8C">Se o botão não abrir, copie este link: {escape(link)}</p>'
                  '</div><div style="padding:14px 28px;background:#F4F8F9;color:#6B7A8C;font-size:12px">Se você não esperava este convite, é só ignorar este e-mail.</div>'
                  '</div></div>')
              msg = EmailMessage()
              msg["Subject"] = "Convite para a Área de membros do UNSEEL"
              msg["From"] = formataddr(("UNSEEL", GUSER))
              msg["To"] = c["email"]
              msg.set_content("\n".join(x for x in txt if x is not None))
              msg.add_alternative(html, subtype="html")
              try:
                  smtp.send_message(msg); ok.append(c["id"]); print("convite enviado para", c["email"])
              except Exception as e:
                  print("convite falhou para", c["email"], e)
          except Exception as e:
              print("convite com problema, pulei:", c.get("email"), e)
    if ok:
        api("PATCH", "convites?id=in.(" + ",".join(ok) + ")", {"enviado_em": datetime.now(timezone.utc).isoformat()})

try:
    enviar_convites()
except Exception as e:
    print("convites: erro", e)

# ---------- avisos das atividades ----------
try:
    print("lembretes novos:", api("POST", "rpc/gerar_lembretes", {}))
except Exception as e:
    print("aviso: lembretes não gerados -", e)
fila = api("GET", "notificacoes?enviado_em=is.null&order=id&limit=300&select=*")
if not fila:
    print("Nenhum aviso pendente.")
    sys.exit(0)

pessoas = {p["id"]: p for p in lista("perfis?select=id,nome,email,avisos_email&id=", {n.get("para") for n in fila} | {n.get("de") for n in fila})}
ativs = {a["id"]: a for a in lista("atividades?select=id,titulo,descricao,inicio,fim,hora_inicio,hora_fim,local,link_meet&id=", {n.get("atividade_id") for n in fila})}
coms = {c["id"]: c for c in lista("atividade_comentarios?select=id,texto&id=", {n.get("comentario_id") for n in fila})}

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
def quando(a):
    def d(s):
        try:
            y, m, dd = str(s)[:10].split("-"); return f"{int(dd)} {MESES[int(m) - 1]} {y}"
        except Exception:
            return ""
    if not a.get("inicio"):
        return "sem data marcada"
    t = d(a["inicio"])
    if a.get("fim") and a["fim"] != a["inicio"]: t += " a " + d(a["fim"])
    if a.get("hora_inicio"): t += ", " + str(a["hora_inicio"])[:5] + (("–" + a["hora_fim"][:5]) if a.get("hora_fim") else "")
    return t

def item(n):
    a = ativs.get(n["atividade_id"]) or {}
    quem = (pessoas.get(n["de"]) or {}).get("nome") or "Alguém"
    tit = a.get("titulo") or "(atividade)"
    frase = {
        "participante": f"{quem} marcou você na atividade",
        "responsavel": f"{quem} colocou você como responsável pela atividade",
        "mencao": f"{quem} mencionou você num comentário em",
        "lembrete": "Lembrete: amanhã tem",
    }.get(n.get("tipo"), f"{quem} atualizou a atividade")
    link = SITE + "#/membros?atv=" + urllib.parse.quote(n["atividade_id"] or "")
    extra = ""
    if n.get("tipo") == "mencao" and n.get("comentario_id") in coms:
        extra = coms[n["comentario_id"]].get("texto") or ""
    det = quando(a) if a else ""
    if a.get("local"): det += " · " + a["local"]
    sobre = " ".join((a.get("descricao") or "").split())
    if len(sobre) > 220: sobre = sobre[:217].rsplit(" ", 1)[0] + "…"
    return frase, tit, det, extra, link, a.get("link_meet") or "", sobre

por_pessoa = {}
for n in fila:
    por_pessoa.setdefault(n.get("para"), []).append(n)

enviados = []
with conectar_gmail() as smtp:
    for pid, ns in por_pessoa.items():
      try:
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
      except Exception as e:
          # um aviso com problema não pode travar os outros: marca como tratado e segue
          print("aviso com problema, pulei:", pid, e)
          enviados += [n["id"] for n in ns]

if enviados:
    agora = datetime.now(timezone.utc).isoformat()
    for i in range(0, len(enviados), 100):
        api("PATCH", "notificacoes?id=" + em(enviados[i:i + 100]), {"enviado_em": agora})
print("concluído:", len(enviados), "aviso(s) marcados como enviados")
