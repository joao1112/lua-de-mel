"""Robo do grupo PROMO RESORTS. Separado do robo de lua de mel (central.py), que nao e alterado.

  resorts.py --auto   agendamento: pesquisa um pouco em cada janela (e tudo o que falta na primeira vez)
  resorts.py --site   so remonta as paginas e o propostas.json, sem pesquisar

Usa de central.py so as funcoes de consulta. Precos, estado e paginas ficam em resorts/ e em site/resorts/.
Os contadores de consultas gratuitas (uso.json e google_uso.json) sao os mesmos, porque a chave e a mesma.
"""
import base64
import calendar
import html
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

sys.dont_write_bytecode = True
import central as c  # noqa: E402

PASTA = Path(__file__).resolve().parent
DADOS = PASTA / "resorts"
SAIDA = PASTA / "site" / "resorts"
c.PRECOS, c.HISTORICO = DADOS / "precos.json", DADOS / "historico.json"
c.REGISTRO, c.SITE = DADOS / "registro.txt", SAIDA
ESTADO, HOTEIS = DADOS / "estado.json", DADOS / "hoteis.json"
VALE_HOTEL, VALE_VOO = timedelta(days=16), timedelta(days=12)
e = lambda x: html.escape(str(x), quote=True)


def simples(texto):
    return "".join(k for k in unicodedata.normalize("NFD", str(texto).lower()) if not unicodedata.combining(k))


def noites(config):
    return (datetime.fromisoformat(config["volta"]) - datetime.fromisoformat(config["ida"])).days


def idade(item):
    return c.agora() - datetime.fromisoformat(item["quando"]) if item else timedelta(days=9999)


# ---------- resorts (Google Hoteis) ----------

def periodo_google(ida, volta):
    """Parametro de datas do Google Hoteis, para o link ja abrir no periodo certo."""
    bloco = lambda n, b: bytes([n, len(b)]) + b
    dia = lambda t: b"\x08" + bytes([t.year & 127 | 128, t.year >> 7]) + b"\x10" + bytes([t.month]) + b"\x18" + bytes([t.day])
    datas = bloco(0x0A, dia(ida)) + bloco(0x12, dia(volta)) + b"\x18" + bytes([(volta - ida).days])
    corpo = (bytes.fromhex("0801120a0a0208030a0208031000") + bloco(0x1A, bloco(0x12, bloco(0x12, datas) + b"\x32\x02\x10\x00"))
             + bytes.fromhex("2a070a053a0342524c"))
    return base64.urlsafe_b64encode(corpo).decode().rstrip("=")

def cabe_no_mes():
    """Deixa reservadas as 6 consultas por dia do robo de lua de mel ate o fim do mes."""
    hoje = c.agora()
    resto = calendar.monthrange(hoje.year, hoje.month)[1] - hoje.day + 1
    return c.ler(c.USO_GOOGLE, {}).get(f"{hoje:%Y-%m}", 0) + 6 * resto < 236


def da_booking(h):
    """Total na Booking para as datas. So vale a Booking: revendas desconhecidas mostram preco baixo demais."""
    for k in (h.get("featured_prices") or []) + (h.get("prices") or []):
        total = (k.get("total_rate") or {}).get("extracted_lowest")
        if "booking" in str(k.get("source")).lower() and isinstance(total, (int, float)):
            return total
    return None


def pesquisar_resorts(lista, hoteis, config):
    """Atualiza o preco. Abaixo de 85% do preco conferido com refeicoes, desconfia de diaria sem refeicao e ignora."""
    if not os.environ.get("SERPAPI_KEY", "").strip():
        raise c.Parar("Falta a chave SERPAPI_KEY.")
    for r in lista:
        item = hoteis.setdefault(r["slug"], {})
        item["tentado"] = c.agora().isoformat()
        datas = {"q": f"{r['busca']}, Brasil", "check_in_date": config["ida"], "check_out_date": r["volta"]}
        total = None
        for _ in range(2):
            if not cabe_no_mes():
                raise c.Parar("Consultas gratuitas do mês reservadas para a lua de mel.")
            resposta = c.google("google_hotels", {**datas, **({"property_token": item["token"]} if item.get("token") else {})})
            certos = [h for h in ([resposta] if resposta.get("name") else []) + list(resposta.get("properties") or [])
                      if re.search(r["chave"], simples(h.get("name")))]
            if not certos:
                break
            total, novo = da_booking(certos[0]), not item.get("token")
            item["token"] = certos[0].get("property_token") or item.get("token")
            if total or not novo or not item["token"]:
                break
        if total and total >= 0.85 * r["inicial"]["total"]:
            item["preco"] = {"total": total, "quando": c.agora().isoformat()}
        else:
            c.registrar(f"{r['slug']}: sem preço novo ({total})")
        c.salvar(HOTEIS, hoteis)


