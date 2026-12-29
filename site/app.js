(function () {
  "use strict";
  var app = document.getElementById("app"), D = window.DADOS;
  if (!D) { app.innerHTML = '<p class="espera">Abra o INICIAR.bat para montar o site com os preços.</p>'; return; }
  var BAND = { "Brasil": "br", "Argentina": "ar", "Chile": "cl", "Peru": "pe", "Colômbia": "co", "Paraguai": "py", "Uruguai": "uy", "México": "mx" };
  function emoji(d) { return BAND[d.pais].toUpperCase().replace(/./g, function (c) { return String.fromCodePoint(127397 + c.charCodeAt(0)); }); }
  function completo(d) { return C.endereco + "/" + pagina(d) + (est.noites !== noitesVoo || est.estilo ? "?n=" + est.noites + "&e=" + est.estilo : ""); }
  function pagina(d) { return "ofertas/" + d.slug + ".html"; }
  var AERO = { GRU: "Guarulhos", VCP: "Viracopos", CGH: "Congonhas", SJK: "São José dos Campos" };
  var MES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  var SEM = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];
  var C = D.config, ida = data(C.ida), noitesVoo = Math.round((data(C.volta) - ida) / 864e5);
  var est = { noites: noitesVoo, estilo: 0, onde: "todos" };
  try { est = Object.assign(est, JSON.parse(localStorage.getItem("ajustes") || "{}")); } catch (e) { }
  var q = new URLSearchParams(location.search);
  if (q.has("n")) est.noites = +q.get("n");
  if (q.has("e")) est.estilo = +q.get("e");
  if ([4, 5, 6, 7].indexOf(est.noites) < 0) est.noites = noitesVoo;
  if (est.estilo !== 1) est.estilo = 0;
  if (["todos", "brasil", "exterior"].indexOf(est.onde) < 0) est.onde = "todos";

  function data(s) { var p = s.split("-"); return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])); }
  function mais(n) { return new Date(ida.getTime() + n * 864e5); }
  function iso(d) { return d.toISOString().slice(0, 10); }
  function dia(d) { return d.getUTCDate() + " " + MES[d.getUTCMonth()]; }
  function x(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return "&#" + c.charCodeAt(0) + ";"; }); }
  function rs(n) { return "R$ " + Math.round(n).toLocaleString("pt-BR"); }
  function hora(s) { var d = new Date(s); return d.toLocaleDateString("pt-BR", { timeZone: "America/Sao_Paulo" }) + " às " + d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" }); }
  function nac(d) { return d.pais === "Brasil"; }

  function voo(d) {
    var m = null;
    d.aeroportos.forEach(function (r) { var p = D.precos[r]; if (p && (!m || p.preco < m.preco)) m = Object.assign({ rota: r }, p); });
    if (m) m.velho = Date.now() - new Date(m.quando) > 7 * 864e5;
    return m;
  }
  function conta(d) {
    var n = est.noites, s = est.estilo, v = voo(d);
    var i = {
      voo: v ? v.preco : null, hotel: d.diaria[s] * n, comida: d.comida[s] * (n + 1),
      passeios: d.passeios[s], transporte: d.transporte[s], aeroporto: C.ida_ao_aeroporto,
      seguro: nac(d) ? 70 : 200, documentos: d.extra
    };
    var terra = i.hotel + i.comida + i.passeios + i.transporte + i.aeroporto + i.seguro + i.documentos;
    i.reserva = Math.round(terra * 0.05 / 10) * 10;
    i.terra = terra + i.reserva; i.total = v ? i.terra + v.preco : null;
    return { itens: i, voo: v };
  }
  function selo(t) {
    if (t == null) return '<span class="selo">Falta o preço da passagem</span>';
    var f = t - C.orcamento;
    return f <= 0 ? '<span class="selo cabe">Cabe nos ' + rs(C.orcamento) + '</span>' : '<span class="selo passa">Passa ' + rs(f) + ' do orçamento</span>';
  }
  function barra(i) {
    var g = [["v", "Passagens", i.voo || 0], ["h", "Hotel", i.hotel], ["a", "Comida", i.comida], ["p", "Passeios", i.passeios], ["o", "Outros", i.terra - i.hotel - i.comida - i.passeios]];
    var t = g.reduce(function (a, b) { return a + b[2]; }, 0);
    return '<div class="barra" aria-hidden="true">' + g.map(function (k) { return '<i class="' + k[0] + '" style="width:' + (k[2] / t * 100) + '%"></i>'; }).join("") + '</div><div class="legenda">' +
      g.map(function (k) { return k[2] ? '<span><i class="' + k[0] + '"></i>' + k[1] + ' <b>' + rs(k[2]) + '</b></span>' : ""; }).join("") + "</div>";
  }
  function fotoUrl(d) { return d.foto.local ? "fotos/" + d.slug + ".jpg" : "https://commons.wikimedia.org/wiki/Special:FilePath/" + encodeURIComponent(d.foto.arquivo) + "?width=1280"; }
  function foto(d, depois) { return '<img src="' + x(fotoUrl(d)) + '" alt="' + x(d.nome) + '"' + (depois ? ' loading="lazy"' : "") + ">"; }
  function credito(d) { return '<span class="credito">Foto: <a target="_blank" rel="noopener noreferrer" href="https://commons.wikimedia.org/wiki/File:' + x(encodeURIComponent(d.foto.arquivo)) + '">' + x(d.foto.autor) + "</a>, " + x(d.foto.licenca) + "</span>"; }
  function band(d) { return '<img class="bandeira" src="bandeiras/' + BAND[d.pais] + '.svg" alt="Bandeira: ' + x(d.pais) + '">'; }
  function lugar(d) { return '<div class="lugar">' + band(d) + "<span>" + x(nac(d) ? d.regiao + ", Brasil" : d.pais) + "</span></div>"; }
  function op(nome, lista) { return '<div class="op" role="group" aria-label="' + nome + '">' + lista.map(function (o) { return '<button type="button" data-k="' + nome + '" data-v="' + o[0] + '" aria-pressed="' + (String(est[nome]) === String(o[0])) + '">' + o[1] + "</button>"; }).join("") + "</div>"; }
  function ajustes(lista) {
    return '<div class="ajustes"><div class="miolo"><div class="grupo"><span>Noites</span>' + op("noites", [[4, 4], [5, 5], [6, 6], [7, 7]]) + '</div><div class="grupo"><span>Estilo</span>' + op("estilo", [[0, "Econômico"], [1, "Confortável"]]) + "</div>" +
      (lista ? '<div class="grupo"><span>Onde</span>' + op("onde", [["todos", "Todos"], ["brasil", "Brasil"], ["exterior", "Exterior"]]) + "</div>" : "") + "</div></div>";
  }
  function rodape() {
    return '<footer><div class="miolo"><p><b>Como ler os valores.</b> Tudo é para 2 pessoas. A passagem é o preço informado pela fonte de pesquisa, de ' + dia(ida) + " a " + dia(data(C.volta)) + " de " + ida.getUTCFullYear() + ". Se você mudar as noites, a passagem continua sendo a dessas datas.</p><p>Hotel, comida, transporte, passeios, seguro e deslocamento são estimativas nossas. O hotel parte de preços vistos em sites de busca em outras datas. Mala despachada não está incluída.</p><p>Confirme o valor no site oficial antes de pagar. Atualizado em " + hora(D.atualizado) + ".</p></div></footer>";
  }

  function lista() {
    document.title = "Nossa lua de mel";
    var itens = D.destinos.filter(function (d) { return est.onde === "todos" || (est.onde === "brasil") === nac(d); }).map(function (d) { return { d: d, c: conta(d) }; });
    itens.sort(function (a, b) { return (a.c.itens.total == null) - (b.c.itens.total == null) || a.c.itens.total - b.c.itens.total || a.c.itens.terra - b.c.itens.terra; });
    var com = itens.filter(function (k) { return k.c.itens.total != null; }), t = com[0] || itens[0], cabem = com.filter(function (k) { return k.c.itens.total <= C.orcamento; }).length;
    var titulo = !com.length ? "Para onde vamos na lua de mel?" : cabem ? x(t.d.nome) + " cabe no nosso orçamento" : x(t.d.nome) + " é a viagem mais perto do nosso orçamento";
    var html = '<header class="capa">' + foto(t.d) + credito(t.d) + '<div class="miolo">' + lugar(t.d) + "<h1>" + titulo + "</h1>" +
      (com.length ? "<p>" + rs(t.c.itens.total) + " para os dois, com passagem, hotel, comida e passeios. São " + est.noites + " noites, a partir de " + dia(ida) + " de " + ida.getUTCFullYear() + ".</p>" : "<p>Rode a pesquisa para ver os preços das passagens.</p>") +
      '<a class="botao" href="' + pagina(t.d) + '">Ver a viagem completa</a></div></header>' + ajustes(true) + '<main class="miolo">';
    if (com.length && !cabem) html += '<p class="aviso">Com ' + est.noites + " noites no estilo " + (est.estilo ? "confortável" : "econômico") + ", nenhuma viagem cabe nos " + rs(C.orcamento) + ". Teste menos noites" + (est.estilo ? " ou o estilo econômico" : "") + " para ver quanto muda.</p>";
    html += '<div class="lista">' + itens.map(function (k) {
      var i = k.c.itens;
      return '<a class="linha" href="' + pagina(k.d) + '"><div class="foto">' + foto(k.d, true) + "</div><div>" + lugar(k.d) + "<h2>" + x(k.d.nome) + "</h2><p>" + x(k.d.frase) + "</p>" + barra(i) + '</div><div class="total"><strong>' + (i.total == null ? "–" : rs(i.total)) + "</strong><small>" + (i.total == null ? "sem passagem: " + rs(i.terra) : "total do casal") + "</small>" + selo(i.total) + "</div></a>";
    }).join("") + "</div></main>" + rodape();
    app.innerHTML = html;
  }

  function destino() {
    var id = document.body.dataset.id, d = D.destinos.filter(function (k) { return k.slug === id; })[0];
    if (!d) { app.innerHTML = '<p class="espera">Viagem não encontrada. <a href="index.html">Ver todas</a></p>'; return; }
    var c = conta(d), i = c.itens, v = c.voo, n = est.noites, fim = mais(n);
    document.title = d.nome + " | Nossa lua de mel";
    var rota = (v ? v.rota : d.aeroportos[0]).split("-");
    var gf = "https://www.google.com/travel/flights?hl=pt-BR&curr=BRL&q=" + encodeURIComponent("Flights from " + rota[0] + " to " + rota[1] + " on " + C.ida + " through " + C.volta);
    var bk = "https://www.booking.com/searchresults.pt-br.html?ss=" + encodeURIComponent(d.nome.split(" e ")[0] + ", " + d.pais) + "&checkin=" + iso(ida) + "&checkout=" + iso(fim) + "&group_adults=2&no_rooms=1&group_children=0";
    var antes = v && v.antes.length ? v.antes[v.antes.length - 1] : null;
    var mov = antes && Math.abs(antes - v.preco) >= 1 ? (v.preco < antes ? " Caiu " + rs(antes - v.preco) : " Subiu " + rs(v.preco - antes)) + " desde a consulta anterior." : "";
    var dias = "<li><b>" + dia(ida) + "<br>" + SEM[ida.getUTCDay()] + "</b><span>Chegada em " + x(d.nome) + " (" + x(d.chegada) + "). Tarde livre e jantar tranquilo.</span></li>";
    for (var k = 1; k < n; k++) { var q = mais(k); dias += "<li><b>" + dia(q) + "<br>" + SEM[q.getUTCDay()] + "</b><span>" + x(d.dias[k - 1] || "Dia livre para descansar ou repetir o lugar favorito.") + "</span></li>"; }
    dias += "<li><b>" + dia(fim) + "<br>" + SEM[fim.getUTCDay()] + "</b><span>Café da manhã sem pressa e volta para casa.</span></li>";
    function tr(a, b, val) { return "<tr><td>" + a + "<small>" + b + "</small></td><td>" + (val == null ? "sem preço" : rs(val)) + "</td></tr>"; }
    var msg = "Lua de mel: " + d.nome + " (" + (nac(d) ? d.regiao : d.pais) + ")\n" + dia(ida) + " a " + dia(fim) + " de " + fim.getUTCFullYear() + ", " + n + " noites\n\nTotal estimado do casal: " + (i.total == null ? "falta a passagem" : rs(i.total)) +
      "\nPassagens: " + (v ? rs(v.preco) : "sem preço") + (n !== noitesVoo && v ? " (cotadas para " + dia(ida) + " a " + dia(data(C.volta)) + ")" : "") + "\nHotel: cerca de " + rs(i.hotel) + "\nComida: cerca de " + rs(i.comida) + "\nPasseios: cerca de " + rs(i.passeios) + "\n\nO que fazer: " + d.fazer.join("; ") + "\n" + (v ? "\nPassagem consultada em " + hora(v.quando) + "." : "") + "\nConfirme o valor no site oficial antes de pagar." + (C.endereco ? "\n\nVeja fotos, roteiro e links: " + completo(d) : "");
    app.innerHTML = '<header class="capa"><a class="voltar" href="index.html">Todas as viagens</a>' + foto(d) + credito(d) + '<div class="miolo">' + lugar(d) + "<h1>" + x(d.nome) + "</h1><p>" + x(d.frase) + "</p></div></header>" + ajustes(false) +
      '<main class="miolo corpo"><div><section><h2>O que fazer por lá</h2><ul class="tres">' + d.fazer.map(function (f) { return "<li>" + x(f) + "</li>"; }).join("") + "</ul></section>" +
      '<section><h2>Onde ficar</h2><div class="hotel"><h3>' + x(d.hotel.nome) + (d.hotel.nota ? '<span class="nota">' + x(d.hotel.nota) + "</span>" : "") + "</h3><p>" +
      (d.hotel.preco ? "Diária de referência: cerca de " + rs(d.hotel.preco) + ', vista em <a target="_blank" rel="noopener noreferrer" href="' + x(d.hotel.url) + '">' + x(d.hotel.fonte) + "</a> para outra data." : 'Sugestão de <a target="_blank" rel="noopener noreferrer" href="' + x(d.hotel.url) + '">' + x(d.hotel.fonte) + "</a>.") + " Na conta usamos " + rs(d.diaria[est.estilo]) + ' por noite, no estilo escolhido.</p><a class="botao" target="_blank" rel="noopener noreferrer" href="' + x(bk) + '">Ver hotéis nessas datas</a></div></section>' +
      '<section><h2>Roteiro dia a dia</h2><ol class="dias">' + dias + "</ol></section><section><h2>Bom saber</h2><dl><dt>Clima</dt><dd>" + x(d.clima) + "</dd><dt>Se chover</dt><dd>" + x(d.chuva) + "</dd><dt>Dica</dt><dd>" + x(d.dica) + "</dd><dt>Documentos</dt><dd>" +
      (nac(d) ? "Documento oficial com foto." : x(d.documentos) + ' Confirme antes de comprar no <a target="_blank" rel="noopener noreferrer" href="https://www.gov.br/mre/pt-br/assuntos/portal-consular">Portal Consular</a>' + (d.pais === "México" ? ' e no <a target="_blank" rel="noopener noreferrer" href="https://visaelectronica.sre.gob.mx/">site oficial do visto mexicano</a>' : "") + ".") + "</dd></dl></section></div>" +
      '<aside class="conta"><span>Total estimado para os dois</span><div class="grande">' + (i.total == null ? "Falta a passagem" : rs(i.total)) + "</div>" + (i.total == null ? "" : "<div>" + rs(i.total / 2) + " por pessoa</div>") + selo(i.total) + '<div style="margin-top:16px">' + barra(i) + "</div><table>" +
      tr("Passagens", v ? "Ida e volta de " + x(AERO[rota[0]] || rota[0]) + (v.companhias.length ? ", " + x(v.companhias.slice(0, 3).join(", ")) : "") + ". Consultado em " + hora(v.quando) + "." + mov + (v.velho ? " <b>Preço antigo: precisa ser revalidado.</b>" : "") + (n !== noitesVoo ? " Cotado para " + dia(ida) + " a " + dia(data(C.volta)) + "." : "") : "Ainda não encontrado", i.voo) +
      tr("Hotel", n + " noites, estimado", i.hotel) + tr("Comida", (n + 1) + " dias, estimado", i.comida) + tr("Passeios", "Estimado", i.passeios) + tr("Transporte no destino", "Estimado", i.transporte) + tr(x(C.cidade_origem) + " ao aeroporto", "Ida e volta, estimado", i.aeroporto) + tr("Seguro-viagem", "Estimado", i.seguro) + (i.documentos ? tr("Visto", "Estimado", i.documentos) : "") + tr("Reserva para imprevistos", "5% dos gastos da viagem", i.reserva) + "</table>" +
      (v && v.link ? '<a class="botao" target="_blank" rel="noopener noreferrer" href="' + x(v.link.url) + '">' + (v.link.exato ? "Ver este voo na " : "Pesquisar na ") + x(v.link.site) + "</a>" : "") +
      '<a class="botao ' + (v && v.link ? "claro" : "") + '" target="_blank" rel="noopener noreferrer" href="' + x(gf) + '">Comparar no Google Flights</a><a class="botao zap" target="_blank" rel="noopener noreferrer" href="https://wa.me/?text=' + encodeURIComponent(msg) + '">Enviar no WhatsApp</a></aside></main>' + rodape();
  }

  function melhores() {
    var itens = D.destinos.map(function (d) { return { d: d, c: conta(d) }; }).filter(function (k) { return k.c.voo && !k.c.voo.velho; })
      .sort(function (a, b) { return a.c.itens.total - b.c.itens.total; });
    var top = itens.filter(function (k) { return nac(k.d); }).slice(0, 3).concat(itens.filter(function (k) { return !nac(k.d); }).slice(0, 2));
    top.sort(function (a, b) { return a.c.itens.total - b.c.itens.total; });
    return { itens: itens, top: top };
  }
  function periodo() { var fim = mais(est.noites); return dia(ida) + " a " + dia(fim) + " de " + fim.getUTCFullYear(); }

  // Cartao em imagem. O GitHub fotografa esta tela e salva como cartao.jpg.
  function cartaz() {
    est.noites = noitesVoo; est.estilo = 0;
    var um = D.destinos.filter(function (d) { return d.slug === q.get("d"); })[0];
    if (um) return cartazDaViagem(um);
    var top = melhores().top; if (!top.length) { app.innerHTML = ""; return; }
    app.innerHTML = '<div class="cartaz"><header><img src="' + x(fotoUrl(top[0].d)) + '" alt=""><div><h1>Para onde vai a nossa lua de mel?</h1><p>' + periodo() + ", " + est.noites + ' noites</p></div></header><ol>' +
      top.map(function (k, n) { return "<li><b>" + (n + 1) + '</b><img class="mini" src="' + x(fotoUrl(k.d)) + '" alt=""><div><h2>' + x(k.d.nome) + '</h2><p>' + band(k.d) + x(nac(k.d) ? k.d.regiao : k.d.pais) + "</p></div><strong>" + rs(k.c.itens.total) + "</strong></li>"; }).join("") +
      '</ol><footer><p>Vote respondendo com o número</p><small>Total estimado para o casal, com passagem, hotel, comida e passeios. Fotos: ' + top.map(function (k) { return x(k.d.foto.autor); }).join("; ") + ". Wikimedia Commons, licenças no site.</small></footer></div>";
  }

  function cartazDaViagem(d) {
    var c = conta(d), i = c.itens; if (!c.voo) { app.innerHTML = ""; return; }
    var outros = i.total - i.voo - i.hotel - i.comida - i.passeios;
    app.innerHTML = '<div class="cartaz viagem"><header><img src="' + x(fotoUrl(d)) + '" alt=""><div><p class="onde">' + band(d) + x(nac(d) ? d.regiao + ", Brasil" : d.pais) + "</p><h1>" + x(d.nome) + "</h1><p>" + x(d.frase) + '</p></div></header><section><div class="lado"><h2>O que fazer</h2><ul>' +
      d.fazer.slice(0, 3).map(function (k) { return "<li>" + x(k) + "</li>"; }).join("") + "</ul><h2>Quando</h2><p>" + periodo() + ", " + est.noites + ' noites</p></div><table>' +
      [["Passagens", i.voo], ["Hotel", i.hotel], ["Comida", i.comida], ["Passeios", i.passeios], ["Transporte e outros", outros]].map(function (k) { return "<tr><td>" + k[0] + "</td><td>" + rs(k[1]) + "</td></tr>"; }).join("") +
      '</table></section><footer><div><p>Total do casal</p><strong>' + rs(i.total) + "</strong></div><small>Valor estimado. Confirme no site oficial antes de pagar. Foto: " + x(d.foto.autor) + ", " + x(d.foto.licenca) + ", Wikimedia Commons.</small></footer></div>";
  }

  function enviar() {
    document.title = "Enviar ao grupo";
    var m = melhores(), itens = m.itens, top = m.top, quando = periodo(), padrao = est.noites === noitesVoo && !est.estilo;
    var versao = "?" + encodeURIComponent(D.atualizado);
    var nota = est.noites !== noitesVoo ? "\n_Passagens cotadas para " + dia(ida) + " a " + dia(data(C.volta)) + "._" : "";
    var casa = C.endereco + "/" + (padrao ? "" : "?n=" + est.noites + "&e=" + est.estilo);
    function uma(k) {
      var i = k.c.itens;
      return emoji(k.d) + " *" + k.d.nome + "*\n_" + k.d.frase + "_\n\n🌴 *O que fazer lá*\n" + k.d.fazer.slice(0, 3).map(function (f) { return "• " + f; }).join("\n") + "\n\n📅 " + quando + "\n🌙 " + est.noites + " noites\n\n✈️ Passagens: " + rs(i.voo) + "\n🏨 Hotel: " + rs(i.hotel) + "\n🍽️ Comida: " + rs(i.comida) + "\n🎟️ Passeios: " + rs(i.passeios) + "\n🚗 Transporte e outros: " + rs(i.total - i.voo - i.hotel - i.comida - i.passeios) + "\n\n💰 *Total do casal: " + rs(i.total) + "*\n" + (C.endereco ? "\n📸 Fotos, roteiro e onde reservar:\n" + completo(k.d) + "\n" : "") + "\n_Valor estimado. Passagem vista em " + hora(k.c.voo.quando) + "._" + nota;
    }
    var resumo = "💍 *Para onde vai a nossa lua de mel?*\n📅 " + quando + ", " + est.noites + " noites\n\n" +
      top.map(function (k, n) { return (n + 1) + "️⃣ " + emoji(k.d) + " *" + k.d.nome + "*\n💰 " + rs(k.c.itens.total) + " o casal"; }).join("\n\n") +
      (C.endereco ? "\n\n📸 *Veja fotos, roteiro e valores:*\n" + casa : "") + "\n\n🗳️ *Vote respondendo com o número!*\n_Valores estimados, com passagem, hotel, comida e passeios._" + nota;
    function cartao(titulo, texto, capa) {
      return '<section class="msg"><h2>' + titulo + "</h2>" + (capa ? '<img class="previa" src="' + capa + '" alt="Cartão da mensagem" loading="lazy" onerror="this.remove()">' : "") + '<pre>' + x(texto) + '</pre><a class="botao zap" target="_blank" rel="noopener noreferrer"' + ' href="https://wa.me/?text=' + encodeURIComponent(texto) + '">Enviar no WhatsApp</a></section>';
    }
    app.innerHTML = ajustes(false) + '<main class="miolo envio"><h1>Enviar ao grupo</h1><p>Toque em enviar, escolha o WhatsApp e o grupo. No celular, cada mensagem vai com o cartão da viagem.</p>' +
      (C.endereco ? "" : '<p class="aviso"><b>O site ainda não está na internet.</b> As mensagens saem sem link até você publicar.</p>') +
      (itens.length ? cartao("As " + top.length + " melhores, para votar", resumo, padrao ? "cartao.jpg" + versao : "") + itens.map(function (k) { return cartao(band(k.d) + x(k.d.nome), uma(k), padrao ? "cartoes/" + k.d.slug + ".jpg" + versao : ""); }).join("") : '<p class="aviso">Ainda não há preços recentes. Rode a pesquisa.</p>') +
      '<p><a href="index.html">Ver o site como o grupo vê</a></p></main>';
    // No celular, compartilha a imagem com o texto. Sem suporte, segue o link so com texto.
    if (!navigator.canShare || !window.fetch || !matchMedia("(pointer:coarse)").matches) return;
    app.querySelectorAll(".previa").forEach(function (img) {
      var s = img.closest(".msg"), b = s.querySelector(".zap"), texto = s.querySelector("pre").textContent;
      function preparar() {
        fetch(img.src).then(function (r) { if (!r.ok) throw 0; return r.blob(); }).then(function (f) {
          var pacote = { files: [new File([f], "lua-de-mel.jpg", { type: "image/jpeg" })], text: texto };
          if (navigator.canShare(pacote)) b.addEventListener("click", function (e) { e.preventDefault(); navigator.share(pacote).catch(function (er) { if (er.name !== "AbortError") location.href = b.href; }); });
        }).catch(function () { });
      }
      if (img.complete && img.naturalWidth) preparar(); else img.addEventListener("load", preparar, { once: true });
    });
  }

  var tela = { destino: destino, enviar: enviar, cartaz: cartaz }[document.body.dataset.pagina] || lista;
  document.addEventListener("error", function (e) { if (e.target.tagName === "IMG" && !e.target.classList.contains("bandeira")) e.target.style.visibility = "hidden"; }, true);
  document.addEventListener("click", function (e) {
    var b = e.target.closest("button[data-k]"); if (!b) return;
    var k = b.dataset.k, v = b.dataset.v; est[k] = k === "onde" ? v : +v;
    try { localStorage.setItem("ajustes", JSON.stringify(est)); } catch (err) { }
    var y = window.scrollY; tela(); window.scrollTo(0, y);
    var novo = document.querySelector('button[data-k="' + k + '"][data-v="' + v + '"]'); if (novo) novo.focus({ preventScroll: true });
  });
  tela();
})();
