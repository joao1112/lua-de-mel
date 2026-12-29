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
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

PASTA = Path(__file__).resolve().parent
SITE = PASTA / "site"
CHAVE = PASTA / "chave_ignav.txt"
USO = PASTA / "uso.json"
PRECOS = PASTA / "precos.json"
HISTORICO = PASTA / "historico.json"
ESTADO = PASTA / "estado.json"
REGISTRO = PASTA / "registro.txt"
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
            mesmo_voo = antigo.get("link") and antigo.get("trajeto") == trajeto(melhor)
            if melhor.get("ignav_id") and not mesmo_voo:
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
    publico = {k: config[k] for k in ("ida", "volta", "orcamento", "cidade_origem", "ida_ao_aeroporto")}
    endereco = os.environ.get("SITE_URL", "").strip() or config.get("endereco_do_site", "")
    publico["endereco"] = endereco.rstrip("/") if endereco.startswith("https://") else ""
    historico = ler(HISTORICO, {})
    limpos = {}
    for rota, p in precos.items():
        link = p.get("link")
        ok = link if link and site_oficial(link.get("url")) else None
        limpos[rota] = {"preco": p["preco"], "quando": p["quando"], "companhias": p.get("companhias", []),
                        "link": ok if ok and not so_ida(ok["url"]) else None,
                        "dois": [k["site"] for k in dois_trechos(p) or []], "trajeto": p.get("trajeto") or {}, "antes": [x[1] for x in historico.get(rota, [])][-6:-1]}
    dados = {"config": publico, "destinos": destinos, "precos": limpos, "atualizado": agora().isoformat()}
    texto = json.dumps(dados, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    (SITE / "dados.js").write_text("window.DADOS = " + texto + ";\n", encoding="utf-8")
    paginas_das_ofertas(destinos, publico["endereco"])
    links_curtos(destinos, precos, config)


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


def falta_trecho(p):
    """O link guardado compra apenas a ida, e a volta ficou sem link."""
    return bool(p.get("link")) and so_ida(p["link"]["url"]) and "links" not in p


def dois_trechos(p):
    """Ida por uma companhia e volta por outra: devolve os dois links, ou None."""
    achados = {k["site"]: k for k in p.get("links") or [] if site_oficial(k.get("url"))}
    lados = [COMPANHIAS.get((((p.get("trajeto") or {}).get(n) or {}).get("voos") or [""])[0][:2]) for n in ("ida", "volta")]
    if lados[0] != lados[1] and all(k in achados for k in lados):
        return [achados[k] for k in lados]
    return None


def link_da_passagem(d, precos, config):
    """Site oficial da companhia. Sem ele, a mesma rota e datas no Google Flights."""
    com_preco = [r for r in d["aeroportos"] if r in precos]
    rota = min(com_preco, key=lambda r: precos[r]["preco"]) if com_preco else d["aeroportos"][0]
    link = (precos.get(rota) or {}).get("link")
    if link and not so_ida(link["url"]):
        return link["url"], link["site"]
    a, b = rota.split("-")
    busca = f"Flights from {a} to {b} on {config['ida']} through {config['volta']} for 2 adults"
    return "https://www.google.com/travel/flights?hl=pt-BR&curr=BRL&q=" + quote(busca), "Google Flights"


def link_do_hotel(d, config):
    datas = f"checkin={config['ida']}&checkout={config['volta']}&group_adults=2&no_rooms=1&group_children=0&selected_currency=BRL"
    if d["hotel"].get("total"):
        return d["hotel"]["url"] + "?" + datas
    return ("https://www.booking.com/searchresults.pt-br.html?ss="
            + quote(f"{d['hotel']['nome']}, {d['nome'].split(' e ')[0]}, {d['pais']}") + "&" + datas)


def links_curtos(destinos, precos, config):
    """Enderecos curtos para a mensagem: voo/gramado.html e hotel/gramado.html."""
    e = lambda x: html.escape(str(x), quote=True)
    for pasta, montar in (("voo", lambda d: link_da_passagem(d, precos, config)),
                          ("hotel", lambda d: (link_do_hotel(d, config), "Booking.com"))):
        (SITE / pasta).mkdir(exist_ok=True)
        for d in destinos:
            com_preco = [r for r in d["aeroportos"] if r in precos]
            dois = dois_trechos(precos[min(com_preco, key=lambda r: precos[r]["preco"])]) if pasta == "voo" and com_preco else None
            if dois:
                botoes = "".join(f'<p><a class="botao" href="{e(k["url"])}">{n}. Comprar a {lado} na {e(k["site"])}</a></p>'
                                 for n, (lado, k) in enumerate(zip(("ida", "volta"), dois), 1))
                (SITE / pasta / (d["slug"] + ".html")).write_text(
                    '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="robots" content="noindex">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    f'<title>Passagem de ida e volta para {e(d["nome"])}</title><link rel="stylesheet" href="../estilo.css"></head>'
                    f'<body><main class="miolo envio"><h1>Passagem para {e(d["nome"])}</h1><p>O menor preço usa duas companhias. '
                    f'São duas compras: a ida e a volta.</p>{botoes}<p><a href="../ofertas/{e(d["slug"])}.html">Voltar para a viagem</a></p>'
                    '</main></body></html>', encoding="utf-8")
                continue
            url, site = montar(d)
            titulo = f"Passagem de ida e volta para {d['nome']}" if pasta == "voo" else f"{d['hotel']['nome']}, {d['nome']}"
            (SITE / pasta / (d["slug"] + ".html")).write_text(
                '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="robots" content="noindex">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{e(titulo)}</title><meta http-equiv="refresh" content="0;url={e(url)}">'
                f'<link rel="stylesheet" href="../estilo.css"></head><body><p class="espera">Abrindo {e(site)}… '
                f'<a href="{e(url)}">Toque aqui se não abrir</a></p></body></html>', encoding="utf-8")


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
        rotas = [r for r in todas if idade(precos, r) > timedelta(days=7) or "trajeto" not in (precos.get(r) or {}) or falta_trecho(precos[r])]
    aviso = None
    if rotas:
        try:
            pesquisar(rotas, precos, config, automatico)
        except Parar as motivo:
            aviso = str(motivo)
            registrar(aviso)
            print("\n" + aviso)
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
