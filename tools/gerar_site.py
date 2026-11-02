#!/usr/bin/env python3
"""Gera o site estático do curso a partir de curso.json.

Saída em _site/: index.html com a lista de aulas e, para cada aula
publicável, aulas/<slug>/ com a página da aula, a apresentação (copiada de
<pasta>/<apresentacao>) e uma página de passo a passo para cada <pasta>/<nome>.json
(preparacao.json vira preparacao/).
Aulas com "rascunho": true ficam fora do site publicado.

    python tools/gerar_site.py            # gera _site/ como será publicado
    python tools/gerar_site.py --previa   # inclui rascunhos e serve em http://localhost:8000
"""

from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import re
import shutil
from functools import partial
from datetime import date
from html import escape
from pathlib import Path

from verificar_contraste import temas

RAIZ = Path(__file__).resolve().parents[1]
PREVIA = False  # --previa: inclui rascunhos
SAIDA = RAIZ / "_site"
# Versão do CSS no link: quando o estilo muda, o navegador baixa de novo em vez de usar o arquivo em cache.
VERSAO_CSS = hashlib.sha256((RAIZ / "site" / "estilo.css").read_bytes()).hexdigest()[:10]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
# Links do conteúdo da aula abrem em outra aba; a navegação entre páginas do site, não.
NOVA_ABA = ' target="_blank" rel="noopener"'
FONTES = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
          '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
          '<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">')
COPIAR = """<script>
document.querySelectorAll('.copiar').forEach(b => b.addEventListener('click', () => {
  const texto = b.closest('.codigo').querySelector('code').innerText;
  navigator.clipboard.writeText(texto).then(() => {
    b.classList.add('copiado'); setTimeout(() => b.classList.remove('copiado'), 1600);
  });
}));
</script>"""
ICONE_COPIAR = ('<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.75" '
                'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/>'
                '<path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/></svg>')
TOKEN_SHELL = re.compile(r"""(?P<esp>\s+)|(?P<com>\#.*$)|(?P<str>"(?:[^"\\]|\\.)*"|'[^']*')"""
                         r"""|(?P<var>\$\([^)]*\)|\$\{?\w+\}?)|(?P<op>&&|\|\||2>|[|;>])|(?P<pal>[^\s"'|;>&$]+)|(?P<outro>.)""")
PREFIXOS = {"sudo"}


# Tela de senha: apenas reduz a exposição casual. O conteúdo continua
# acessível pelo repositório público e pelos links diretos dos arquivos.
PORTAO = """<div id="portao" role="dialog" aria-modal="true" aria-labelledby="portao-titulo">
<style>
#portao { __VARS__ position: fixed; inset: 0; z-index: 2147483647; display: grid; place-items: center;
  background: var(--p-fundo); color: var(--p-texto); font: 400 16px/1.8 "IBM Plex Mono", ui-monospace, Menlo, Consolas, monospace; }
@media (prefers-color-scheme: dark) { #portao { __VARS_ESCURO__ } }
#portao form { width: min(22rem, calc(100vw - 3rem)); display: flex; flex-direction: column; gap: 0.75rem; }
#portao h1 { margin: 0; font: 500 1.25rem/1.5 inherit; color: var(--p-forte); }
#portao label { font-size: 15px; }
#portao input { font: inherit; padding: 0.5rem 0.75rem; border: 1px solid var(--p-borda); border-radius: 4px; background: var(--p-fundo); color: var(--p-forte); }
#portao button { align-self: flex-start; font: inherit; padding: 0.25rem 0; border: 0; background: none; color: var(--p-forte); text-decoration: underline; text-underline-offset: 4px; cursor: pointer; }
#portao input:focus-visible, #portao button:focus-visible { outline: 2px solid var(--p-forte); outline-offset: 2px; }
#portao .erro { min-height: 1.8em; margin: 0; font-size: 15px; color: var(--p-erro); }
html.liberado #portao { display: none; }
</style>
<form>
<h1 id="portao-titulo">Material das aulas</h1>
<label for="portao-senha">Senha informada pelo professor</label>
<input id="portao-senha" type="password" autocomplete="current-password" required>
<button type="submit">entrar →</button>
<p class="erro" aria-live="polite"></p>
</form>
<script>
(() => {
  const ALVO = "__HASH__", CHAVE = "acesso-" + ALVO.slice(0, 8);
  const raiz = document.documentElement, portao = document.getElementById("portao");
  const ler = () => { try { return localStorage.getItem(CHAVE); } catch (e) { return null; } };
  const liberar = () => { raiz.classList.add("liberado"); document.removeEventListener("keydown", bloquear, true); };
  const bloquear = ev => { if (!portao.contains(ev.target)) ev.stopImmediatePropagation(); };
  if (ler() === ALVO) { liberar(); return; }
  document.addEventListener("keydown", bloquear, true);
  const campo = document.getElementById("portao-senha");
  setTimeout(() => campo.focus(), 0);
  portao.querySelector("form").addEventListener("submit", async ev => {
    ev.preventDefault();
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(campo.value.trim().toLowerCase()));
    const hash = [...new Uint8Array(bytes)].map(b => b.toString(16).padStart(2, "0")).join("");
    if (hash === ALVO) { try { localStorage.setItem(CHAVE, hash); } catch (e) {} liberar(); }
    else { portao.querySelector(".erro").textContent = "Senha incorreta."; campo.select(); }
  });
})();
</script>
</div>"""