def preco_atual(r, hoteis):
    return {**r["inicial"], **(hoteis.get(r["slug"], {}).get("preco") or {})}


# ---------- textos e paginas ----------

def conta(r, hotel, voo, config):
    transporte = r["carro"] or 2 * r["transfer"] + config["ida_ao_aeroporto"] + 70 + r["extra"]
    return hotel["total"] + (voo["preco"] if voo else 0) + transporte, transporte


def trecho(voo, nome):
    k = (voo.get("trajeto") or {}).get(nome)
    if not k:
        return "horário no site"
    seguinte = " (dia seguinte)" if k["chega"][:10] > k["sai"][:10] else ""
    paradas = {0: "direto", 1: "1 parada"}.get(k["paradas"], f"{k['paradas']} paradas")
    return f"{k['de']} {k['sai'][11:16]} → {k['para']} {k['chega'][11:16]}{seguinte}, {paradas}"


def nota(hotel):
    if not hotel.get("nota"):
        return ""
    n = f"nota {hotel['nota']:.1f}".replace(".", ",")
    if hotel.get("avaliacoes"):
        n += ", " + f"{hotel['avaliacoes']:,}".replace(",", ".") + " avaliações"
    return f" ({n})"


def texto_da_proposta(r, hotel, voo, config, endereco):
    ida, volta = datetime.fromisoformat(config["ida"]), datetime.fromisoformat(r["volta"])
    total, transporte = conta(r, hotel, voo, config)
    passa = total - config["orcamento"]
    selo = f"✅ Cabe nos {c.reais(config['orcamento'])}" if passa <= 0 else f"⚠️ Passa {c.reais(passa)} dos {c.reais(config['orcamento'])}"
    tudo = r["regime"] == "tudo"
    if voo:
        cias = list(dict.fromkeys("LATAM" if "latam" in k.lower() else "GOL" if k.lower().startswith("gol") else "Azul" if k.lower().startswith("azul") else k
                                  for k in voo.get("companhias", [])))
        chegar = ["✈️ *Passagem de ida e volta*", f"Ida {ida:%d/%m}: {trecho(voo, 'ida')}", f"Volta {volta:%d/%m}: {trecho(voo, 'volta')}",
                  f"{c.reais(voo['preco'])} o casal" + (", " + " e ".join(cias) if cias else ""), f"🎫 Comprar: {endereco}/resorts/voo/{r['slug']}.html"]
        visto = f"Passagem vista em {datetime.fromisoformat(voo['quando']):%d/%m/%Y} e resort em"
    else:
        chegar = ["🚗 *Indo de carro, sem passagem*", f"Ida {ida:%d/%m} e volta {volta:%d/%m}, {r['chegada'].replace(', de carro', '')}",
                  f"{c.reais(transporte)} de combustível e pedágio, estimado"]
        visto = "Hotel visto em"
    linhas = [
        f"🇧🇷 *{r['nome']}*", f"_{r['frase']}_", f"📍 {r['lugar']}", "", *chegar, "",
        f"🏨 *{'Tudo incluso, com bebida' if tudo else 'Café, almoço e jantar inclusos'}*{nota(hotel)}",
        f"{c.reais(hotel['total'])} por {(volta - ida).days} noites, com piscina", *([] if tudo else ["🥤 Bebidas à parte"]),
        f"🛏️ Reservar: {endereco}/resorts/hotel/{r['slug']}.html", "",
        "🌴 *O que aproveitar lá*", *["• " + k for k in r["fazer"][:3]], "",
        *([f"🚗 Transfer e outros: {c.reais(transporte)}", ""] if voo else []),
        f"💰 *Total do casal: {c.reais(total)}*", selo, "",
        f"📸 Fotos e roteiro: {endereco}/resorts/ofertas/{r['slug']}.html", "",
        f"_{visto} {datetime.fromisoformat(hotel['quando']):%d/%m/%Y}, na Booking. {'Transfer é estimativa. ' if voo else ''}"
        f"Confirme as refeições ao reservar. Foto da região: {r['foto']['autor']}, {r['foto']['licenca']}._"]
    return total, "\n".join(linhas)


def pagina(caminho, titulo, corpo, cabeca=""):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="robots" content="noindex">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="../../estilo.css">'
        f"<title>{e(titulo)}</title>{cabeca}</head><body>{corpo}</body></html>", encoding="utf-8")


