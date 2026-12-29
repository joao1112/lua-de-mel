"""Central de Lua de Mel.

Clique duas vezes em INICIAR.bat, ou abra esta pasta no VS Code e aperte Run.

  central.py             pesquisa o que falta e abre o site
  central.py --auto      usado pelo agendamento: respeita as janelas de horario
  central.py --agora     pesquisa ja o que falta, sem abrir janela (nuvem)
  central.py --site      so remonta o site, sem pesquisar
  central.py --publicar  prepara a pasta para o GitHub, sem a chave
  central.py --agendar   liga a pesquisa automatica das 10h e das 16h
  central.py --desligar  desliga a pesquisa automatica
"""
import getpass
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

PASTA = Path(__file__).resolve().parent
SITE = PASTA / "site"
CHAVE = PASTA / "chave_ignav.txt"
USO = PASTA / "uso.json"
PRECOS = PASTA / "precos.json"
HISTORICO = PASTA / "historico.json"
ESTADO = PASTA / "estado.json"
REGISTRO = PASTA / "registro.txt"
HOTEIS = PASTA / "hoteis.json"
VISTOS_GOOGLE = PASTA / "google_vistos.json"
USO_GOOGLE = PASTA / "google_uso.json"
API = "https://ignav.com/api/fares/"
FOTOS = "https://commons.wikimedia.org/wiki/Special:FilePath/"
AGENTE = "central-lua-de-mel/1.0 (projeto pessoal)"
BRASILIA = timezone(timedelta(hours=-3))
TAREFAS = ("Lua de Mel manha", "Lua de Mel tarde")
MAX_LINKS = 5   # por pesquisa automatica

SITES_OFICIAIS = {
    "latamairlines.com": "LATAM", "voegol.com.br": "GOL", "voeazul.com.br": "Azul",
    "aerolineas.com.ar": "Aerolíneas Argentinas", "jetsmart.com": "JetSMART",
    "skyairline.com": "SKY", "avianca.com": "Avianca", "copaair.com": "Copa",
    "aeromexico.com": "Aeroméxico",
}


class Parar(Exception):
    pass


class SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


ABRIR = urllib.request.build_opener(SemRedirecionar()).open


def agora():
    return datetime.now(timezone.utc).astimezone(BRASILIA)