def variaveis_portao(cores: dict[str, str]) -> str:
    """Cores da tela de senha vêm dos tokens do site, para seguir as mesmas regras de contraste."""
    mapa = {"--p-fundo": "--fundo", "--p-texto": "--texto", "--p-forte": "--texto-forte",
            "--p-borda": "--borda", "--p-erro": "--destaque"}
    return " ".join(f"{p}: {cores[t]};" for p, t in mapa.items())


def com_portao(html: str, curso: dict) -> str:
    if not curso.get("senha_sha256"):
        return html
    tema = temas((RAIZ / "site" / "estilo.css").read_text(encoding="utf-8"))
    portao = (PORTAO.replace("__HASH__", curso["senha_sha256"])
              .replace("__VARS__", variaveis_portao(tema["claro"]))
              .replace("__VARS_ESCURO__", variaveis_portao(tema["escuro"])))
    return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + portao, html, count=1)


def data_curta(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day:02d} {MESES[d.month - 1]} {d.year}"


def pagina(curso: dict, titulo: str, corpo: str, raiz: str) -> str:
    repo = escape(curso["repositorio"])
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(titulo)}</title>
<meta name="description" content="{escape(curso['descricao'])}">
{FONTES}
<link rel="stylesheet" href="{raiz}estilo.css?v={VERSAO_CSS}">
</head>
<body>
<div class="moldura">
<header class="topo"><a class="marca" href="{raiz}">{escape(curso['instituicao'])}</a><nav><a href="{raiz}">aulas</a><a href="{repo}"{NOVA_ABA}>github</a></nav></header>
<main>
{corpo}
</main>
<footer class="rodape"><p>{escape(curso['professor'])} · {escape(curso['titulo'])}</p></footer>
</div>
{COPIAR}
</body>
</html>
"""


def inline(texto: str) -> str:
    """Formatação mínima: `código`, **forte**, *ênfase* e [link](https://…)."""
    t = escape(texto)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", lambda m: f'<a href="{m.group(2)}"{NOVA_ABA}>{m.group(1)}</a>', t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    return re.sub(r"\*([^*]+)\*", r"<em>\1</em>", t)


def realcar_shell(texto: str) -> str:
    """Realce mínimo de shell: comando, prefixo (sudo), opções, textos, variáveis, operadores e comentários."""
    linhas = []
    for linha in texto.split("\n"):
        partes, espera_comando = [], True
        for m in TOKEN_SHELL.finditer(linha):
            tipo, t = m.lastgroup, m.group()
            classe = None
            if tipo == "esp":
                partes.append(t)
                continue
            if tipo == "com":
                classe = "sx-com"
            elif tipo == "str":
                classe = "sx-str"
            elif tipo == "var":
                classe = "sx-var"
            elif tipo == "op":
                classe, espera_comando = "sx-op", t not in (">", "2>")
            elif tipo == "pal":
                if espera_comando:
                    classe = "sx-kw" if t in PREFIXOS else "sx-cmd"
                    espera_comando = t in PREFIXOS
                elif t.startswith("-"):
                    classe = "sx-flag"
                elif re.fullmatch(r"\d+(\.\d+)?", t):
                    classe = "sx-num"
            partes.append(f'<span class="{classe}">{escape(t)}</span>' if classe else escape(t))
        linhas.append("".join(partes))
    return "\n".join(linhas)


def comando(texto: str, titulo: str = "") -> str:
    """Bloco de terminal: três pontos e botão de copiar na barra, título opcional."""
    rotulo = f'<span class="codigo-titulo">{escape(titulo)}</span>' if titulo else ""
    return (f'<figure class="codigo terminal"><figcaption class="codigo-barra"><span class="pontos" aria-hidden="true"></span>'
            f'{rotulo}<button class="copiar" type="button" aria-label="Copiar comandos" title="Copiar">{ICONE_COPIAR}</button>'
            f'</figcaption><pre><code>{realcar_shell(texto)}</code></pre></figure>')


def codigo(texto: str, arquivo: str) -> str:
    """Bloco de código com o arquivo na barra; comentários e "..." (o que já está no arquivo) esmaecidos."""
    linhas = "\n".join(f'<span class="sx-com">{escape(l)}</span>' if l.strip() == "..." or l.lstrip().startswith("#") else escape(l)
                       for l in texto.split("\n"))
    return (f'<figure class="codigo"><figcaption class="codigo-barra"><span class="codigo-titulo">{escape(arquivo)}</span>'
            f'<button class="copiar" type="button" aria-label="Copiar código" title="Copiar">{ICONE_COPIAR}</button>'
            f'</figcaption><pre><code>{linhas}</code></pre></figure>')


def saida(texto: str, titulo: str = "Saída esperada") -> str:
    corpo = re.sub(r"\[OK\]", '<span class="sx-ok">[OK]</span>', escape(texto))
    return (f'<figure class="codigo saida"><figcaption class="codigo-barra"><span class="codigo-titulo">{escape(titulo)}</span>'
            f'</figcaption><pre><code>{corpo}</code></pre></figure>')


def tem_material(aula: dict) -> bool:
    return bool(aula.get("pasta") and (aula.get("apresentacao") or aula.get("antes")))


def publicavel(aula: dict) -> bool:
    return tem_material(aula) and (PREVIA or not aula.get("rascunho"))


def gerar_indice(curso: dict) -> str:
    itens = []
    for aula in curso["aulas"]:
        miolo = (f'<span class="data">{data_curta(aula["data"])}</span>'
                 f'<span><h3>{escape(aula["titulo"])}</h3><span class="sub">{escape(aula["subtitulo"])}</span></span>')
        if publicavel(aula):
            estado = "rascunho →" if aula.get("rascunho") else "abrir →"
            itens.append(f'<li class="aula"><a href="aulas/{aula["slug"]}/">{miolo}<span class="estado">{estado}</span></a></li>')
        else:
            itens.append(f'<li class="aula"><div>{miolo}<span class="estado">em breve</span></div></li>')
    corpo = f"""<section class="secao">
<p class="rotulo">{escape(curso['instituicao'])} · {escape(curso['professor'])}</p>
<h1>{escape(curso['titulo'])}</h1>
<p>{escape(curso['descricao'])}</p>
</section>
<section class="secao">
<h2>Aulas</h2>
<ul class="aulas">
{chr(10).join(itens)}
</ul>
</section>"""
    return pagina(curso, curso["titulo"], corpo, "")


def objetivos(aula: dict) -> str:
    """Objetivos de aprendizagem como lista discreta dentro da introdução da aula."""
    if not aula.get("objetivos"):
        return ""
    itens = "".join(f"<li>{inline(o)}</li>" for o in aula["objetivos"])
    return f'<ul class="objetivos" aria-label="Objetivos de aprendizagem">{itens}</ul>'


def gerar_aula(curso: dict, aula: dict) -> str:
    partes = [f"""<section class="secao">
<p class="rotulo">{data_curta(aula['data'])} · {escape(aula['horario'])}</p>
<h1>{escape(aula['titulo'])}</h1>
<p>{escape(aula['subtitulo'])}</p>
{f"<p>{escape(aula['proposito'])}</p>" if aula.get('proposito') else ''}
{f"<p>{escape(aula['resumo'])}</p>" if aula.get('resumo') else ''}
{objetivos(aula)}
</section>"""]
    if aula.get("apresentacao"):
        partes.append(f"""<section class="secao">
<a class="cartao" href="apresentacao.html"{NOVA_ABA}><span><h3>Apresentação</h3><p>Abre no navegador · setas do teclado para navegar</p></span><span class="seta">→</span></a>
</section>""")
    for campo, titulo in (("antes", "Antes da aula"), ("apoio", "Material de apoio")):
        if not aula.get(campo):
            continue
        itens = "".join(
            f'<li><a href="{escape(a["link"])}"{NOVA_ABA}>{escape(a["rotulo"])}</a><span class="rotulo">{escape(a["tipo"])}</span></li>'
            if a.get("link") else
            f'<li><a href="{escape(a["arquivo"])}" download{NOVA_ABA}>{escape(a["rotulo"])}</a><span class="rotulo">{escape(a["tipo"])}</span></li>'
            for a in aula[campo])
        partes.append(f'<section class="secao"><h2>{titulo}</h2><ul class="arquivos">{itens}</ul></section>')
    if aula.get("laboratorio"):
        repo = curso["repositorio"]
        pasta = repo.rstrip("/").rsplit("/", 1)[-1]
        partes.append(f"""<section class="secao">
<h2>Laboratório</h2>
<p>Clone o repositório na sua máquina e entre na pasta do laboratório. Os próximos passos estão na preparação do ambiente.</p>
{comando(f"git clone {repo}.git{chr(10)}cd {pasta}/playground")}
</section>""")
    return pagina(curso, f"{aula['titulo']} · {curso['instituicao']}", "\n".join(partes), "../../")


SELETOR = """<script>
/* Seletor de versão (como as abas do Starlight): mostra só os trechos da versão escolhida.
   A escolha vem de ?versao=, senão da última escolha neste navegador, senão da primeira versão. */
(() => {
  const raiz = document.documentElement, botoes = [...document.querySelectorAll(".seletor button")];
  const ids = botoes.map(b => b.dataset.v), CHAVE = "variante-guia";
  const ler = () => { try { return localStorage.getItem(CHAVE); } catch (e) { return null; } };
  const escolher = (v, guardar) => {
    raiz.dataset.variante = v;
    botoes.forEach(b => b.setAttribute("aria-selected", b.dataset.v === v ? "true" : "false"));
    if (guardar) { try { localStorage.setItem(CHAVE, v); } catch (e) {} history.replaceState(null, "", "?versao=" + v + location.hash); }
  };
  const pedida = new URLSearchParams(location.search).get("versao");
  escolher([pedida, ler()].find(v => ids.includes(v)) || ids[0], false);
  botoes.forEach(b => b.addEventListener("click", () => escolher(b.dataset.v, true)));
})();
</script>"""


def gerar_preparacao(curso: dict, aula: dict, prep: dict) -> str:
    """Passo a passo no padrão Steps do Starlight: círculos numerados ligados por uma linha.

    Com "variantes" ([{"id", "rotulo"}], por exemplo uma versão simplificada e uma estendida), a página ganha um
    seletor ao lado do título. Um passo com "so": id só aparece naquela variante (a numeração se ajusta); um passo com
    "variantes": {id: {campos}} troca esses campos conforme a variante; um problema com um terceiro item (o id) só
    aparece naquela variante. O resumo também aceita "variantes": {id: texto}."""
    variantes = prep.get("variantes", [])

    def por_variante(gerar, dados: dict) -> str:
        """Gera o trecho uma vez, ou uma vez por variante quando ele muda com a variante."""
        if not (variantes and "variantes" in dados):
            return gerar(dados)
        return "".join(f'<div class="variante" data-variante="{escape(v["id"])}">'
                       f'{gerar({**dados, **dados["variantes"].get(v["id"], {})})}</div>' for v in variantes)

    def gerar_passo(passo: dict) -> str:
        miolo = [f'<h2>{escape(passo["titulo"])}</h2>']
        textos = passo.get("texto", [])
        if len(textos) > 1:
            miolo.append('<ul class="lista">' + "".join(f"<li>{inline(t)}</li>" for t in textos) + "</ul>")
        elif textos:
            miolo.append(f"<p>{inline(textos[0])}</p>")
        # O arquivo vem antes dos comandos: primeiro se escreve, depois se roda.
        if passo.get("codigo"):
            miolo.append(codigo(passo["codigo"], passo.get("arquivo", "")))
        if passo.get("comandos"):
            miolo.append(comando(passo["comandos"]))
        if passo.get("saida"):
            miolo.append(saida(passo["saida"]))
        miolo += [f"<p>{inline(t)}</p>" for t in passo.get("depois", [])]
        if passo.get("aviso"):
            miolo.append(f'<p class="aviso"><strong>Atenção</strong> {inline(passo["aviso"])}</p>')
        return "".join(miolo)

    seletor, estilo = "", ""
    if variantes:
        botoes = "".join(f'<button type="button" role="tab" data-v="{escape(v["id"])}" aria-selected="{"true" if k == 0 else "false"}">'
                         f'{escape(v["rotulo"])}</button>' for k, v in enumerate(variantes))
        seletor = f'<div class="seletor" role="tablist" aria-label="Versão">{botoes}</div>'
        primeira = escape(variantes[0]["id"])
        regras = "".join(f'html[data-variante="{escape(v["id"])}"] .variante[data-variante="{escape(v["id"])}"] {{ display: block; }}' for v in variantes)
        # A linha que liga os passos para no último passo visível de cada variante.
        ultimos = "".join(
            f'html[data-variante="{escape(v["id"])}"] #passo-{n}::after{", html:not([data-variante]) #passo-" + str(n) + "::after" if k == 0 else ""} {{ display: none; }}'
            for k, v in enumerate(variantes)
            for n in [max(i for i, p in enumerate(prep["passos"], 1) if p.get("so") in (None, v["id"]))])
        estilo = (f'<style>.variante {{ display: none; }} html:not([data-variante]) .variante[data-variante="{primeira}"] {{ display: block; }}'
                  f'{regras}{ultimos}</style>')
    resumo = prep["resumo"]
    resumo_html = por_variante(lambda d: f"<p>{inline(d['resumo'])}</p>",
                               {"resumo": resumo} if isinstance(resumo, str) else
                               {"resumo": "", "variantes": {k: {"resumo": t} for k, t in resumo.items()}})
    topo = f"""<section class="secao">
<p class="rotulo"><a href="../">{escape(aula['titulo'])}</a> · {data_curta(aula['data'])}</p>
<div class="titulo-guia"><h1>{escape(prep['titulo'])}</h1>{seletor}</div>
{resumo_html}
{f"<p>{inline(prep['contexto'])}</p>" if prep.get('contexto') else ''}
</section>"""
    etapas = []
    for n, passo in enumerate(prep["passos"], 1):
        so = f' variante" data-variante="{escape(passo["so"])}' if passo.get("so") else ""
        etapas.append(f'<li class="etapa{so}" id="passo-{n}">{por_variante(gerar_passo, passo)}</li>')
    partes = [estilo + topo, f'<section class="secao"><ol class="etapas">{"".join(etapas)}</ol></section>']
    if prep.get("problemas"):
        itens = []
        for problema in prep["problemas"]:
            sintoma, solucao, *so = problema
            item = f'<li><p class="sintoma">{inline(sintoma)}</p><p>{inline(solucao)}</p></li>'
            itens.append(item.replace("<li>", f'<li class="variante" data-variante="{escape(so[0])}">', 1) if so else item)
        fecho = f'<p class="rotulo">{inline(prep["fechamento"])}</p>' if prep.get("fechamento") else ""
        partes.append(f'<section class="secao"><h2>Se algo der errado</h2><ul class="problemas">{"".join(itens)}</ul>{fecho}</section>')
    if prep.get("dia_da_aula"):
        partes.append(f'<section class="secao"><h2>No dia da aula</h2>{comando(prep["dia_da_aula"])}</section>')
    if variantes:
        partes.append(SELETOR)
    return pagina(curso, f"{prep['titulo']} · {aula['titulo']}", "\n".join(partes), "../../../")


def servir(porta: int) -> None:
    manipulador = partial(http.server.SimpleHTTPRequestHandler, directory=str(SAIDA))
    with http.server.ThreadingHTTPServer(("127.0.0.1", porta), manipulador) as servidor:
        print(f"prévia em http://localhost:{porta}/  (Ctrl+C para parar)")
        servidor.serve_forever()


def main() -> None:
    global PREVIA
    parser = argparse.ArgumentParser(description="Gera o site do curso em _site/.")
    parser.add_argument("--previa", action="store_true", help="inclui rascunhos e serve o site localmente")
    parser.add_argument("--porta", type=int, default=8000)
    args = parser.parse_args()
    PREVIA = args.previa
    curso = json.loads((RAIZ / "curso.json").read_text(encoding="utf-8"))
    if SAIDA.exists():
        shutil.rmtree(SAIDA)
    SAIDA.mkdir()
    shutil.copy(RAIZ / "site" / "estilo.css", SAIDA / "estilo.css")
    (SAIDA / ".nojekyll").touch()
    (SAIDA / "index.html").write_text(com_portao(gerar_indice(curso), curso), encoding="utf-8")
    for aula in curso["aulas"]:
        if not publicavel(aula):
            continue
        origem = RAIZ / aula["pasta"]
        destino = SAIDA / "aulas" / aula["slug"]
        destino.mkdir(parents=True)
        if aula.get("apresentacao"):
            shutil.copy(origem / aula["apresentacao"], destino / "apresentacao.html")
        for item in aula.get("antes", []) + aula.get("apoio", []):
            if item.get("arquivo"):
                shutil.copy(origem / item["arquivo"], destino / Path(item["arquivo"]).name)
        for guia in sorted(origem.glob("*.json")):
            prep = json.loads(guia.read_text(encoding="utf-8"))
            (destino / guia.stem).mkdir()
            (destino / guia.stem / "index.html").write_text(gerar_preparacao(curso, aula, prep), encoding="utf-8")
        for html in destino.rglob("*.html"):
            html.write_text(com_portao(html.read_text(encoding="utf-8"), curso), encoding="utf-8")
        (destino / "index.html").write_text(com_portao(gerar_aula(curso, aula), curso), encoding="utf-8")
    print(f"site gerado em {SAIDA}")
    if PREVIA:
        servir(args.porta)


if __name__ == "__main__":
    main()
