import json
import os
import random
import re
import time
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
INTERVALO = 3600
ARQUIVO_VISTOS = Path("vistos.json")

BUSCAS = [
    "lote jogos ps3",
    "jogos ps3",
    "minecraft ps3",
    "dantes inferno ps3",
    "god of war ps3",
]

SITES = {
    "OLX": ("https://www.olx.com.br/brasil?q={}&sf=1", r"olx\.com\.br/.+-\d{8,}"),
    "Enjoei": ("https://www.enjoei.com.br/s?q={}", r"enjoei\.com\.br/p/"),
}

ALVOS = {
    "Minecraft": r"minecraft",
    "Dante's Inferno": r"dante ?s? inferno",
    "God of War Collection": r"(god of war|gow) collection",
    "God of War Saga": r"(god of war|gow) saga|saga (do )?(god of war|gow)",
    "God of War Ascension": r"(god of war|gow) as[cs]?en[cst]ion",
}

LOTE = r"\b(lote|jogos|kit|combo|pacote)\b"


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texto).split())


def analisar(texto):
    t = normalizar(texto)
    achados = [nome for nome, padrao in ALVOS.items() if re.search(padrao, t)]
    eh_lote = bool(re.search(LOTE, t)) or len(achados) >= 2
    eh_ps3 = bool(re.search(r"\b(ps ?3|playstation 3)\b", t))
    return achados, eh_lote, eh_ps3


def carregar_vistos():
    if ARQUIVO_VISTOS.exists():
        return set(json.loads(ARQUIVO_VISTOS.read_text()))
    return set()


def coletar(pagina, site, busca):
    modelo, padrao = SITES[site]
    pagina.goto(modelo.format(urllib.parse.quote_plus(busca)), wait_until="domcontentloaded", timeout=60000)
    pagina.wait_for_timeout(5000)
    for _ in range(4):
        pagina.mouse.wheel(0, 3000)
        pagina.wait_for_timeout(1000)
    itens = pagina.eval_on_selector_all(
        "a[href]",
        """links => links.map(a => {
            const card = a.closest('section, li, article') || a.parentElement;
            return [a.href, [a.title, a.innerText, card.innerText].join(' ').slice(0, 500)];
        })""",
    )
    return {url.split("?")[0]: texto for url, texto in itens if re.search(padrao, url)}


def ler_anuncio(pagina, url):
    pagina.goto(url, wait_until="domcontentloaded", timeout=60000)
    pagina.wait_for_timeout(3000)
    return pagina.evaluate(
        """() => {
            const meta = document.querySelector('meta[property="og:description"], meta[name="description"]');
            const bloco = document.querySelector('[data-section="description"], [class*="description"]');
            return [document.title, meta ? meta.content : '', bloco ? bloco.innerText : ''].join(' ');
        }"""
    )


def avisar(mensagem, url):
    print(mensagem, flush=True)
    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
        dados = urllib.parse.urlencode({"chat_id": TELEGRAM_CHAT_ID, "text": mensagem}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage", dados, timeout=30)
    else:
        webbrowser.open(url)


def rodada(pagina, vistos):
    for site in SITES:
        anuncios = {}
        for busca in BUSCAS:
            try:
                anuncios.update(coletar(pagina, site, busca))
            except Exception as erro:
                print(f"{site} / {busca}: {erro}")
            time.sleep(random.uniform(3, 8))
        print(f"{site}: {len(anuncios)} anuncios encontrados")
        if not anuncios:
            print(f"{site}: nada lido, possivel bloqueio ou mudanca no site")
        for url, resumo in anuncios.items():
            if url in vistos:
                continue
            slug = url.rsplit("/", 1)[-1]
            achados, eh_lote, eh_ps3 = analisar(f"{slug} {resumo}")
            if not (achados or (eh_lote and eh_ps3)):
                vistos.add(url)
                continue
            try:
                completo = ler_anuncio(pagina, url)
                achados, eh_lote, eh_ps3 = analisar(f"{slug} {completo}")
                if achados and eh_lote and eh_ps3:
                    preco = re.search(r"R\$\s?[\d.,]+", resumo)
                    avisar(f"{site} | {', '.join(achados)} | {preco.group() if preco else 'preco ?'}\n{url}", url)
                vistos.add(url)
            except Exception as erro:
                print(f"Falha em {url}: {erro}")
            time.sleep(random.uniform(2, 5))
        ARQUIVO_VISTOS.write_text(json.dumps(sorted(vistos)))


def main():
    from playwright.sync_api import sync_playwright

    vistos = carregar_vistos()
    with sync_playwright() as p:
        while True:
            try:
                navegador = p.chromium.launch(headless=False)
                rodada(navegador.new_page(locale="pt-BR"), vistos)
                navegador.close()
            except Exception as erro:
                print(f"Erro na rodada: {erro}")
            if os.getenv("UMA_VEZ"):
                break
            print(f"Proxima busca em {INTERVALO // 60} min")
            time.sleep(INTERVALO)


if __name__ == "__main__":
    main()