def direto(pasta, r, titulo, url, site):
    pagina(SAIDA / pasta / f"{r['slug']}.html", titulo,
           f'<p class="espera">Abrindo {e(site)}… <a href="{e(url)}">Toque aqui se não abrir</a></p>',
           f'<meta http-equiv="refresh" content="0;url={e(url)}">')


def paginas(r, hotel, voo, rota, config, endereco):
    direto("hotel", r, f"{r['nome']}, {r['lugar']}",
           f"https://www.booking.com/hotel/br/{r['booking']}.pt-br.html?checkin={config['ida']}&checkout={r['volta']}"
           "&group_adults=2&no_rooms=1&group_children=0&selected_currency=BRL", "Booking.com")
    titulo = f"Passagem de ida e volta para {r['nome']}"
    if not voo:
        direto("voo", r, f"Caminho até {r['nome']}", mapa(r), "Google Maps")
    else:
        lista = c.compras(voo, config)
        if len(lista) == 2:
            botoes = "".join(f'<p><a class="botao" href="{e(u)}">{n}. Comprar a {lado} na {e(s)}</a></p>' for n, (lado, s, u) in enumerate(lista, 1))
            pagina(SAIDA / "voo" / f"{r['slug']}.html", titulo, f'<main class="miolo envio"><h1>{e(titulo)}</h1>'
                   f"<p>O menor preço vem de duas compras separadas: a ida e a volta. Compre as duas para garantir a viagem.</p>{botoes}</main>")
        else:
            a, b = rota.split("-")
            _, site, url = lista[0] if lista else (
                "", "Kayak", f"https://www.kayak.com.br/flights/{a}-{b}/{config['ida']}/{config['volta']}/2adults?sort=price_a")
            direto("voo", r, titulo, url, site)
    foto = f"{endereco}/resorts/fotos/{r['slug']}.jpg"
    casca(SAIDA / "ofertas" / f"{r['slug']}.html", r["nome"], r["nome"], r["frase"], foto, "../",
          f' data-pagina="destino" data-id="{e(r["slug"])}"')


def mapa(r):
    return "https://www.google.com/maps/dir/?api=1&origin=" + quote("Taubaté, SP") + "&destination=" + quote(f"{r['nome']}, {r['lugar']}")


