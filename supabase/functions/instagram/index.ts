// UNSEEL · função "instagram"
// Busca os posts mais recentes das contas do Instagram conectadas pela coordenação,
// copia as imagens para a pasta pública "site" do Supabase e renova a chave de acesso.
// É chamada pelo GitHub a cada 3 horas e pela Área de membros logo depois de conectar uma conta.
// Como instalar: LEIA-ME, seção 14.
import { createClient } from "npm:@supabase/supabase-js@2";

const IG = "https://graph.instagram.com";
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "authorization, apikey, content-type" };

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  const sb = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);
  const pedido = new URL(req.url).searchParams.get("conta") || "";
  const { data: contas, error } = await sb.from("instagram_contas").select("*").not("token", "is", null);
  if (error) return new Response(JSON.stringify({ erro: error.message }), { status: 500, headers: CORS });
  const relatorio: Record<string, string> = {};

  for (const c of contas || []) {
    if (pedido && c.usuario !== pedido) continue;
    // não busca de novo se buscou há menos de 2 horas (evita excesso de chamadas)
    if (!pedido && c.posts_em && Date.now() - new Date(c.posts_em).getTime() < 2 * 3600e3) { relatorio[c.usuario] = "recente"; continue; }
    try {
      let token = c.token as string;
      const mud: Record<string, unknown> = {};
      // renova a chave a cada 7 dias (ela vale 60 dias e só pode ser renovada depois de 24 h)
      if (!c.token_renovado_em || Date.now() - new Date(c.token_renovado_em).getTime() > 7 * 86400e3) {
        const r = await fetch(`${IG}/refresh_access_token?grant_type=ig_refresh_token&access_token=${encodeURIComponent(token)}`);
        const j = await r.json();
        if (j.access_token) { token = j.access_token; mud.token = token; mud.token_renovado_em = new Date().toISOString(); }
      }
      const campos = "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp";
      const r = await fetch(`${IG}/me/media?fields=${campos}&limit=12&access_token=${encodeURIComponent(token)}`);
      const j = await r.json();
      if (!r.ok || !Array.isArray(j.data)) throw new Error(j?.error?.message || "Resposta inesperada do Instagram");
      const anteriores = new Map((c.posts || []).map((p: { id: string; imagem: string }) => [p.id, p.imagem]));
      const posts = [];
      for (const m of j.data) {
        let imagem = anteriores.get(m.id) as string | undefined;
        const fonte = m.media_type === "VIDEO" ? m.thumbnail_url : m.media_url;
        if (!imagem && fonte) {
          const img = await fetch(fonte);
          if (img.ok) {
            const caminho = `instagram/${c.usuario}/${m.id}.jpg`;
            const up = await sb.storage.from("site").upload(caminho, await img.arrayBuffer(), { contentType: "image/jpeg", upsert: true, cacheControl: "31536000" });
            if (!up.error) imagem = sb.storage.from("site").getPublicUrl(caminho).data.publicUrl;
          }
        }
        if (!imagem) continue;
        posts.push({ id: m.id, legenda: String(m.caption || "").slice(0, 600), tipo: m.media_type, link: m.permalink, data: m.timestamp, imagem });
      }
      // apaga as imagens de posts que saíram da lista
      const ficaram = new Set(posts.map((p) => p.id));
      const sobras = [...anteriores.keys()].filter((id) => !ficaram.has(id as string)).map((id) => `instagram/${c.usuario}/${id}.jpg`);
      if (sobras.length) await sb.storage.from("site").remove(sobras);
      await sb.from("instagram_contas").update({ ...mud, posts, posts_em: new Date().toISOString(), erro: null }).eq("usuario", c.usuario);
      relatorio[c.usuario] = posts.length + " posts";
    } catch (e) {
      await sb.from("instagram_contas").update({ erro: String((e as Error).message || e).slice(0, 300) }).eq("usuario", c.usuario);
      relatorio[c.usuario] = "erro: " + (e as Error).message;
    }
  }
  return new Response(JSON.stringify(relatorio), { headers: { ...CORS, "Content-Type": "application/json" } });
});