def ler(caminho, padrao):
    if not caminho.exists():
        return padrao
    try:
        return json.loads(caminho.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise Parar(f"O arquivo {caminho.name} está com erro. Me avise antes de continuar.")


def salvar(caminho, dados):
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    temporario.replace(caminho)


def registrar(texto):
    with REGISTRO.open("a", encoding="utf-8") as arquivo:
        arquivo.write(f"{agora():%d/%m/%Y %H:%M} {texto}\n")


# ---------- aproveita o que o teste anterior ja fez ----------

def pastas_antigas():
    vistas, saida = set(), []
    bases = [PASTA, PASTA.parent, PASTA.parent.parent]
    for base in bases:
        for alvo in (base, base / "teste-passagens", base / "teste-passagens" / "teste-passagens"):
            if alvo not in vistas and alvo.is_dir():
                vistas.add(alvo)
                saida.append(alvo)
    return saida


def aproveitar_teste(precos):
    for pasta in pastas_antigas():
        if not CHAVE.exists() and (pasta / CHAVE.name).is_file():
            shutil.copyfile(pasta / CHAVE.name, CHAVE)
            print("Chave da Ignav encontrada e copiada.")
        if pasta != PASTA and (pasta / USO.name).is_file():
            antigo = ler(pasta / USO.name, {}).get("consultas", 0)
            if antigo > ler(USO, {}).get("consultas", 0):
                salvar(USO, {"consultas": antigo})
        for nome in ("resultado.json", "resultado_exterior.json"):
            if not (pasta / nome).is_file():
                continue
            dados = ler(pasta / nome, {})
            try:
                quando = datetime.strptime(dados["gerado_em"], "%d/%m/%Y às %H:%M").replace(tzinfo=BRASILIA)
            except (KeyError, ValueError):
                continue
            for linha in dados.get("linhas", []):
                rota = f"{linha['origem']}-{linha['destino']}"
                if linha.get("adultos") != 2 or not linha.get("preco") or rota in precos:
                    continue
                links = [k for k in linha.get("links", []) if site_oficial(k.get("url", ""))]
                precos[rota] = {"preco": linha["preco"], "quando": quando.isoformat(),
                                "companhias": [],  # o teste antigo listava todas, nao so a mais barata
                                "link": links[0] if links else None}
                anotar_historico(rota, linha["preco"], quando)


# ---------- consulta de passagens ----------

def site_oficial(url):
    try:
        partes = urlsplit(str(url))
        host = (partes.hostname or "").lower().rstrip(".")
        if partes.scheme != "https" or partes.username or partes.password:
            return None
    except ValueError:
        return None
    for dominio, nome in SITES_OFICIAIS.items():
        if host == dominio or host.endswith("." + dominio):
            return nome
    return None


def dentro_da_janela(config, momento):
    hora = momento.strftime("%H:%M")
    return any(inicio <= hora < fim for inicio, fim in config["janelas"])


def janela_atual(config, momento):
    hora = momento.strftime("%H:%M")
    for inicio, fim in config["janelas"]:
        if inicio <= hora < fim:
            return f"{momento:%Y-%m-%d} {inicio}"
    return None


def ler_chave(automatico):
    texto = os.environ.get("IGNAV_KEY", "").strip()
    if texto:
        return texto
    if CHAVE.exists():
        texto = CHAVE.read_text(encoding="utf-8-sig").strip()
        if texto and texto.isascii() and not any(c.isspace() for c in texto):
            return texto
    if automatico:
        raise Parar("Falta o arquivo chave_ignav.txt nesta pasta.")
    print("Cole a chave da Ignav (botão direito) e aperte Enter. Ela não aparece na tela.")
    texto = getpass.getpass("Chave: ").strip()
    if not texto or not texto.isascii() or any(c.isspace() for c in texto):
        raise Parar("Chave vazia ou incompleta. Tente de novo.")
    CHAVE.write_text(texto, encoding="utf-8")
    return texto


def consultar(caminho, corpo, chave, config, automatico):
    if automatico and not dentro_da_janela(config, agora()):
        raise Parar("A janela de pesquisa terminou.")
    usadas = int(ler(USO, {}).get("consultas", 0))
    if usadas >= config["limite_total_de_consultas"]:
        raise Parar("Trava de segurança: limite de consultas gratuitas atingido.")
    salvar(USO, {"consultas": usadas + 1})
    pedido = urllib.request.Request(
        API + caminho, data=json.dumps(corpo).encode("utf-8"), method="POST",
        headers={"X-Api-Key": chave, "Content-Type": "application/json", "User-Agent": AGENTE})
    try:
        with ABRIR(pedido, timeout=30) as resposta:
            return json.load(resposta)
    except urllib.error.HTTPError as erro:
        if erro.code == 401:
            raise Parar("A Ignav recusou a chave. Confira o arquivo chave_ignav.txt.")
        if erro.code == 402:
            raise Parar("As consultas gratuitas acabaram. Nada foi cobrado.")
        if erro.code == 429:
            raise Parar("A Ignav pediu para esperar alguns minutos.")
        registrar(f"{caminho}: erro {erro.code}")
    except (OSError, ValueError) as erro:
        registrar(f"{caminho}: {type(erro).__name__}")
    return None


def valor(item):
    preco = (item or {}).get("price") or {}
    quantia = preco.get("amount")
    if (isinstance(quantia, (int, float)) and quantia > 0
            and preco.get("currency") == "BRL" and preco.get("status") == "verified"):
        return float(quantia)
    return None


def companhias(item):
    nomes = set()
    for lado in ("outbound", "inbound"):
        for trecho in ((item.get(lado) or {}).get("segments") or []):
            nome = trecho.get("marketing_carrier_name")
            if nome:
                nomes.add(str(nome))
    return sorted(nomes)


def trajeto(item):
    """Horarios e voos de ida e de volta, para mostrar no site."""
    saida = {}
    for lado, nome in (("outbound", "ida"), ("inbound", "volta")):
        trechos = (item.get(lado) or {}).get("segments") or []
        if trechos:
            a, b = trechos[0], trechos[-1]
            saida[nome] = {
                "de": str(a.get("departure_airport") or ""), "para": str(b.get("arrival_airport") or ""),
                "sai": str(a.get("departure_time_local") or "")[:16], "chega": str(b.get("arrival_time_local") or "")[:16],
                "paradas": len(trechos) - 1,
                "voos": [f"{k.get('marketing_carrier_code') or ''}{k.get('flight_number') or ''}" for k in trechos]}
    return saida


def anotar_historico(rota, preco, quando):
    dados = ler(HISTORICO, {})
    dados.setdefault(rota, []).append([quando.isoformat(timespec="minutes"), preco])
    salvar(HISTORICO, dados)


def pesquisar(rotas, precos, config, automatico):
    chave = ler_chave(automatico)
    novos = []
    for n, rota in enumerate(rotas, 1):
        origem, destino = rota.split("-")
        print(f"[{n}/{len(rotas)}] Pesquisando {origem} para {destino}...")
        resposta = consultar("round-trip", {
            "origin": origem, "destination": destino, "departure_date": config["ida"],
            "return_date": config["volta"], "adults": config["adultos"],
            "market": "BR", "max_stops": 1}, chave, config, automatico)
        validos = [i for i in (resposta or {}).get("itineraries") or [] if valor(i)]
        if validos:
            melhor = min(validos, key=valor)
            antigo = precos.get(rota) or {}
            precos[rota] = {"preco": valor(melhor), "quando": agora().isoformat(),
                            "companhias": companhias(melhor), "trajeto": trajeto(melhor),
                            "link": antigo.get("link")}
            anotar_historico(rota, valor(melhor), agora())
            salvar(PRECOS, precos)
            if antigo.get("trajeto") != trajeto(melhor):
                precos[rota].pop("link", None)
            elif antigo.get("links"):
                precos[rota]["links"] = antigo["links"]
            if melhor.get("ignav_id") and not compras(precos[rota], config):
                novos.append((valor(melhor), rota, melhor["ignav_id"]))
        elif resposta is not None:
            registrar(f"{rota}: nenhuma tarifa confirmada")
        time.sleep(1)
    for _, rota, codigo in sorted(novos)[:MAX_LINKS if automatico else len(novos)]:
        print(f"Buscando o link oficial de {rota}...")
        resposta = consultar("booking-links", {"ignav_id": codigo}, chave, config, automatico)
        achados = {}
        for grupo in (resposta or {}).get("booking_options") or []:
            for k in grupo.get("links") or []:
                nome = site_oficial(k.get("url"))
                if nome:
                    exato = k.get("specificity") == "exact_flight"
                    if nome not in achados or (exato and not achados[nome]["exato"]):
                        achados[nome] = {"site": nome, "url": k["url"], "exato": exato, "codigo": codigo}
        if achados:
            precos[rota]["links"] = list(achados.values())
            precos[rota]["link"] = max(achados.values(), key=lambda k: k["exato"])
        salvar(PRECOS, precos)
        time.sleep(1)


def idade(precos, rota):
    quando = (precos.get(rota) or {}).get("quando")
    return agora() - datetime.fromisoformat(quando) if quando else timedelta(days=9999)


# ---------- Google Hoteis e Google Voos (segunda fonte, pela SerpApi) ----------

def google(motor, dados):
    chave = os.environ.get("SERPAPI_KEY", "").strip()
    mes, uso = f"{agora():%Y-%m}", ler(USO_GOOGLE, {})
    if uso.get(mes, 0) >= 240:  # o plano gratuito da 250 por mes
        raise Parar("Limite mensal gratuito da segunda fonte atingido.")
    salvar(USO_GOOGLE, {mes: uso.get(mes, 0) + 1})
    campos = {"engine": motor, "hl": "pt-br", "gl": "br", "currency": "BRL", "adults": 2, "api_key": chave, **dados}
    try:
        with ABRIR(urllib.request.Request("https://serpapi.com/search.json?" + urlencode(campos),
                                          headers={"User-Agent": AGENTE}), timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as erro:
        if erro.code in (401, 403, 429):
            raise Parar(f"A segunda fonte recusou a consulta (erro {erro.code}).")
    except (OSError, ValueError):
        pass
    registrar(f"{motor}: sem resposta")
    return {}


RUINS = re.compile(r"host[ae]l|albergue|motel|co-?living|backpack|mochil|camping|caf[eé]|dorm|college|luggage", re.I)
TIPOS = re.compile(r"\bhotel\b|pousada|posada|resort", re.I)


def escolher_hotel(resposta, noites):
    """O mais barato entre os bem avaliados: nota 4,5 de 5 ou mais, 100 avaliacoes ou mais, sem hostel."""
    bons = []
    for h in resposta.get("properties") or []:
        total = (h.get("total_rate") or {}).get("extracted_lowest")
        if (h.get("type") == "hotel" and isinstance(total, (int, float)) and total >= 100 * noites
                and (h.get("overall_rating") or 0) >= 4.5 and (h.get("reviews") or 0) >= 100
                and TIPOS.search(str(h.get("name"))) and not RUINS.search(str(h.get("name")))):
            sites = [str(k.get("source")) for k in h.get("prices") or [] if k.get("source")]
            bons.append((total, str(h["name"]), h["overall_rating"], h["reviews"], sites[:4]))
    return min(bons) if bons else None


def nota_boa(h):
    return bool(h) and float(h["nota"].split(" ")[0].replace(",", ".")) >= 4.5 and h["total"] >= 600 and bool(TIPOS.search(h["nome"])) and not RUINS.search(h["nome"])


def pesquisar_no_google(destinos, precos, config, automatico):
    """Compara dezenas de sites de hospedagem e de passagem. So roda com a chave gratuita SERPAPI_KEY."""
    if not os.environ.get("SERPAPI_KEY", "").strip() or (automatico and not dentro_da_janela(config, agora())):
        return
    marca, hoteis = ler(VISTOS_GOOGLE, {}), ler(HOTEIS, {})
    noites = (datetime.fromisoformat(config["volta"]) - datetime.fromisoformat(config["ida"])).days
    # Automatico: 2 hoteis e 1 voo por janela = 6 por dia, para o plano gratuito durar o mes todo.
    velhos = lambda chaves, quantos: [k for k in sorted(chaves, key=lambda k: marca.get(k, "")) if marca.get(k, "") < f"{agora():%Y-%m-%d}"][:quantos]
    for chave in velhos(["hotel " + d["slug"] for d in destinos], 2 if automatico else 20):
        d = next(x for x in destinos if "hotel " + x["slug"] == chave)
        achado = escolher_hotel(google("google_hotels", {
            "q": f"hotéis em {d['nome'].split(' e ')[0]}, {d['pais']}", "check_in_date": config["ida"],
            "check_out_date": config["volta"], "sort_by": 3, "rating": 9}), noites)
        marca[chave] = f"{agora():%Y-%m-%d}"
        if achado:
            total, nome, nota, avaliacoes, sites = achado
            hoteis[d["slug"]] = {"nome": nome, "nota": f"{nota:.1f} de 5".replace(".", ","), "avaliacoes": avaliacoes, "total": total,
                                 "quarto": "", "fonte": "Google Hotéis" + (f" ({', '.join(sites)})" if sites else ""),
                                 "visto": f"{agora():%d/%m/%Y}", "dia": f"{agora():%Y-%m-%d}"}
        elif not nota_boa(hoteis.get(d["slug"])):
            hoteis.pop(d["slug"], None)
        salvar(HOTEIS, hoteis)
        salvar(VISTOS_GOOGLE, marca)
    rotas = list(dict.fromkeys(r for d in destinos for r in d["aeroportos"] if r in precos))
    for chave in velhos(["voo " + r for r in rotas], 1 if automatico else 20):
        origem, destino = chave[4:].split("-")
        r = google("google_flights", {"departure_id": "GRU,CGH,VCP" if origem == "SAO" else origem,
                                      "arrival_id": {"BUE": "AEP,EZE"}.get(destino, destino), "outbound_date": config["ida"],
                                      "return_date": config["volta"], "type": 1, "sort_by": 2})
        valores = [k["price"] for k in (r.get("best_flights") or []) + (r.get("other_flights") or [])
                   if isinstance(k.get("price"), (int, float)) and k["price"] > 0]
        marca[chave] = f"{agora():%Y-%m-%d}"
        if valores:
            endereco = str((r.get("search_metadata") or {}).get("google_flights_url") or "")
            precos[chave[4:]]["outros"] = [{"site": "Google Voos", "preco": min(valores), "quando": agora().isoformat(),
                                           "url": endereco if endereco.startswith("https://www.google.com/travel/flights") else ""}]
        salvar(PRECOS, precos)
        salvar(VISTOS_GOOGLE, marca)


def com_hotel_atual(destinos, config):
    """Usa o hotel da segunda fonte quando e recente e mais barato, ou quando o conferido ja passou de 15 dias."""
    hoteis, saida = ler(HOTEIS, {}), []
    noites = (datetime.fromisoformat(config["volta"]) - datetime.fromisoformat(config["ida"])).days
    for d in destinos:
        novo, base = hoteis.get(d["slug"]), d["hotel"]
        if nota_boa(novo) and agora().date() - datetime.fromisoformat(novo["dia"]).date() <= timedelta(days=15):
            visto = datetime.strptime(base["visto"], "%d/%m/%Y").date()
            if novo["total"] < base["total"] or agora().date() - visto > timedelta(days=15):
                diaria = novo["total"] / noites
                d = {**d, "hotel": novo, "diaria": [round(diaria, 2), max(d["diaria"][1], round(diaria * 1.5))]}
        saida.append(d)
    return saida


# ---------- site ----------

def baixar_fotos(destinos):
    (SITE / "fotos").mkdir(exist_ok=True)
    origem = SITE / "fotos" / "origem.json"
    usadas = ler(origem, {})
    for d in destinos:
        alvo = SITE / "fotos" / (d["slug"] + ".jpg")
        if not alvo.exists() or usadas.get(d["slug"], d["foto"]["arquivo"] if not origem.exists() else "") != d["foto"]["arquivo"]:
            try:
                pedido = urllib.request.Request(FOTOS + quote(d["foto"]["arquivo"]) + "?width=1280",
                                                headers={"User-Agent": AGENTE})
                with urllib.request.urlopen(pedido, timeout=30) as r:
                    host = urlsplit(r.geturl()).hostname or ""
                    corpo = r.read(15_000_000)
                if not host.endswith(".wikimedia.org") or corpo[:3] != b"\xff\xd8\xff":
                    raise ValueError("resposta inesperada")
                alvo.write_bytes(corpo)
                usadas[d["slug"]] = d["foto"]["arquivo"]
                print(f"Foto de {d['nome']} salva.")
                time.sleep(1)
            except (OSError, ValueError) as erro:
                registrar(f"foto {d['slug']}: {type(erro).__name__}")
        d["foto"]["local"] = alvo.exists()
    salvar(origem, usadas)


def montar_site(destinos, precos, config):
    destinos = com_hotel_atual(destinos, config)
    publico = {k: config[k] for k in ("ida", "volta", "orcamento", "cidade_origem", "ida_ao_aeroporto")}
    endereco = os.environ.get("SITE_URL", "").strip() or config.get("endereco_do_site", "")
    publico["endereco"] = endereco.rstrip("/") if endereco.startswith("https://") else ""
    historico = ler(HISTORICO, {})
    limpos = {}
    for rota, p in precos.items():
        lista = compras(p, config)
        limpos[rota] = {"preco": p["preco"], "quando": p["quando"], "companhias": p.get("companhias", []),
                        "compra": [k[1] for k in lista], "trajeto": p.get("trajeto") or {},
                        "outros": p.get("outros", []), "antes": [x[1] for x in historico.get(rota, [])][-6:-1]}
    dados = {"config": publico, "destinos": destinos, "precos": limpos, "atualizado": agora().isoformat()}
    texto = json.dumps(dados, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    (SITE / "dados.js").write_text("window.DADOS = " + texto + ";\n", encoding="utf-8")
    paginas_das_ofertas(destinos, publico["endereco"])
    links_curtos(destinos, precos, config)
    montar_propostas(destinos, precos, config, publico["endereco"])


def paginas_das_ofertas(destinos, endereco):
    """Uma pagina por destino, para o WhatsApp mostrar foto e titulo no link."""
    pasta = SITE / "ofertas"
    pasta.mkdir(exist_ok=True)
    e = lambda x: html.escape(str(x), quote=True)
    for d in destinos:
        foto = (f"{endereco}/fotos/{d['slug']}.jpg" if endereco and d["foto"].get("local")
                else FOTOS + quote(d["foto"]["arquivo"]) + "?width=1280")
        (pasta / (d["slug"] + ".html")).write_text(
            '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><base href="../">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            f'<title>{e(d["nome"])}</title><meta property="og:type" content="website">'
            f'<meta property="og:title" content="Lua de mel em {e(d["nome"])}">'
            f'<meta property="og:description" content="{e(d["frase"])}"><meta property="og:image" content="{e(foto)}">'
            '<link rel="stylesheet" href="estilo.css"></head>'
            f'<body data-pagina="destino" data-id="{e(d["slug"])}"><div id="app"><p class="espera">Carregando a viagem…</p></div>'
            '<script src="dados.js"></script><script src="app.js"></script></body></html>', encoding="utf-8")


COMPANHIAS = {"LA": "LATAM", "JJ": "LATAM", "G3": "GOL", "AD": "Azul", "AR": "Aerolíneas Argentinas", "JA": "JetSMART",
              "WJ": "JetSMART", "H2": "SKY", "AV": "Avianca", "CM": "Copa", "AM": "Aeroméxico"}


def so_ida(url):
    return "%22OW%22" in url


def site_da_companhia(nome, de, para, dia, volta=None):
    """Busca pronta no site da companhia, com rota, datas e 2 adultos. So para os formatos ja testados."""
    if nome == "LATAM":
        return ("https://www.latamairlines.com/br/pt/oferta-voos?origin=" + de + "&destination=" + para
                + f"&outbound={dia}T12%3A00%3A00.000Z" + (f"&inbound={volta}T12%3A00%3A00.000Z" if volta else "")
                + f"&adt=2&chd=0&inf=0&trip={'RT' if volta else 'OW'}&cabin=Economy&redemption=false&sort=PRICE%2Casc")
    if nome == "GOL":
        br = lambda x: "-".join(reversed(x.split("-")))
        return (f"https://b2c.voegol.com.br/compra/busca-parceiros?pv=BR&tipo={'DF' if volta else 'OW'}&de={de}&para={para}"
                f"&ida={br(dia)}&ADT=2&CHD=0&INF=0" + (f"&volta={br(volta)}" if volta else ""))
    return None


def compras(p, config):
    """Onde comprar: [(trecho, site, url)]. Um item para ida e volta juntas, dois quando sao compras separadas."""
    p = p or {}
    lados = [(p.get("trajeto") or {}).get(n) or {} for n in ("ida", "volta")]
    achados = {k["site"]: k["url"] for k in (p.get("links") or [p.get("link") or {}]) if site_oficial(k.get("url"))}
    if not all(k.get("voos") for k in lados):
        return [("ida e volta", s, u) for s, u in list(achados.items())[:1] if not so_ida(u)]
    ida, volta = lados
    nomes = [COMPANHIAS.get(k["voos"][0][:2]) for k in lados]
    if nomes[0] == nomes[1] and ida["de"] == volta["para"] and ida["para"] == volta["de"]:
        url = achados.get(nomes[0]) or site_da_companhia(nomes[0], ida["de"], ida["para"], config["ida"], config["volta"])
        if url and not so_ida(url):
            return [("ida e volta", nomes[0], url)]
    inteiros = [(s, u) for s, u in achados.items() if not so_ida(u)]
    if inteiros and nomes[0] != nomes[1] and len(achados) == 1:
        return [("ida e volta", *inteiros[0])]
    saida = []
    for lado, nome, k, dia in zip(("ida", "volta"), nomes, lados, (config["ida"], config["volta"])):
        url = site_da_companhia(nome, k["de"], k["para"], dia) or achados.get(nome)
        if url:
            saida.append((lado, nome, url))
    if len(saida) == 2:
        return saida
    return [("ida e volta", *inteiros[0])] if inteiros else []


def rota_mais_barata(d, precos):
    com_preco = [r for r in d["aeroportos"] if r in precos]
    return min(com_preco, key=lambda r: precos[r]["preco"]) if com_preco else None


def comparador(d, config, precos):
    a, b = (rota_mais_barata(d, precos) or d["aeroportos"][0]).split("-")
    return f"https://www.kayak.com.br/flights/{a}-{b}/{config['ida']}/{config['volta']}/2adults?sort=price_a"


def link_do_hotel(d, config):
    datas = f"checkin={config['ida']}&checkout={config['volta']}&group_adults=2&no_rooms=1&group_children=0&selected_currency=BRL"
    if d["hotel"].get("url"):
        return d["hotel"]["url"] + "?" + datas
    return ("https://www.booking.com/searchresults.pt-br.html?ss="
            + quote(f"{d['hotel']['nome']}, {d['nome'].split(' e ')[0]}, {d['pais']}") + "&" + datas)


def links_curtos(destinos, precos, config):
    """Enderecos curtos para a mensagem: voo/gramado.html e hotel/gramado.html."""
    e = lambda x: html.escape(str(x), quote=True)
    topo = ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="robots" content="noindex">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="../estilo.css">')
    for nome in ("voo", "hotel"):
        (SITE / nome).mkdir(exist_ok=True)

    def direto(pasta, d, titulo, url, site):
        (SITE / pasta / (d["slug"] + ".html")).write_text(
            topo + f'<title>{e(titulo)}</title><meta http-equiv="refresh" content="0;url={e(url)}"></head><body>'
            f'<p class="espera">Abrindo {e(site)}… <a href="{e(url)}">Toque aqui se não abrir</a></p></body></html>', encoding="utf-8")

    for d in destinos:
        direto("hotel", d, f"{d['hotel']['nome']}, {d['nome']}", link_do_hotel(d, config), "Booking.com")
        titulo = f"Passagem de ida e volta para {d['nome']}"
        rota = rota_mais_barata(d, precos)
        lista = compras(precos.get(rota), config) if rota else []
        if len(lista) != 2:
            _, site, url = lista[0] if lista else ("", "Kayak", comparador(d, config, precos))
            direto("voo", d, titulo, url, site)
            continue
        botoes = "".join(f'<p><a class="botao" href="{e(url)}">{n}. Comprar a {lado} na {e(site)}</a></p>'
                         for n, (lado, site, url) in enumerate(lista, 1))
        (SITE / "voo" / (d["slug"] + ".html")).write_text(
            topo + f'<title>{e(titulo)}</title></head><body><main class="miolo envio"><h1>Passagem para {e(d["nome"])}</h1>'
            f'<p>O menor preço vem de duas compras separadas: a ida e a volta. Compre as duas para garantir a viagem.</p>{botoes}'
            f'<p><a href="../ofertas/{e(d["slug"])}.html">Voltar para a viagem</a></p></main></body></html>', encoding="utf-8")


ORDEM = ("joao-pessoa", "pipa", "gramado", "assuncao", "sao-miguel-dos-milagres", "montevideu", "buenos-aires", "santiago", "lima",
         "cartagena", "medellin", "cusco", "mendoza", "cancun", "bogota", "porto-seguro-trancoso", "maceio", "maragogi",
         "porto-de-galinhas", "puerto-iguazu")
SIGLAS = {"Brasil": "BR", "Argentina": "AR", "Chile": "CL", "Peru": "PE", "Colômbia": "CO", "Paraguai": "PY", "Uruguai": "UY",
          "México": "MX"}


def reais(n):
    return "R$ " + f"{int(n + 0.5):,}".replace(",", ".")


def proposta(d, p, config, endereco):
    """Texto do WhatsApp de uma viagem, com a mesma conta do site (estilo economico)."""
    ida, volta = (datetime.fromisoformat(config[k]) for k in ("ida", "volta"))
    noites, h = (volta - ida).days, d["hotel"]
    hotel, comida = d["diaria"][0] * noites, d["comida"][0] * (noites + 1)
    terra = (hotel + comida + d["passeios"][0] + d["transporte"][0] + config["ida_ao_aeroporto"]
             + (70 if d["pais"] == "Brasil" else 200) + d["extra"])
    terra += int(terra * 0.05 / 10 + 0.5) * 10
    total = terra + p["preco"]

    def lado(nome):
        k = (p.get("trajeto") or {}).get(nome)
        if not k:
            return "horário no site"
        seguinte = " (dia seguinte)" if k["chega"][:10] > k["sai"][:10] else ""
        paradas = {0: "direto", 1: "1 parada"}.get(k["paradas"], f"{k['paradas']} paradas")
        return f"{k['de']} {k['sai'][11:16]} → {k['para']} {k['chega'][11:16]}{seguinte}, {paradas}"

    cias = list(dict.fromkeys("LATAM" if "latam" in c.lower() else "GOL" if c.lower().startswith("gol") else c
                              for c in p.get("companhias", [])))
    bandeira = "".join(chr(127397 + ord(c)) for c in SIGLAS[d["pais"]])
    avaliacoes = f", {h['avaliacoes']:,} avaliações".replace(",", ".").replace(". ", ", ", 1) if h.get("avaliacoes") else ""
    visto = datetime.fromisoformat(p["quando"])
    texto = "\n".join([
        f"{bandeira} *{d['nome']}*", f"_{d['frase']}_", "",
        "✈️ *Passagem de ida e volta*", f"Ida {ida:%d/%m}: {lado('ida')}", f"Volta {volta:%d/%m}: {lado('volta')}",
        f"{reais(p['preco'])} o casal" + (", " + " e ".join(cias) if cias else ""),
        f"🎫 Comprar: {endereco}/voo/{d['slug']}.html",
        *[f"🔎 No Google Voos vimos por {reais(o['preco'])} (link na página da viagem)" for o in p.get("outros", [])
          if o.get("url") and o["preco"] < p["preco"] - 20
          and agora() - datetime.fromisoformat(o["quando"]) < timedelta(days=3)][:1], "",
        f"🏨 *{h['nome']}* (nota {h['nota']}{avaliacoes})", f"{reais(hotel)} por {noites} noites",
        f"🛏️ Reservar: {endereco}/hotel/{d['slug']}.html", "",
        "🌴 *O que fazer lá*", *["• " + k for k in d["fazer"][:3]], "",
        f"🍽️ Comida: {reais(comida)}", f"🎟️ Passeios: {reais(d['passeios'][0])}",
        f"🚗 Transporte e outros: {reais(terra - hotel - comida - d['passeios'][0])}", "",
        f"💰 *Total do casal: {reais(total)}*", "", f"📸 Fotos e roteiro: {endereco}/ofertas/{d['slug']}.html", "",
        f"_Passagem vista em {visto:%d/%m/%Y} e hotel em {h['visto']}. Comida, passeios e transporte são estimativas. "
        f"Foto: {d['foto']['autor']}, {d['foto']['licenca']}._"])
    return total, texto


def montar_propostas(destinos, precos, config, endereco):
    """propostas.json: o texto pronto de cada viagem e qual vai em cada horario (11:30 e 17:30), em rodizio."""
    prontas = {}
    for d in destinos:
        rota = rota_mais_barata(d, precos)
        if rota:
            total, texto = proposta(d, precos[rota], config, endereco)
            prontas[d["slug"]] = {"nome": d["nome"], "total": round(total), "foto": f"site/fotos/{d['slug']}.jpg", "texto": texto}
    agenda, fila = [], [s for s in ORDEM if s in prontas]
    hoje, inicio = agora().date(), datetime(2026, 12, 29).date()
    for n in range(4):
        dia = hoje + timedelta(days=n)
        for hora, ajuste in (("11:30", -1), ("17:30", 0)):
            vez = 2 * (dia - inicio).days + ajuste
            if vez >= 0 and fila:
                agenda.append({"dia": f"{dia:%d/%m/%Y}", "hora": hora, "slug": fila[vez % len(fila)]})
    salvar(SITE / "propostas.json", {"atualizado": agora().isoformat(), "agenda": agenda, "propostas": prontas})


def preparar_github():
    """Copia so o que pode ficar publico. A chave nunca entra."""
    alvo = PASTA / "para-o-github"
    if alvo.exists():
        shutil.rmtree(alvo)
    alvo.mkdir()
    for nome in ("central.py", "destinos.json", "precos.json", "historico.json", "uso.json"):
        if (PASTA / nome).exists():
            shutil.copyfile(PASTA / nome, alvo / nome)
    config = ler(PASTA / "config.json", {})
    config.pop("casamento", None)
    salvar(alvo / "config.json", config)
    shutil.copytree(SITE, alvo / "site")
    fluxo = alvo / ".github" / "workflows"
    fluxo.mkdir(parents=True)
    shutil.copyfile(PASTA / "rotina.yml", fluxo / "rotina.yml")
    if CHAVE.exists():
        chave = CHAVE.read_text(encoding="utf-8-sig").strip().encode()
        if chave and any(chave in f.read_bytes() for f in alvo.rglob("*") if f.is_file()):
            shutil.rmtree(alvo)
            raise Parar("A chave apareceu em um arquivo público. Cancelei. Me avise.")
    print("Pasta para-o-github pronta, sem a sua chave.")
    if sys.platform == "win32":
        os.startfile(alvo)


# ---------- agendamento do Windows ----------

def agendar(config, ligar):
    if sys.platform != "win32":
        raise Parar("O agendamento funciona apenas no Windows.")
    sem_janela = Path(sys.executable).with_name("pythonw.exe")
    programa = sem_janela if sem_janela.exists() else Path(sys.executable)
    for nome, (inicio, _) in zip(TAREFAS, config["janelas"]):
        hora = (datetime.strptime(inicio, "%H:%M") + timedelta(minutes=5)).strftime("%H:%M")
        comando = (["schtasks", "/Create", "/F", "/SC", "DAILY", "/TN", nome, "/ST", hora,
                    "/TR", f'"{programa}" "{PASTA / "central.py"}" --auto'] if ligar
                   else ["schtasks", "/Delete", "/F", "/TN", nome])
        r = subprocess.run(comando, capture_output=True, text=True, errors="replace")
        if r.returncode and ligar:
            raise Parar("O Windows não aceitou o agendamento: " + (r.stderr or "").strip())
    if ligar:
        print("Pesquisa automática ligada, às 10h05 e às 16h05, com o computador ligado.")
    else:
        print("Pesquisa automática desligada.")


def executar(automatico, so_site=False, abrir=True):
    config = ler(PASTA / "config.json", None)
    destinos = ler(PASTA / "destinos.json", None)
    if not config or not destinos:
        raise Parar("Faltam arquivos. Extraia o ZIP inteiro antes de abrir.")
    precos = ler(PRECOS, {})
    aproveitar_teste(precos)
    salvar(PRECOS, precos)
    todas = list(dict.fromkeys(r for d in destinos for r in d["aeroportos"]))
    janela = None
    if so_site:
        rotas = []
    elif automatico:
        janela = janela_atual(config, agora())
        if not janela:
            print("Fora da janela de pesquisa.")
        elif ler(ESTADO, {}).get("ultima_janela") == janela:
            janela = None
            print("Esta janela já foi pesquisada.")
        else:
            salvar(ESTADO, {"ultima_janela": janela})
        rotas = [] if not janela else sorted((r for r in todas if idade(precos, r) > timedelta(hours=20)),
                       key=lambda r: idade(precos, r), reverse=True)[:config["buscas_por_janela"]]
    else:
        rotas = [r for r in todas if idade(precos, r) > timedelta(days=7) or "trajeto" not in (precos.get(r) or {}) or precos[r].get("semente")]
    aviso = None
    if rotas:
        try:
            pesquisar(rotas, precos, config, automatico)
        except Parar as motivo:
            aviso = str(motivo)
            registrar(aviso)
            print("\n" + aviso)
    if not so_site and (janela or not automatico):
        try:
            pesquisar_no_google(destinos, precos, config, automatico)
        except Parar as motivo:
            registrar(str(motivo))
            print(motivo)
    for rota in [r for r in precos if r not in todas]:
        del precos[rota]
    salvar(PRECOS, precos)
    baixar_fotos(destinos)
    montar_site(destinos, precos, config)
    registrar(f"site atualizado; {len(precos)} rotas com preço; {ler(USO, {}).get('consultas', 0)} consultas usadas")
    if not automatico and not so_site:
        print(f"\nPronto! {len(precos)} rotas com preço. Consultas usadas: {ler(USO, {}).get('consultas', 0)} de 1.000.")
        if abrir:
            webbrowser.open((SITE / "enviar.html").as_uri())


def principal():
    try:
        if "--agendar" in sys.argv or "--desligar" in sys.argv:
            agendar(ler(PASTA / "config.json", {}), "--agendar" in sys.argv)
        elif "--publicar" in sys.argv:
            executar(False, so_site=True)
            preparar_github()
        else:
            executar("--auto" in sys.argv, "--site" in sys.argv, "--agora" not in sys.argv)
    except Parar as motivo:
        registrar(str(motivo))
        print("\n" + str(motivo))
        sys.exit(1)


if __name__ == "__main__":
    principal()