def casca(caminho, titulo, chamada, frase, foto, base, corpo):
    """Pagina vazia: quem desenha e o app.js, igual ao site de casamento."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(
        f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">{f"<base href={chr(34)}{base}{chr(34)}>" if base else ""}'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
        f'<title>{e(titulo)}</title><meta property="og:type" content="website"><meta property="og:title" content="{e(chamada)}">'
        f'<meta property="og:description" content="{e(frase)}"><meta property="og:image" content="{e(foto)}">'
        f'<link rel="stylesheet" href="../estilo.css"></head><body{corpo}><div id="app"><p class="espera">Carregando a viagem…</p></div>'
        '<script src="dados.js"></script><script src="app.js"></script></body></html>', encoding="utf-8")


def dados_do_site(resorts, voos, hoteis, prontas, config, endereco):
    lista = []
    for r in resorts:
        if r["slug"] not in prontas:
            continue
        h = preco_atual(r, hoteis)
        dias = (datetime.fromisoformat(r["volta"]) - datetime.fromisoformat(config["ida"])).days
        lista.append({**{k: r[k] for k in ("slug", "nome", "pais", "regiao", "frase", "clima", "chuva", "dica", "fazer", "dias", "documentos",
                                            "extra", "chegada", "foto", "piscina", "regime", "carro", "volta")}, "mapa": mapa(r),
                      "aeroportos": [k for k in r["aeroportos"] if k in voos], "noites": dias, "diaria": [h["total"] / dias] * 2,
                      "transporte": [2 * r["transfer"]] * 2, "texto": prontas[r["slug"]]["texto"],
                      "hotel": {"nome": r["nome"], "nota": f"{h['nota']:.1f}".replace(".", ",") if h.get("nota") else "",
                                "avaliacoes": h.get("avaliacoes"), "total": h["total"], "fonte": "Booking.com",
                                "visto": f"{datetime.fromisoformat(h['quando']):%d/%m/%Y}"}})
    limpos = {k: {"preco": p["preco"], "quando": p["quando"], "companhias": p.get("companhias", []),
                  "compra": [x[1] for x in c.compras(p, config)], "trajeto": p.get("trajeto") or {}, "outros": [],
                  "antes": []} for k, p in voos.items()}
    publico = {**{k: config[k] for k in ("ida", "volta", "orcamento", "cidade_origem", "ida_ao_aeroporto")}, "endereco": endereco + "/resorts"}
    texto = c.json.dumps({"config": publico, "destinos": lista, "precos": limpos, "atualizado": c.agora().isoformat()}, ensure_ascii=False)
    texto = texto.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    (SAIDA / "dados.js").write_text("window.DADOS = " + texto + ";\n", encoding="utf-8")
    casca(SAIDA / "index.html", "Promo Resorts", "Promo Resorts: tudo incluso", "Fotos, roteiro, passagem, resort e o valor total de cada viagem.",
          f"{endereco}/resorts/fotos/marsol.jpg", "", "")


def montar(resorts, voos, hoteis, config):
    endereco = (os.environ.get("SITE_URL", "").strip() or "https://joao1112.github.io/lua-de-mel").rstrip("/")
    prontas, fora = {}, {}
    for r in resorts:
        hotel = preco_atual(r, hoteis)
        rotas = [k for k in r["aeroportos"] if k in voos and idade(voos[k]) <= VALE_VOO]
        if idade(hotel) > VALE_HOTEL or not (rotas or r["carro"]) or not r["foto"].get("local"):
            fora[r["slug"]] = "preço antigo" if idade(hotel) > VALE_HOTEL else "sem passagem" if not (rotas or r["carro"]) else "sem foto"
            continue
        rota = min(rotas, key=lambda k: voos[k]["preco"]) if rotas else None
        voo = voos[rota] if rota else None
        total, texto = texto_da_proposta(r, hotel, voo, config, endereco)
        paginas(r, hotel, voo, rota, config, endereco)
        prontas[r["slug"]] = {"nome": r["nome"], "lugar": r["lugar"], "total": round(total), "foto": f"site/resorts/fotos/{r['slug']}.jpg",
                              "resort_visto": hotel["quando"], "voo_visto": voo["quando"] if voo else None, "texto": texto,
                              "enviar": total <= config["teto_de_envio"]}
    dados_do_site(resorts, voos, hoteis, prontas, config, endereco)
    c.salvar(SAIDA / "propostas.json", {"teto_de_envio": config["teto_de_envio"], "atualizado": c.agora().isoformat(), "fora": fora, "propostas": prontas})
    return prontas, fora


# ---------- rotina ----------

def principal():
    config, resorts = c.ler(DADOS / "config.json", None), c.ler(DADOS / "resorts.json", None)
    voos, hoteis = c.ler(c.PRECOS, {}), c.ler(HOTEIS, {})
    voos = {k: v for k, v in voos.items() if ((v.get("trajeto") or {}).get("volta") or {}).get("sai", "")[:10] == config["volta"]}
    SAIDA.mkdir(parents=True, exist_ok=True)
    if "--auto" in sys.argv:
        janela = c.janela_atual(config, c.agora())
        rotas = list(dict.fromkeys(k for r in resorts for k in r["aeroportos"]))
        tentou = c.ler(ESTADO, {}).get("tentou", {})
        tentou = {k: v for k, v in tentou.items() if c.ler(ESTADO, {}).get("volta") == config["volta"]}
        nunca_voo = [k for k in rotas if k not in voos and k not in tentou]
        nova = janela and c.ler(ESTADO, {}).get("ultima_janela") != janela
        if nova or nunca_voo:
            hora = lambda k: max(tentou.get(k, ""), (voos.get(k) or {}).get("quando", ""))
            busca_voo = nunca_voo or sorted(rotas, key=hora)[:config["voos_por_janela"] if nova else 0]
            busca_hotel = sorted(resorts, key=lambda r: hoteis.get(r["slug"], {}).get("tentado", ""))[:config["hoteis_por_janela"] if nova else 0]
            try:
                if busca_voo:
                    c.ler_chave(True)
                    c.pesquisar(busca_voo, voos, config, False)
                    tentou.update({k: c.agora().isoformat() for k in busca_voo})
            except c.Parar as motivo:
                c.registrar(str(motivo))
                print(motivo)
            try:
                if busca_hotel:
                    pesquisar_resorts(busca_hotel, hoteis, config)
            except c.Parar as motivo:
                c.registrar(str(motivo))
                print(motivo)
            c.salvar(ESTADO, {"ultima_janela": janela or c.ler(ESTADO, {}).get("ultima_janela"), "tentou": tentou, "volta": config["volta"]})
        else:
            print("Nada para pesquisar agora.")
    c.salvar(c.PRECOS, voos)
    c.baixar_fotos(resorts)
    prontas, fora = montar(resorts, voos, hoteis, config)
    c.registrar(f"{len(prontas)} resorts prontos; fora: {fora}")
    print(f"{len(prontas)} resorts prontos. Fora: {fora}")


if __name__ == "__main__":
    principal()
