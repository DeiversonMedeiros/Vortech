(() => {
  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];

  let tiposDoc = [];
  let etapasMeta = [];
  let podeGravar = true;
  let acessosAtuais = null;
  let meuUsuarioId = 0;
  let permAlvoId = null;
  let usuarioMarcadoId = null;
  let modoNovoUsuario = false;
  let avisoAbertoId = 0;
  let linhaNovaEsperandoId = 0;
  let siteAberto = null;
  let viewAtiva = "painel";
  let restaurandoUi = false;
  const UI_STORAGE_KEY = "vortech-sites-ui-v01";
  const ABA_SESSION_KEY = "vortech_aba";
  const REINICIO_KEY = "vortech-sites-reinicio";
  const REINICIO_PRAZO_MS = 10 * 60 * 1000;
  const VIEWS_OK = new Set([
    "painel",
    "visao-geral",
    "sites",
    "resumo",
    "rollout",
    "docs",
    "financeiro",
    "relatorios",
    "importar",
  ]);
  if ($("#view-usuarios")) VIEWS_OK.add("usuarios");
  let baseColunas = [];
  let baseLinhas = [];
  let baseVisiveis = [];
  let sitesFiltros = {};
  let sitesOrdem = null;
  let sitesPainelAberto = null;
  let resumoFiltros = {};
  let resumoOrdem = null;
  let resumoPainelAberto = null;
  let baseSel = null;
  let baseFoco = null;
  let baseArrastando = false;
  let exclusaoAguardandoClique = false;
  let exclusaoEmCurso = false;
  let criandoLinhaSite = false;
  const baseUndo = new Map();
  let docsTodos = [];
  let docsColunas = [];
  let docsFiltros = {};
  let docsOrdem = null;
  let docsPainelAberto = null;
  let rolloutTodos = [];
  let rolloutEtapas = [];
  let rolloutColunas = [];
  let rolloutFiltros = {};
  let rolloutOrdem = null;
  let rolloutPainelAberto = null;
  let finSites = [];
  let finSiteId = null;
  let finDados = null;
  let finBusca = "";
  let painelDados = null;
  let usuariosLista = [];

  function lerEstadoUi() {
    try {
      const bruto = localStorage.getItem(UI_STORAGE_KEY);
      if (!bruto) return null;
      const dados = JSON.parse(bruto);
      return dados && typeof dados === "object" ? dados : null;
    } catch {
      return null;
    }
  }

  function coletarEstadoUi() {
    const filtrosSites = {};
    Object.entries(sitesFiltros).forEach(([chave, sel]) => {
      if (sel instanceof Set) filtrosSites[chave] = [...sel];
    });
    const filtrosRollout = {};
    Object.entries(rolloutFiltros).forEach(([chave, sel]) => {
      if (sel instanceof Set) filtrosRollout[chave] = [...sel];
    });
    return {
      view: viewAtiva,
      sites: {
        filtros: filtrosSites,
        busca: ($("#sites-busca") && $("#sites-busca").value) || "",
        projeto: ($("#sites-projeto") && $("#sites-projeto").value) || "",
        status: ($("#sites-status-filtro") && $("#sites-status-filtro").value) || "",
      },
      resumo: {
        filtros: Object.fromEntries(
          Object.entries(resumoFiltros)
            .filter(([, sel]) => sel instanceof Set)
            .map(([chave, sel]) => [chave, [...sel]])
        ),
        busca: ($("#resumo-busca") && $("#resumo-busca").value) || "",
        projeto: ($("#resumo-projeto") && $("#resumo-projeto").value) || "",
      },
      rollout: {
        filtros: filtrosRollout,
        busca: ($("#rollout-busca") && $("#rollout-busca").value) || "",
      },
      docs: {
        projeto: ($("#docs-projeto") && $("#docs-projeto").value) || "",
        busca: ($("#docs-busca") && $("#docs-busca").value) || "",
      },
      usuarios: {
        busca: ($("#usuarios-busca") && $("#usuarios-busca").value) || "",
      },
      visao: {
        projeto: ($("#visao-projeto") && $("#visao-projeto").value) || "",
        busca: ($("#visao-busca") && $("#visao-busca").value) || "",
      },
      financeiro: {
        siteId: finSiteId ? Number(finSiteId) : null,
        busca: ($("#fin-busca") && $("#fin-busca").value) || finBusca || "",
      },
      drawerSiteId: siteAberto && siteAberto.id ? Number(siteAberto.id) : null,
    };
  }

  function salvarEstadoUi() {
    if (restaurandoUi) return;
    try {
      localStorage.setItem(UI_STORAGE_KEY, JSON.stringify(coletarEstadoUi()));
    } catch {
      /* quota / privado */
    }
  }

  function ehReloadMesmaAba() {
    try {
      const nav = performance.getEntriesByType("navigation")[0];
      if (nav && nav.type === "reload") return true;
    } catch {
      /* Navigation Timing 2 ausente */
    }
    try {
      if (typeof performance.navigation !== "undefined" && performance.navigation.type === 1) {
        return true;
      }
    } catch {
      /* Navigation Timing 1 ausente */
    }
    return false;
  }

  function lerAbaSessao() {
    try {
      const aba = sessionStorage.getItem(ABA_SESSION_KEY);
      if (aba && VIEWS_OK.has(aba)) return aba;
    } catch {
      /* sessionStorage bloqueado */
    }
    return null;
  }

  function salvarAbaSessao(aba) {
    if (!VIEWS_OK.has(aba)) return;
    try {
      sessionStorage.setItem(ABA_SESSION_KEY, aba);
    } catch {
      /* sessionStorage bloqueado */
    }
  }

  function chavePermissao(area) {
    return area === "resumo" ? "sites" : area;
  }

  function podeLerArea(area) {
    if (!acessosAtuais || !acessosAtuais.menu) return true;
    const item = acessosAtuais.menu[chavePermissao(area)];
    return !!(item && item.leitura);
  }

  function podeEscreverArea(area) {
    if (!acessosAtuais || !acessosAtuais.menu) return true;
    const item = acessosAtuais.menu[chavePermissao(area)];
    return !!(item && item.leitura && item.escrita);
  }

  function primeiraAbaPermitida() {
    const ordem = [
      "painel",
      "visao-geral",
      "docs",
      "sites",
      "resumo",
      "financeiro",
      "relatorios",
      "rollout",
      "importar",
      "usuarios",
    ];
    for (const nome of ordem) {
      if (VIEWS_OK.has(nome) && podeLerArea(nome) && document.getElementById(`view-${nome}`)) {
        return nome;
      }
    }
    return "painel";
  }

  function abaInicial() {
    const daSessao = lerAbaSessao();
    if (daSessao && VIEWS_OK.has(daSessao) && podeLerArea(daSessao)) return daSessao;
    if (ehReloadMesmaAba()) {
      const estado = lerEstadoUi();
      if (estado && VIEWS_OK.has(estado.view) && podeLerArea(estado.view)) return estado.view;
    }
    return primeiraAbaPermitida();
  }

  function ehMesmaJanela() {
    return !!lerAbaSessao() || ehReloadMesmaAba();
  }

  function linhaVisivelDaTabela() {
    const secao = document.querySelector(`#view-${viewAtiva}`);
    const wrap = secao ? secao.querySelector(".table-wrap") : null;
    if (!wrap) return { linhaSiteId: null, scrollTop: 0, scrollLeft: 0 };
    const limite = wrap.getBoundingClientRect().top + 1;
    let linhaSiteId = null;
    wrap.querySelectorAll("tbody tr").forEach((tr) => {
      if (linhaSiteId) return;
      if (tr.getBoundingClientRect().bottom <= limite) return;
      const marcado = tr.dataset.id
        ? tr
        : tr.querySelector("[data-id],[data-site]");
      const bruto = marcado
        ? marcado.dataset.id || marcado.dataset.site
        : "";
      const id = Number(bruto);
      if (Number.isFinite(id) && id > 0) linhaSiteId = id;
    });
    return {
      linhaSiteId,
      scrollTop: wrap.scrollTop,
      scrollLeft: wrap.scrollLeft,
    };
  }

  function gravarPontoReinicio() {
    const estado = coletarEstadoUi();
    const linha = linhaVisivelDaTabela();
    estado.linhaSiteId = linha.linhaSiteId;
    estado.scrollTop = linha.scrollTop;
    estado.scrollLeft = linha.scrollLeft;
    try {
      localStorage.setItem(
        REINICIO_KEY,
        JSON.stringify({ peloBotao: true, em: Date.now(), estado })
      );
    } catch {
      /* quota / privado */
    }
  }

  function apagarPontoReinicio() {
    try {
      localStorage.removeItem(REINICIO_KEY);
    } catch {
      /* storage bloqueado */
    }
  }

  function consumirReinicio() {
    let bruto = null;
    try {
      bruto = localStorage.getItem(REINICIO_KEY);
    } catch {
      return null;
    }
    if (!bruto) return null;
    apagarPontoReinicio();
    try {
      const pacote = JSON.parse(bruto);
      if (!pacote || pacote.peloBotao !== true || !pacote.estado) return null;
      const em = Number(pacote.em);
      if (!Number.isFinite(em)) return null;
      const idade = Date.now() - em;
      if (idade < 0 || idade > REINICIO_PRAZO_MS) return null;
      if (!VIEWS_OK.has(pacote.estado.view)) return null;
      return pacote.estado;
    } catch {
      return null;
    }
  }

  function rolarAteLinha(estado) {
    if (!estado) return;
    const secao = document.querySelector(`#view-${estado.view}`);
    const wrap = secao ? secao.querySelector(".table-wrap") : null;
    if (!wrap) return;
    const id = Number(estado.linhaSiteId);
    const alvo =
      Number.isFinite(id) && id > 0
        ? wrap.querySelector(`tbody tr[data-id="${id}"]`)
        : null;
    if (alvo) {
      const thead = wrap.querySelector("thead");
      const folga = thead ? thead.getBoundingClientRect().height : 0;
      const destino =
        wrap.scrollTop +
        (alvo.getBoundingClientRect().top - wrap.getBoundingClientRect().top) -
        folga;
      wrap.scrollTop = Math.max(0, destino);
    } else if (Number.isFinite(Number(estado.scrollTop))) {
      wrap.scrollTop = Number(estado.scrollTop);
    }
    if (Number.isFinite(Number(estado.scrollLeft))) {
      wrap.scrollLeft = Number(estado.scrollLeft);
    }
  }

  function aplicarFiltrosSalvos(estado) {
    if (!estado) return;
    const sites = estado.sites || {};
    const filtros = sites.filtros || {};
    sitesFiltros = {};
    Object.entries(filtros).forEach(([chave, lista]) => {
      if (Array.isArray(lista)) sitesFiltros[chave] = new Set(lista.map(String));
    });
    if (sites.busca != null && $("#sites-busca")) {
      $("#sites-busca").value = String(sites.busca);
    }
    if ($("#sites-projeto") && sites.projeto != null) {
      const projSites = String(sites.projeto);
      $("#sites-projeto").value =
        projSites === "" || PROJETOS_OFICIAIS.includes(projSites) ? projSites : "";
    }
    if ($("#sites-status-filtro") && sites.status != null) {
      const stSites = String(sites.status);
      $("#sites-status-filtro").value =
        ["", "em_andamento", "atrasados", "concluido", "cancelado"].includes(stSites) ? stSites : "";
    }
    const resumo = estado.resumo || {};
    const filtrosResumo = resumo.filtros || {};
    resumoFiltros = {};
    Object.entries(filtrosResumo).forEach(([chave, lista]) => {
      if (Array.isArray(lista)) resumoFiltros[chave] = new Set(lista.map(String));
    });
    if (resumo.busca != null && $("#resumo-busca")) {
      $("#resumo-busca").value = String(resumo.busca);
    }
    if ($("#resumo-projeto") && resumo.projeto != null) {
      const projResumo = String(resumo.projeto);
      $("#resumo-projeto").value =
        projResumo === "" || PROJETOS_OFICIAIS.includes(projResumo) ? projResumo : "";
    }
    const rollout = estado.rollout || {};
    const filtrosRollout = rollout.filtros || {};
    rolloutFiltros = Object.fromEntries(
      Object.entries(filtrosRollout).map(([chave, lista]) => [
        chave,
        new Set(Array.isArray(lista) ? lista.map(String) : []),
      ])
    );
    if (rollout.busca != null && $("#rollout-busca")) {
      $("#rollout-busca").value = String(rollout.busca);
    }
    const docs = estado.docs || {};
    if ($("#docs-projeto") && docs.projeto != null) {
      $("#docs-projeto").value = String(docs.projeto);
    }
    if (docs.busca != null && $("#docs-busca")) {
      $("#docs-busca").value = String(docs.busca);
    }
    const usuarios = estado.usuarios || {};
    if (usuarios.busca != null && $("#usuarios-busca")) {
      $("#usuarios-busca").value = String(usuarios.busca);
    }
    const visao = estado.visao || {};
    if ($("#visao-projeto") && visao.projeto != null) {
      visaoProjetoSalvo = String(visao.projeto);
      $("#visao-projeto").value = visaoProjetoSalvo;
    }
    if (visao.busca != null && $("#visao-busca")) {
      $("#visao-busca").value = String(visao.busca);
    }
    const fin = estado.financeiro || {};
    if (fin.busca != null && $("#fin-busca")) {
      $("#fin-busca").value = String(fin.busca);
      finBusca = String(fin.busca);
    }
    if (fin.siteId != null && Number(fin.siteId) > 0) {
      finSiteId = Number(fin.siteId);
    }
  }

  function menuAberto() {
    const wrap = $("#menu-wrap");
    return !!(wrap && wrap.classList.contains("aberto"));
  }

  function posicionarMenuFlutuante() {
    const btn = $("#menu-btn");
    const lista = $("#menu-lista");
    if (!btn || !lista) return;
    const caixa = btn.getBoundingClientRect();
    const margem = 8;
    let esquerda = Math.round(caixa.left);
    const largura = lista.offsetWidth || 260;
    if (esquerda + largura > window.innerWidth - margem) {
      esquerda = Math.max(margem, window.innerWidth - largura - margem);
    }
    lista.style.top = `${Math.round(caixa.bottom + 6)}px`;
    lista.style.left = `${esquerda}px`;
  }

  const VIEWS_TABELAS = new Set([
    "visao-geral",
    "sites",
    "resumo",
    "rollout",
    "importar",
  ]);

  function fecharSubmenus() {
    $$(".menu-grupo").forEach((grupo) => {
      grupo.classList.remove("aberto", "fixado");
      const pai = grupo.querySelector(".menu-pai");
      const sub = grupo.querySelector(".menu-submenu");
      if (pai) pai.setAttribute("aria-expanded", "false");
      if (sub) sub.hidden = true;
    });
  }

  function abrirSubmenu(grupo) {
    if (!grupo) return;
    fecharSubmenus();
    const pai = grupo.querySelector(".menu-pai");
    const sub = grupo.querySelector(".menu-submenu");
    grupo.classList.add("aberto");
    if (pai) pai.setAttribute("aria-expanded", "true");
    if (sub) sub.hidden = false;
  }

  function alternarSubmenu(grupo) {
    if (!grupo) return;
    if (grupo.classList.contains("aberto")) fecharSubmenus();
    else abrirSubmenu(grupo);
  }

  function marcarPaiTabelasAtivo(view) {
    const pai = $("#menu-pai-tabelas");
    if (!pai) return;
    pai.classList.toggle("active", VIEWS_TABELAS.has(view));
  }

  function fecharMenu() {
    const wrap = $("#menu-wrap");
    const btn = $("#menu-btn");
    const lista = $("#menu-lista");
    fecharSubmenus();
    if (wrap) wrap.classList.remove("aberto");
    if (btn) btn.setAttribute("aria-expanded", "false");
    if (lista) {
      lista.hidden = true;
      lista.classList.remove("menu-flutuante");
      lista.style.top = "";
      lista.style.left = "";
      if (wrap && lista.parentElement !== wrap) wrap.appendChild(lista);
    }
  }

  function abrirMenu() {
    const wrap = $("#menu-wrap");
    const btn = $("#menu-btn");
    const lista = $("#menu-lista");
    fecharSubmenus();
    if (wrap) wrap.classList.add("aberto");
    if (btn) btn.setAttribute("aria-expanded", "true");
    if (lista) {
      lista.hidden = false;
      lista.classList.add("menu-flutuante");
      document.body.appendChild(lista);
      posicionarMenuFlutuante();
    }
  }

  function alternarMenu() {
    if (menuAberto()) fecharMenu();
    else abrirMenu();
  }

  function showView(name, opcoes) {
    const opts = opcoes || {};
    let view = VIEWS_OK.has(name) ? name : "painel";
    if (!podeLerArea(view) || !document.getElementById(`view-${view}`)) {
      view = primeiraAbaPermitida();
    }
    viewAtiva = view;
    $$(".view").forEach((v) => v.classList.add("hidden"));
    const target = $(`#view-${view}`);
    if (target) target.classList.remove("hidden");
    agendarPosicaoColunasFixas();
    $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === view));
    marcarPaiTabelasAtivo(view);
    const rotuloMenu = $(".menu-btn-rotulo");
    if (rotuloMenu) rotuloMenu.textContent = "Menu";
    fecharMenu();
    if (!opts.semCarregar) {
      if (view === "painel") loadPainel();
      if (view === "sites") loadSites();
      if (view === "resumo") loadResumo();
      if (view === "rollout") loadRollout();
      if (view === "docs") loadDocs();
      if (view === "financeiro") loadFinanceiro();
      if (view === "visao-geral") loadVisaoGeral();
      if (view === "usuarios") loadUsuarios();
    }
    salvarAbaSessao(view);
    salvarEstadoUi();
  }

  $$(".tab").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      showView(btn.dataset.view);
    });
  });
  $$(".menu-grupo").forEach((grupo) => {
    grupo.addEventListener("mouseenter", () => {
      abrirSubmenu(grupo);
    });
    grupo.addEventListener("mouseleave", () => {
      if (!grupo.classList.contains("fixado")) fecharSubmenus();
    });
  });
  $$(".menu-pai").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      const grupo = btn.closest(".menu-grupo");
      if (!grupo) return;
      if (grupo.classList.contains("aberto") && grupo.classList.contains("fixado")) {
        grupo.classList.remove("fixado");
        fecharSubmenus();
        return;
      }
      $$(".menu-grupo").forEach((g) => g.classList.remove("fixado"));
      abrirSubmenu(grupo);
      grupo.classList.add("fixado");
    });
  });
  $$("#menu-lista > .tab").forEach((item) => {
    item.addEventListener("mouseenter", () => {
      $$(".menu-grupo").forEach((g) => g.classList.remove("fixado"));
      fecharSubmenus();
    });
  });
  const menuBtn = $("#menu-btn");
  if (menuBtn) {
    menuBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      alternarMenu();
    });
  }

  async function pedirReinicio(botao) {
    if (botao) botao.disabled = true;
    gravarPontoReinicio();
    try {
      const res = await fetch("/api/reiniciar-programa", {
        method: "POST",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      let data = {};
      try {
        data = await res.json();
      } catch {
        data = {};
      }
      if (res.status === 401) {
        window.location.href = "/login";
        return;
      }
      if (!res.ok || data.ok === false) {
        apagarPontoReinicio();
        if (botao) botao.disabled = false;
        window.alert(data.erro || "Não consegui abrir o sistema de novo.");
        return;
      }
      if (data.recarregar) {
        window.location.reload();
        return;
      }
    } catch {
      /* a ligação cai porque o programa está fechando */
    }
    window.close();
    window.setTimeout(() => {
      document.body.className = "pagina-reabrir";
      document.body.innerHTML =
        '<p class="aviso-reabrir">Pode fechar esta janela. O sistema está abrindo de novo.</p>';
    }, 300);
  }

  let chatPara = "todos";
  let chatPainel = null;
  let chatImagemArquivo = null;
  let chatImagemUrl = "";
  let chatResizeAtivo = null;
  let chatUltimaAssinatura = "";
  let chatUltimoParaRenderizado = "";
  let chatUltimaAssinaturaSelect = "";
  let chatIdsRenderizados = [];
  let chatRequisicaoSeq = 0;
  let chatTimerId = 0;
  let chatUsuarioInteragiuScroll = false;

  const caixaChatMensagensInicial = $("#chat-mensagens");
  if (caixaChatMensagensInicial) {
    const marcarLeituraScrollChat = () => {
      const dist =
        caixaChatMensagensInicial.scrollHeight -
        caixaChatMensagensInicial.scrollTop -
        caixaChatMensagensInicial.clientHeight;
      chatUsuarioInteragiuScroll = dist > 32;
    };
    caixaChatMensagensInicial.addEventListener("scroll", marcarLeituraScrollChat, { passive: true });
    caixaChatMensagensInicial.addEventListener("wheel", () => {
      chatUsuarioInteragiuScroll = true;
    }, { passive: true });
    caixaChatMensagensInicial.addEventListener("pointerdown", () => {
      chatUsuarioInteragiuScroll = true;
    }, { passive: true });
    caixaChatMensagensInicial.addEventListener("touchstart", () => {
      chatUsuarioInteragiuScroll = true;
    }, { passive: true });
  }

  function chaveChatVistoLegado() {
    const usuario = Number(meuUsuarioId) || 0;
    return `vortech-chat-visto-${usuario}`;
  }

  function chaveChatVistos() {
    const usuario = Number(meuUsuarioId) || 0;
    return `vortech-chat-vistos-${usuario}`;
  }

  function lerChatVistoLegado() {
    try {
      return Number(localStorage.getItem(chaveChatVistoLegado()) || 0);
    } catch {
      return 0;
    }
  }

  function lerMapaChatVistos() {
    try {
      const bruto = localStorage.getItem(chaveChatVistos());
      if (!bruto) return {};
      const dados = JSON.parse(bruto);
      return dados && typeof dados === "object" ? dados : {};
    } catch {
      return {};
    }
  }

  function vistoChatDe(para) {
    const mapa = lerMapaChatVistos();
    return Math.max(Number(mapa[String(para)] || 0), lerChatVistoLegado());
  }

  function gravarChatVistoPara(para, id) {
    const n = Number(id) || 0;
    const chave = String(para || "");
    if (!n || !chave || !meuUsuarioId) return;
    const mapa = lerMapaChatVistos();
    mapa[chave] = Math.max(Number(mapa[chave] || 0), n, lerChatVistoLegado());
    try {
      localStorage.setItem(chaveChatVistos(), JSON.stringify(mapa));
    } catch {
      /* storage bloqueado */
    }
  }

  function chatEstaAberto() {
    const caixa = $("#chat-janela");
    return !!(caixa && !caixa.classList.contains("hidden"));
  }

  function ultimaRecebidaChat(conv) {
    let max = 0;
    (conv && conv.mensagens ? conv.mensagens : []).forEach((msg) => {
      if (msg && !msg.meu) max = Math.max(max, Number(msg.id) || 0);
    });
    return max;
  }

  function conversaChatTemNova(conv) {
    if (!conv) return false;
    return ultimaRecebidaChat(conv) > vistoChatDe(conv.para);
  }

  function conversasComNova(data) {
    return ((data && data.conversas) || []).filter((conv) => conversaChatTemNova(conv));
  }

  function paraComMensagemNova(data) {
    let melhor = "";
    let melhorId = 0;
    conversasComNova(data).forEach((conv) => {
      const id = ultimaRecebidaChat(conv);
      if (id > melhorId) {
        melhorId = id;
        melhor = String(conv.para || "");
      }
    });
    return melhor;
  }

  function rotuloChatPara(titulo, temNova) {
    const nome = String(titulo || "Pessoa").trim() || "Pessoa";
    return temNova ? `● ${nome}` : nome;
  }

  function garantirBadgeChat(btn) {
    let badge = $(".chat-badge", btn);
    if (badge) return badge;
    badge = document.createElement("span");
    badge.className = "chat-badge";
    badge.hidden = true;
    badge.setAttribute("aria-hidden", "true");
    btn.appendChild(badge);
    return badge;
  }

  function marcarBotaoChat(data) {
    const btn = $("#btn-chat");
    if (!btn) return;
    const novas = conversasComNova(data || chatPainel || {});
    const qtd = novas.length;
    const tem = qtd > 0 && !chatEstaAberto();
    btn.classList.toggle("chat-tem-novo", tem);
    const badge = garantirBadgeChat(btn);
    if (tem) {
      badge.hidden = false;
      badge.textContent = qtd > 9 ? "9+" : String(qtd);
      const nomes = novas.map((c) => c.titulo || "Pessoa").slice(0, 3).join(", ");
      btn.title = qtd === 1
        ? `Mensagem nova de ${nomes}`
        : `${qtd} conversas com mensagem nova${nomes ? `: ${nomes}` : ""}`;
    } else {
      badge.hidden = true;
      badge.textContent = "";
      btn.title = "CHAT";
    }
  }

  function criarElementoMensagemChat(msg) {
    const bloco = document.createElement("div");
    bloco.className = msg.meu ? "chat-msg chat-msg-minha" : "chat-msg chat-msg-outra";
    const quem = document.createElement("strong");
    quem.textContent = msg.autor || "Pessoa";
    bloco.appendChild(quem);
    const textoMsg = String(msg.texto || "");
    if (textoMsg) {
      const texto = document.createElement("p");
      texto.textContent = textoMsg;
      bloco.appendChild(texto);
    }
    const imagem = String(msg.imagem || "").trim();
    if (imagem) {
      const figura = document.createElement("img");
      figura.src = `/api/arquivos/${encodeURI(imagem)}`;
      figura.alt = "Imagem do chat";
      figura.decoding = "async";
      bloco.appendChild(figura);
    }
    return bloco;
  }

  function desenharChat(data, opcoes) {
    const sel = $("#chat-para");
    const caixa = $("#chat-mensagens");
    const avisoNovo = $("#chat-novas");
    if (!sel || !caixa) return;
    chatPainel = data || chatPainel;
    const aoAbrir = !!(opcoes && opcoes.aoAbrir);
    if (aoAbrir) {
      const destino = paraComMensagemNova(data);
      if (destino) chatPara = destino;
    }
    const guardado = chatPara || sel.value || "todos";
    const abertoAgora = chatEstaAberto();
    if (abertoAgora) {
      const convAbrir = ((data && data.conversas) || []).find(
        (item) => String(item.para) === String(guardado)
      );
      if (convAbrir) {
        const ids = (convAbrir.mensagens || []).map((m) => Number(m.id) || 0);
        gravarChatVistoPara(guardado, ids.length ? Math.max(...ids) : 0);
      }
    }
    const novas = conversasComNova(data);
    const mapaTitulo = { todos: "Todos" };
    (data.pessoas || []).forEach((pessoa) => {
      const id = String(pessoa.id || "");
      if (!id) return;
      const nome = String(pessoa.nome || "").trim();
      const login = String(pessoa.login || "").trim();
      mapaTitulo[id] = nome || login || "Pessoa";
    });
    (data.conversas || []).forEach((conv) => {
      const id = String(conv.para || "");
      if (id) mapaTitulo[id] = conv.titulo || mapaTitulo[id] || "Pessoa";
    });
    const ordem = ["todos"];
    const vistos = new Set(["todos"]);
    (data.pessoas || []).forEach((pessoa) => {
      const id = String(pessoa.id || "");
      if (!id || vistos.has(id)) return;
      vistos.add(id);
      ordem.push(id);
    });
    (data.conversas || []).forEach((conv) => {
      const id = String(conv.para || "");
      if (!id || vistos.has(id)) return;
      vistos.add(id);
      ordem.push(id);
    });
    const opcoesSelect = ordem.map((id) => {
      const conv = ((data && data.conversas) || []).find((item) => String(item.para) === id);
      return {
        id,
        rotulo: rotuloChatPara(mapaTitulo[id] || id, conversaChatTemNova(conv)),
      };
    });
    const assinaturaSelect = opcoesSelect.map((o) => `${o.id}:${o.rotulo}`).join("|");
    chatPara = vistos.has(String(guardado)) ? String(guardado) : "todos";
    if (assinaturaSelect !== chatUltimaAssinaturaSelect) {
      sel.replaceChildren();
      opcoesSelect.forEach((item) => {
        const op = document.createElement("option");
        op.value = item.id;
        op.textContent = item.rotulo;
        sel.appendChild(op);
      });
      chatUltimaAssinaturaSelect = assinaturaSelect;
    }
    if (sel.value !== chatPara) sel.value = chatPara;

    const conv = ((data && data.conversas) || []).find(
      (item) => String(item.para) === String(chatPara)
    );
    const msgs = conv && Array.isArray(conv.mensagens) ? conv.mensagens : [];
    const forcarFundo = !!(opcoes && opcoes.forcarFundo);
    const trocouConversa = String(chatUltimoParaRenderizado) !== String(chatPara);
    const assinaturaAtual = `${chatPara}|${msgs
      .map((m) => `${Number(m.id) || 0}:${String(m.texto || "").length}:${String(m.imagem || "")}`)
      .join(",")}`;
    const idsAtuais = msgs.map((m) => Number(m.id) || 0);
    const distanciaDoFundo = caixa.scrollHeight - caixa.scrollTop - caixa.clientHeight;
    const estavaNoFinal = distanciaDoFundo <= 24 && !chatUsuarioInteragiuScroll;
    const podeRolarAoFinal = (aoAbrir || forcarFundo || trocouConversa) && !chatUsuarioInteragiuScroll;

    if (assinaturaAtual === chatUltimaAssinatura && !trocouConversa) {
      if (podeRolarAoFinal && msgs.length) {
        caixa.scrollTop = caixa.scrollHeight;
      }
    } else {
      const somenteNovasNoFim =
        !trocouConversa &&
        chatIdsRenderizados.length > 0 &&
        idsAtuais.length > chatIdsRenderizados.length &&
        chatIdsRenderizados.every((id, idx) => idsAtuais[idx] === id);

      if (somenteNovasNoFim) {
        const novasMsgs = msgs.slice(chatIdsRenderizados.length);
        novasMsgs.forEach((msg) => {
          caixa.appendChild(criarElementoMensagemChat(msg));
        });
        if (podeRolarAoFinal || estavaNoFinal) {
          caixa.scrollTop = caixa.scrollHeight;
        }
      } else {
        const scrollAnterior = caixa.scrollTop;
        caixa.replaceChildren();
        if (!msgs.length) {
          const vazio = document.createElement("p");
          vazio.className = "chat-vazio";
          vazio.textContent = "Nenhuma mensagem.";
          caixa.appendChild(vazio);
        } else {
          msgs.forEach((msg) => {
            caixa.appendChild(criarElementoMensagemChat(msg));
          });
          if (podeRolarAoFinal || estavaNoFinal) {
            caixa.scrollTop = caixa.scrollHeight;
          } else {
            caixa.scrollTop = scrollAnterior;
          }
        }
      }
      chatUltimaAssinatura = assinaturaAtual;
      chatUltimoParaRenderizado = String(chatPara);
      chatIdsRenderizados = idsAtuais;
    }
    if (avisoNovo) {
      const outras = novas.filter((item) => String(item.para) !== String(chatPara));
      if (outras.length) {
        avisoNovo.hidden = false;
        avisoNovo.textContent = outras.length === 1
          ? `Há mensagem nova de ${outras[0].titulo || "outra pessoa"}. Escolha no campo Para.`
          : `Há mensagem nova em ${outras.length} conversas. Escolha no campo Para (●).`;
      } else {
        avisoNovo.hidden = true;
        avisoNovo.textContent = "";
      }
    }
    marcarBotaoChat(data);
  }

  async function consultarChat(opcoes) {
    const seq = ++chatRequisicaoSeq;
    try {
      const res = await fetch("/api/chat", {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (res.status === 401) return;
      const data = await res.json().catch(() => ({}));
      if (!data || data.ok === false) return;
      if (seq !== chatRequisicaoSeq) return;
      chatPainel = data;
      if (chatEstaAberto()) desenharChat(data, opcoes);
      else marcarBotaoChat(data);
    } catch {
      /* tenta de novo no próximo ciclo */
    }
  }

  function fecharChat() {
    const caixa = $("#chat-janela");
    if (caixa) caixa.classList.add("hidden");
    chatUltimaAssinatura = "";
    chatUltimoParaRenderizado = "";
    chatUltimaAssinaturaSelect = "";
    chatIdsRenderizados = [];
    chatUsuarioInteragiuScroll = false;
    limparPreviaChat();
    const aviso = $("#chat-aviso");
    if (aviso) {
      aviso.hidden = true;
      aviso.textContent = "";
    }
    const avisoNovo = $("#chat-novas");
    if (avisoNovo) {
      avisoNovo.hidden = true;
      avisoNovo.textContent = "";
    }
    marcarBotaoChat(chatPainel);
  }

  function chaveChatTamanho() {
    return `vortech_chat_tamanho_${meuUsuarioId || 0}`;
  }

  function lerChatTamanho() {
    try {
      const bruto = localStorage.getItem(chaveChatTamanho());
      if (!bruto) return null;
      const dados = JSON.parse(bruto);
      if (!dados || typeof dados !== "object") return null;
      const w = Number(dados.w) || 0;
      const h = Number(dados.h) || 0;
      if (w < 260 || h < 280) return null;
      return { w, h };
    } catch {
      return null;
    }
  }

  function gravarChatTamanho(w, h) {
    if (!meuUsuarioId) return;
    try {
      localStorage.setItem(chaveChatTamanho(), JSON.stringify({ w: Math.round(w), h: Math.round(h) }));
    } catch {
      /* storage bloqueado */
    }
  }

  function limitesChatTamanho() {
    const maxW = Math.max(280, window.innerWidth - 16);
    const maxH = Math.max(300, window.innerHeight - 80);
    return { minW: 280, minH: 300, maxW, maxH };
  }

  function aplicarChatTamanho(w, h) {
    const caixa = $("#chat-janela");
    if (!caixa) return;
    const lim = limitesChatTamanho();
    const largura = Math.min(lim.maxW, Math.max(lim.minW, Number(w) || lim.minW));
    const altura = Math.min(lim.maxH, Math.max(lim.minH, Number(h) || lim.minH));
    caixa.classList.add("chat-tamanho-manual");
    caixa.style.width = `${largura}px`;
    caixa.style.height = `${altura}px`;
    gravarChatTamanho(largura, altura);
  }

  function restaurarChatTamanho() {
    const salvo = lerChatTamanho();
    if (!salvo) return;
    aplicarChatTamanho(salvo.w, salvo.h);
  }

  async function abrirChat() {
    const caixa = $("#chat-janela");
    if (!caixa || chatEstaAberto()) return;
    chatUsuarioInteragiuScroll = false;
    caixa.classList.remove("hidden");
    restaurarChatTamanho();
    const aviso = $("#chat-aviso");
    if (aviso) {
      aviso.hidden = true;
      aviso.textContent = "";
    }
    if (chatPainel) {
      desenharChat(chatPainel, { aoAbrir: true, forcarFundo: true });
      consultarChat();
    } else {
      try {
        const data = await api("/api/chat");
        desenharChat(data, { aoAbrir: true, forcarFundo: true });
      } catch (err) {
        mostrarToast((err && err.message) || "Não consegui abrir o CHAT.", "erro");
      }
    }
    const campo = $("#chat-texto");
    if (campo) campo.focus();
  }

  const btnChat = $("#btn-chat");
  if (btnChat) {
    btnChat.addEventListener("click", () => {
      abrirChat();
    });
  }
  const btnChatFechar = $("#chat-fechar");
  if (btnChatFechar) btnChatFechar.addEventListener("click", () => fecharChat());
  const selChatPara = $("#chat-para");
  if (selChatPara) {
    selChatPara.addEventListener("change", () => {
      chatPara = selChatPara.value || "todos";
      chatUsuarioInteragiuScroll = false;
      if (chatPainel) {
        desenharChat(chatPainel, { forcarFundo: true });
        consultarChat();
      } else {
        consultarChat({ forcarFundo: true });
      }
    });
  }
  function limparPreviaChat() {
    chatImagemArquivo = null;
    if (chatImagemUrl) {
      try {
        URL.revokeObjectURL(chatImagemUrl);
      } catch {
        /* ignore */
      }
    }
    chatImagemUrl = "";
    const caixa = $("#chat-imagem-previa");
    const img = $("#chat-imagem-img");
    if (caixa) caixa.classList.add("hidden");
    if (img) {
      img.removeAttribute("src");
      img.alt = "Prévia da imagem";
    }
  }

  function mostrarPreviaChat(arquivo) {
    if (!arquivo) return;
    chatImagemArquivo = arquivo;
    if (chatImagemUrl) {
      try {
        URL.revokeObjectURL(chatImagemUrl);
      } catch {
        /* ignore */
      }
    }
    chatImagemUrl = URL.createObjectURL(arquivo);
    const caixa = $("#chat-imagem-previa");
    const img = $("#chat-imagem-img");
    if (img) {
      img.src = chatImagemUrl;
      img.alt = arquivo.name || "Prévia da imagem";
    }
    if (caixa) caixa.classList.remove("hidden");
    const aviso = $("#chat-aviso");
    if (aviso) {
      aviso.hidden = true;
      aviso.textContent = "";
    }
  }

  function pegarImagemDoClipboard(evento) {
    const dt = evento && evento.clipboardData;
    if (!dt) return null;
    if (dt.files && dt.files.length) {
      for (const f of dt.files) {
        if (f && String(f.type || "").startsWith("image/")) return f;
      }
    }
    const itens = dt.items;
    if (!itens) return null;
    for (const item of itens) {
      if (!item || item.kind !== "file") continue;
      if (!String(item.type || "").startsWith("image/")) continue;
      const arq = item.getAsFile();
      if (arq) return arq;
    }
    return null;
  }

  async function enviarTextoChat() {
    const campo = $("#chat-texto");
    const sel = $("#chat-para");
    const botao = $("#chat-enviar");
    const texto = campo ? String(campo.value || "").trim() : "";
    const para = sel ? sel.value || "todos" : chatPara || "todos";
    const aviso = $("#chat-aviso");
    if (!texto && !chatImagemArquivo) {
      if (aviso) {
        aviso.hidden = false;
        aviso.textContent = "Escreva a mensagem ou cole uma imagem.";
      }
      if (campo) campo.focus();
      return;
    }
    if (botao && botao.disabled) return;
    if (botao) botao.disabled = true;
    chatPara = para;
    try {
      if (chatImagemArquivo) {
        const corpo = new FormData();
        corpo.append("texto", texto);
        corpo.append("para", para);
        corpo.append("imagem", chatImagemArquivo, chatImagemArquivo.name || "chat.png");
        await api("/api/chat", { method: "POST", body: corpo });
      } else {
        await api("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ texto, para }),
        });
      }
      if (campo) campo.value = "";
      limparPreviaChat();
      if (aviso) {
        aviso.hidden = true;
        aviso.textContent = "";
      }
      chatUsuarioInteragiuScroll = false;
      await consultarChat({ forcarFundo: true });
    } catch (err) {
      if (aviso) {
        aviso.hidden = false;
        aviso.textContent = (err && err.message) || "Não consegui enviar.";
      }
    } finally {
      if (botao) botao.disabled = false;
    }
  }

  async function apagarChatAtual() {
    const sel = $("#chat-para");
    const botao = $("#chat-apagar");
    const para = sel ? sel.value || "todos" : chatPara || "todos";
    const aviso = $("#chat-aviso");
    const sim = await perguntarSimNao("Apagar as mensagens desta conversa?");
    if (!sim) return;
    if (botao && botao.disabled) return;
    if (botao) botao.disabled = true;
    chatPara = para;
    try {
      await api("/api/chat", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ para }),
      });
      if (aviso) {
        aviso.hidden = true;
        aviso.textContent = "";
      }
      await consultarChat();
    } catch (err) {
      if (aviso) {
        aviso.hidden = false;
        aviso.textContent = (err && err.message) || "Não consegui apagar.";
      }
    } finally {
      if (botao) botao.disabled = false;
    }
  }

  const btnChatEnviar = $("#chat-enviar");
  if (btnChatEnviar) btnChatEnviar.addEventListener("click", () => enviarTextoChat());
  const btnChatApagar = $("#chat-apagar");
  if (btnChatApagar) btnChatApagar.addEventListener("click", () => apagarChatAtual());
  let chatSelecao = null;

  function guardarCursorChat() {
    const campo = $("#chat-texto");
    if (!campo || !Number.isInteger(campo.selectionStart)) return;
    chatSelecao = { ini: campo.selectionStart, fim: campo.selectionEnd };
  }

  function inserirEmojiChat(emoji) {
    const campo = $("#chat-texto");
    if (!campo || !emoji) return;
    const texto = String(campo.value || "");
    const focado = document.activeElement === campo;
    let ini = texto.length;
    let fim = texto.length;
    if (focado && Number.isInteger(campo.selectionStart) && Number.isInteger(campo.selectionEnd)) {
      ini = campo.selectionStart;
      fim = campo.selectionEnd;
    } else if (chatSelecao) {
      ini = Math.min(chatSelecao.ini, texto.length);
      fim = Math.min(chatSelecao.fim, texto.length);
    }
    const proximo = texto.slice(0, ini) + emoji + texto.slice(fim);
    if (proximo.length > 500) {
      const aviso = $("#chat-aviso");
      if (aviso) {
        aviso.hidden = false;
        aviso.textContent = "O texto está longo demais. Encurte.";
      }
      campo.focus();
      return;
    }
    campo.value = proximo;
    const pos = ini + emoji.length;
    chatSelecao = { ini: pos, fim: pos };
    campo.focus();
    try {
      campo.setSelectionRange(pos, pos);
    } catch {
      /* o campo pode recusar a seleção */
    }
  }

  const campoChatTexto = $("#chat-texto");
  if (campoChatTexto) {
    campoChatTexto.addEventListener("keyup", guardarCursorChat);
    campoChatTexto.addEventListener("mouseup", guardarCursorChat);
    campoChatTexto.addEventListener("select", guardarCursorChat);
    campoChatTexto.addEventListener("blur", guardarCursorChat);
    campoChatTexto.addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" || ev.shiftKey) return;
      ev.preventDefault();
      enviarTextoChat();
    });
    campoChatTexto.addEventListener("paste", (ev) => {
      const arquivo = pegarImagemDoClipboard(ev);
      if (!arquivo) return;
      ev.preventDefault();
      const aviso = $("#chat-aviso");
      const tipo = String(arquivo.type || "").toLowerCase();
      if (!["image/png", "image/jpeg", "image/jpg", "image/webp"].includes(tipo)) {
        if (aviso) {
          aviso.hidden = false;
          aviso.textContent = "Use imagem PNG, JPEG ou WebP.";
        }
        return;
      }
      if (arquivo.size > 2 * 1024 * 1024) {
        if (aviso) {
          aviso.hidden = false;
          aviso.textContent = "A imagem passa de 2 MB. Use outra menor.";
        }
        return;
      }
      const nome = arquivo.name && arquivo.name.includes(".")
        ? arquivo.name
        : `chat.${tipo.includes("webp") ? "webp" : tipo.includes("jpeg") || tipo.includes("jpg") ? "jpg" : "png"}`;
      const pronto = arquivo.name ? arquivo : new File([arquivo], nome, { type: tipo === "image/jpg" ? "image/jpeg" : tipo });
      mostrarPreviaChat(pronto);
    });
  }
  const btnChatImagemTirar = $("#chat-imagem-tirar");
  if (btnChatImagemTirar) {
    btnChatImagemTirar.addEventListener("click", () => limparPreviaChat());
  }
  $$("#chat-janela .chat-emoji").forEach((botao) => {
    botao.addEventListener("mousedown", (ev) => {
      ev.preventDefault();
    });
    botao.addEventListener("click", () => {
      inserirEmojiChat(botao.getAttribute("data-emoji") || "");
    });
  });

  function encerrarResizeChat() {
    if (!chatResizeAtivo) return;
    chatResizeAtivo = null;
    document.body.classList.remove("chat-redimensionando");
  }

  const alcaChatResize = $("#chat-resize");
  if (alcaChatResize) {
    alcaChatResize.addEventListener("mousedown", (ev) => {
      if (ev.button !== 0) return;
      const caixa = $("#chat-janela");
      if (!caixa || !chatEstaAberto()) return;
      ev.preventDefault();
      const rect = caixa.getBoundingClientRect();
      const pertoCanto = (rect.bottom - ev.clientY) <= 22;
      chatResizeAtivo = {
        x: ev.clientX,
        y: ev.clientY,
        w: rect.width,
        h: rect.height,
        altura: pertoCanto,
      };
      document.body.classList.add("chat-redimensionando");
    });
  }
  document.addEventListener("mousemove", (ev) => {
    if (!chatResizeAtivo) return;
    const lim = limitesChatTamanho();
    const dx = chatResizeAtivo.x - ev.clientX;
    let w = chatResizeAtivo.w + dx;
    let h = chatResizeAtivo.h;
    if (chatResizeAtivo.altura) {
      h = chatResizeAtivo.h + (ev.clientY - chatResizeAtivo.y);
    }
    w = Math.min(lim.maxW, Math.max(lim.minW, w));
    h = Math.min(lim.maxH, Math.max(lim.minH, h));
    aplicarChatTamanho(w, h);
  });
  document.addEventListener("mouseup", () => encerrarResizeChat());
  window.addEventListener("blur", () => encerrarResizeChat());

  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape") return;
    if (chatEstaAberto()) {
      ev.preventDefault();
      fecharChat();
      return;
    }
    const nova = $("#nova-linha-projeto");
    if (nova && !nova.classList.contains("hidden")) {
      ev.preventDefault();
      fecharEscolhaProjeto();
    }
  });


  document.addEventListener("click", (ev) => {
    const wrap = $("#menu-wrap");
    const lista = $("#menu-lista");
    if (!wrap || !menuAberto()) return;
    const alvo = ev.target;
    if (wrap.contains(alvo) || (lista && lista.contains(alvo))) return;
    fecharMenu();
  });
  window.addEventListener("resize", () => {
    if (menuAberto()) posicionarMenuFlutuante();
  });
  window.addEventListener(
    "scroll",
    () => {
      if (menuAberto()) posicionarMenuFlutuante();
    },
    true
  );
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape" || !menuAberto()) return;
    ev.preventDefault();
    const subAberto = $(".menu-grupo.aberto");
    if (subAberto) {
      fecharSubmenus();
      const pai = subAberto.querySelector(".menu-pai");
      if (pai) pai.focus();
      return;
    }
    fecharMenu();
    if (menuBtn) menuBtn.focus();
  });

  const MSG_SEM_REDE =
    "Não foi possível carregar os dados. Clique em Atualizar.";

  function erroDeRede(err) {
    const bruto = String((err && err.message) || "");
    return (
      err instanceof TypeError ||
      /failed to fetch|networkerror|load failed|network request failed/i.test(bruto)
    );
  }

  async function api(url, opts) {
    const metodo = String((opts && opts.method) || "GET").toUpperCase();
    const tentativas = metodo === "GET" ? 2 : 1;
    let res;
    let ultimoErro = null;
    for (let tentativa = 0; tentativa < tentativas; tentativa += 1) {
      try {
        res = await fetch(url, opts);
        ultimoErro = null;
        break;
      } catch (err) {
        ultimoErro = err;
        if (!(erroDeRede(err) && tentativa + 1 < tentativas)) break;
        await new Promise((resolver) => window.setTimeout(resolver, 400));
      }
    }
    if (ultimoErro) {
      if (erroDeRede(ultimoErro)) throw new Error(MSG_SEM_REDE);
      throw ultimoErro;
    }
    if (res.status === 401) {
      window.location.href = "/login";
      throw new Error("Sessão expirada.");
    }
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      const data = await res.json();
      if (!res.ok || data.ok === false) {
        const msg = data.erro || `API indisponível (HTTP ${res.status} em ${url})`;
        if (data.deve_trocar_senha) {
          window.location.href = "/trocar-senha";
          throw new Error(msg);
        }
        if (res.status === 403) mostrarToast(msg, "erro");
        throw new Error(msg);
      }
      return data;
    }
    if (!res.ok) throw new Error(`API indisponível (HTTP ${res.status} em ${url})`);
    return res;
  }

  let toastTimer = null;
  function mostrarToast(mensagem, tipo = "ok", duracao) {
    let toast = $("#app-toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.id = "app-toast";
      toast.className = "app-toast";
      toast.setAttribute("role", "status");
      toast.setAttribute("aria-live", "polite");
      document.body.appendChild(toast);
    }
    clearTimeout(toastTimer);
    toast.textContent = mensagem;
    toast.className = `app-toast ${tipo} visivel`;
    if (tipo === "ok" && mensagem === "Salvo") toast.classList.add("discreto");
    const ms = duracao != null ? duracao : tipo === "erro" ? 6000 : 3500;
    toastTimer = setTimeout(() => {
      toast.classList.remove("visivel");
    }, ms);
  }

  function badge(status) {
    const s = String(status || "").toUpperCase();
    const cls = s === "OK" ? "ok" : "pendente";
    const label = s === "OK" ? "OK" : "PENDENTE";
    return `<span class="badge ${cls}">${label}</span>`;
  }

  function acceptTipo(tipo) {
    return tipo === "email_acionamento"
      ? ".msg,.eml,application/vnd.ms-outlook,message/rfc822"
      : ".pdf,.png,.jpg,.jpeg,.webp,.doc,.docx,.xls,.xlsx,.zip,.msg,.eml";
  }

  function badgeDocCell(it, siteId) {
    const s = String(it.status || "").toUpperCase() === "OK" ? "OK" : "PENDENTE";
    const qtd = Number(it.qtd) || 0;
    const extra = qtd ? ` · ${qtd} arq.` : "";
    const cls = s === "OK" ? "ok" : "pendente";
    const tip =
      s === "OK"
        ? `OK${extra}. Clique para baixar ou apagar o arquivo.`
        : `PENDENTE${extra}. Clique para anexar o arquivo (fica OK).`;
    return `<button type="button" class="badge ${cls} badge-doc-panel"
      data-id="${siteId}" data-tipo="${esc(it.codigo)}" data-status="${s}"
      data-nome="${esc(rotuloCabPlano(it.nome || it.codigo))}"
      title="${esc(tip)}">${s}</button>`;
  }

  async function enviarArquivos(siteId, tipo, fileList) {
    if (!exigirGravacao("docs")) return false;
    const files = [...(fileList || [])].filter((f) => f && f.name);
    if (!files.length) return false;
    if (tipo === "email_acionamento") {
      const ruim = files.find((f) => !/\.(msg|eml)$/i.test(f.name));
      if (ruim) {
        alert("Para Acionamento use arquivo .msg ou .eml.");
        return false;
      }
    }
    const fd = new FormData();
    fd.append("tipo", tipo);
    files.forEach((f) => fd.append("arquivo", f));
    const res = await fetch(`/api/sites/${siteId}/documentos`, { method: "POST", body: fd });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.ok === false) {
      alert(data.erro || "Falha no upload");
      return false;
    }
    return true;
  }

  async function refreshAposDoc(siteId) {
    if (!$("#view-docs").classList.contains("hidden")) await loadDocs();
    if (!$("#view-painel").classList.contains("hidden")) loadPainel();
    if (siteAberto && siteAberto.id === siteId) await openSite(siteId);
  }

  async function toggleOkManual(siteId, tipo, okAtual) {
    if (!exigirGravacao("docs")) return;
    const novo = !okAtual;
    try {
      await api(`/api/sites/${siteId}/documentos/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tipo, ok_manual: novo }),
      });
      await refreshAposDoc(siteId);
    } catch (err) {
      alert(err.message || "Não foi possível alterar o status.");
    }
  }

  function fecharCaixasUpload() {
    $$(".doc-upload-popover").forEach((el) => el.remove());
    document.removeEventListener("mousedown", onClickForaUpload, true);
    document.removeEventListener("keydown", onEscFechaUpload, true);
  }

  function onClickForaUpload(e) {
    const pop = document.querySelector(".doc-upload-popover");
    if (!pop) return;
    if (pop.contains(e.target)) return;
    if (e.target.closest && e.target.closest(".badge-doc-panel")) return;
    if (e.target.closest && e.target.closest(".pergunta-apagar")) return;
    fecharCaixasUpload();
  }

  function onEscFechaUpload(e) {
    if (e.key !== "Escape") return;
    if (document.querySelector(".pergunta-apagar")) return;
    if (document.querySelector(".doc-upload-item.menu-aberto")) {
      fecharMenusArquivo();
      e.preventDefault();
      return;
    }
    fecharCaixasUpload();
  }

  function perguntarSimNao(texto) {
    return new Promise((resolve) => {
      const fundo = document.createElement("div");
      fundo.className = "pergunta-apagar";
      fundo.innerHTML = `
        <div class="pergunta-apagar-caixa" role="dialog" aria-modal="true" aria-label="${esc(texto)}">
          <p>${esc(texto)}</p>
          <div class="pergunta-apagar-botoes">
            <button type="button" class="btn primary pergunta-sim">Sim</button>
            <button type="button" class="btn pergunta-nao">Não</button>
          </div>
        </div>`;
      const fechar = (sim) => {
        document.removeEventListener("keydown", onTecla, true);
        fundo.remove();
        resolve(sim);
      };
      const onTecla = (e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          fechar(false);
        }
      };
      document.body.appendChild(fundo);
      document.addEventListener("keydown", onTecla, true);
      fundo.querySelector(".pergunta-sim").addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        fechar(true);
      });
      fundo.querySelector(".pergunta-nao").addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        fechar(false);
      });
      fundo.addEventListener("mousedown", (e) => e.stopPropagation());
      fundo.querySelector(".pergunta-nao").focus();
    });
  }

  async function apagarAnexoDoPainel(siteId, tipo, docId) {
    if (!exigirGravacao("docs")) return;
    const sim = await perguntarSimNao("Apagar este arquivo?");
    if (!sim) return;
    try {
      const res = await fetch(`/api/documentos/${docId}`, { method: "DELETE" });
      if (res.status === 401) {
        window.location.href = "/login";
        return;
      }
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.ok === false) {
        alert(data.erro || "Não foi possível apagar o arquivo.");
        return;
      }
      await refreshAposDoc(siteId);
      const novoAnchor = document.querySelector(
        `#tabela-docs .badge-doc-panel[data-id="${siteId}"][data-tipo="${tipo}"]`
      );
      if (novoAnchor) abrirPainelDoc(novoAnchor, { force: true });
    } catch (err) {
      alert((err && err.message) || "Não foi possível apagar o arquivo.");
    }
  }

  function posicionarPopoverUpload(pop, anchor) {
    const rect = anchor.getBoundingClientRect();
    const pad = 8;
    const w = Math.min(460, window.innerWidth - pad * 2);
    pop.style.width = `${w}px`;
    let left = rect.left + rect.width / 2 - w / 2;
    left = Math.max(pad, Math.min(left, window.innerWidth - w - pad));
    pop.style.left = `${left}px`;
    pop.style.visibility = "hidden";
    pop.style.top = "0";
    const h = pop.offsetHeight || 120;
    let top = rect.bottom + 6;
    if (top + h > window.innerHeight - pad && rect.top - 6 - h > pad) {
      top = rect.top - 6 - h;
    }
    pop.style.top = `${Math.max(pad, top)}px`;
    pop.style.visibility = "";
  }

  async function listarAnexosTipo(siteId, tipo) {
    const data = await api(`/api/sites/${siteId}`);
    const check = (data.site && data.site.checklist) || [];
    const item = check.find((c) => c.codigo === tipo);
    return (item && item.anexos) || [];
  }

  function urlArquivoAnexo(caminho, baixar) {
    const rel = String(caminho || "")
      .replace(/\\/g, "/")
      .replace(/^\/+/, "");
    if (!rel) return "#";
    const encoded = rel
      .split("/")
      .filter(Boolean)
      .map((p) => encodeURIComponent(p))
      .join("/");
    const base = `/api/arquivos/${encoded}`;
    return baixar ? `${base}?download=1` : base;
  }

  function fecharMenusArquivo() {
    $$(".doc-upload-item.menu-aberto").forEach((li) => {
      li.classList.remove("menu-aberto");
      const btn = $(".doc-arquivo-nome", li);
      if (btn) btn.setAttribute("aria-expanded", "false");
    });
  }

  function renderListaAnexos(ul, anexos) {
    if (!ul) return;
    if (!anexos.length) {
      ul.innerHTML = `<li class="doc-upload-vazio">Nenhum arquivo ainda — anexe acima</li>`;
      return;
    }
    ul.innerHTML = anexos
      .map((a) => {
        const nome = a.nome_arquivo || "arquivo";
        const baixar = urlArquivoAnexo(a.caminho, true);
        const docId = Number(a.id) || 0;
        const apagar = docId
          ? `<button type="button" class="doc-link doc-link-apagar" data-doc-id="${docId}">Apagar</button>`
          : "";
        return `<li class="doc-upload-item">
          <button type="button" class="doc-arquivo-nome" title="${esc(nome)}" aria-expanded="false" aria-haspopup="true">
            <span class="doc-arquivo-nome-txt">${esc(nome)}</span>
          </button>
          <div class="doc-arquivo-menu" role="group" aria-label="O que fazer com o arquivo">
            <a class="doc-link doc-link-baixar" href="${baixar}">Baixar</a>
            ${apagar}
          </div>
        </li>`;
      })
      .join("");
  }

  async function atualizarListaArquivosPainel(pop, siteId, tipo) {
    const ul = pop.querySelector(".doc-upload-lista");
    if (!ul) return;
    ul.innerHTML = `<li class="doc-upload-vazio">Carregando…</li>`;
    try {
      const anexos = await listarAnexosTipo(siteId, tipo);
      if (!document.body.contains(pop)) return;
      renderListaAnexos(ul, anexos);
    } catch (_) {
      if (!document.body.contains(pop)) return;
      ul.innerHTML = `<li class="doc-upload-vazio">Não foi possível listar</li>`;
    }
  }

  async function processarArquivosUpload(siteId, tipo, fileList) {
    try {
      const ok = await enviarArquivos(siteId, tipo, fileList);
      if (!ok) return;
      // loadDocs fecha o painel; reabre no mesmo item com a lista atualizada
      await refreshAposDoc(siteId);
      const novoAnchor = document.querySelector(
        `#tabela-docs .badge-doc-panel[data-id="${siteId}"][data-tipo="${tipo}"]`
      );
      if (novoAnchor) abrirPainelDoc(novoAnchor, { force: true });
    } catch (err) {
      alert(err.message || "Falha no upload");
    }
  }

  function abrirPainelDoc(anchorBtn, opts = {}) {
    const siteId = +anchorBtn.dataset.id;
    const tipo = anchorBtn.dataset.tipo;
    const statusAtual =
      String(anchorBtn.dataset.status || "PENDENTE").toUpperCase() === "OK"
        ? "OK"
        : "PENDENTE";
    const tipoInfo = tiposDoc.find((t) => t.codigo === tipo);
    const nomeTipo = (tipoInfo && tipoInfo.nome) || anchorBtn.dataset.nome || tipo;
    const prev = document.querySelector(".doc-upload-popover");
    if (
      !opts.force &&
      prev &&
      prev.dataset.id === String(siteId) &&
      prev.dataset.tipo === tipo
    ) {
      fecharCaixasUpload();
      return;
    }
    fecharCaixasUpload();

    const dica =
      tipo === "email_acionamento"
        ? "Arquivo .msg ou .eml (e-mail)"
        : "PDF, imagem, Office, ZIP…";
    const pop = document.createElement("div");
    pop.className = "doc-upload-popover";
    pop.dataset.id = String(siteId);
    pop.dataset.tipo = tipo;
    pop.dataset.status = statusAtual;
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-label", "Documentação do item");
    const acaoStatus =
      statusAtual === "OK"
        ? `<button type="button" class="btn small ghost btn-voltar-pendente">Voltar a PENDENTE</button>`
        : `<button type="button" class="btn small primary btn-dar-ok">Conferir / Dar OK</button>`;
    pop.innerHTML = `
      <div class="doc-upload-popover-head">
        <strong>${htmlRotuloCab(nomeTipo)}</strong>
        <button type="button" class="btn-fechar-upload" title="Fechar" aria-label="Fechar">×</button>
      </div>
      <div class="doc-upload-status-linha">
        Status: <span class="badge ${statusAtual === "OK" ? "ok" : "pendente"}">${statusAtual}</span>
      </div>
      <div class="dropzone doc-cell-dropzone" tabindex="0">
        <input type="file" class="input-doc" multiple accept="${esc(acceptTipo(tipo))}" />
        <div class="dropzone-txt">
          <strong>Arraste os arquivos aqui</strong>
          <span>${esc(dica)} · vários de uma vez</span>
        </div>
        <button type="button" class="btn small primary btn-escolher">Escolher</button>
      </div>
      <div class="doc-upload-arquivos">
        <div class="doc-upload-arquivos-titulo">Arquivos anexados</div>
        <p class="doc-upload-arquivos-dica">Clique no nome do arquivo</p>
        <ul class="doc-upload-lista"><li class="doc-upload-vazio">Carregando…</li></ul>
      </div>
      <div class="doc-upload-acoes">${acaoStatus}</div>
      <p class="doc-upload-nota">Com arquivo, fica <strong>OK</strong>. Sem arquivo, volta a <strong>PENDENTE</strong>.</p>
    `;
    document.body.appendChild(pop);
    posicionarPopoverUpload(pop, anchorBtn);
    atualizarListaArquivosPainel(pop, siteId, tipo);
    pop.addEventListener("click", (e) => {
      const nomeBtn = e.target.closest && e.target.closest(".doc-arquivo-nome");
      if (nomeBtn && pop.contains(nomeBtn)) {
        e.preventDefault();
        const li = nomeBtn.closest(".doc-upload-item");
        const aberto = li && li.classList.contains("menu-aberto");
        fecharMenusArquivo();
        if (li && !aberto) {
          li.classList.add("menu-aberto");
          nomeBtn.setAttribute("aria-expanded", "true");
          const menu = $(".doc-arquivo-menu", li);
          if (menu) menu.scrollIntoView({ block: "nearest" });
        }
        return;
      }
      const apagar = e.target.closest && e.target.closest(".doc-link-apagar");
      if (apagar && pop.contains(apagar)) {
        e.preventDefault();
        e.stopPropagation();
        fecharMenusArquivo();
        const docId = Number(apagar.dataset.docId);
        if (docId) apagarAnexoDoPainel(siteId, tipo, docId);
        return;
      }
      const link = e.target.closest && e.target.closest(".doc-arquivo-menu a");
      if (link && pop.contains(link)) {
        setTimeout(fecharMenusArquivo, 0);
        return;
      }
      fecharMenusArquivo();
    });

    const zone = pop.querySelector(".doc-cell-dropzone");
    const input = pop.querySelector(".input-doc");
    const btnEscolher = pop.querySelector(".btn-escolher");
    const btnFechar = pop.querySelector(".btn-fechar-upload");
    const btnDarOk = pop.querySelector(".btn-dar-ok");
    const btnVoltar = pop.querySelector(".btn-voltar-pendente");

    btnFechar.addEventListener("click", (e) => {
      e.preventDefault();
      fecharCaixasUpload();
    });
    btnEscolher.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      input.click();
    });
    zone.addEventListener("click", (e) => {
      if (e.target === btnEscolher || btnEscolher.contains(e.target)) return;
      if (e.target === input) return;
      input.click();
    });
    input.addEventListener("change", async () => {
      if (!input.files || !input.files.length) return;
      await processarArquivosUpload(siteId, tipo, input.files);
      input.value = "";
    });
    zone.addEventListener("dragover", (e) => {
      e.preventDefault();
      zone.classList.add("dragover");
    });
    zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
    zone.addEventListener("drop", async (e) => {
      e.preventDefault();
      zone.classList.remove("dragover");
      const files = e.dataTransfer && e.dataTransfer.files;
      if (!files || !files.length) return;
      await processarArquivosUpload(siteId, tipo, files);
    });
    if (btnDarOk) {
      btnDarOk.addEventListener("click", async (e) => {
        e.preventDefault();
        e.stopPropagation();
        fecharCaixasUpload();
        await toggleOkManual(siteId, tipo, false);
      });
    }
    if (btnVoltar) {
      btnVoltar.addEventListener("click", async (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (!confirm("Voltar este item para PENDENTE?")) return;
        fecharCaixasUpload();
        await toggleOkManual(siteId, tipo, true);
      });
    }

    document.addEventListener("mousedown", onClickForaUpload, true);
    document.addEventListener("keydown", onEscFechaUpload, true);
    const wrap = document.querySelector("#view-docs .table-wrap");
    if (wrap) {
      wrap.addEventListener(
        "scroll",
        () => {
          fecharCaixasUpload();
        },
        { once: true, passive: true }
      );
    }
  }

  function ligarDropCelula(td, siteId, tipo) {
    td.addEventListener("dragover", (e) => {
      e.preventDefault();
      td.classList.add("drop-over");
    });
    td.addEventListener("dragleave", () => td.classList.remove("drop-over"));
    td.addEventListener("drop", async (e) => {
      e.preventDefault();
      td.classList.remove("drop-over");
      const files = e.dataTransfer && e.dataTransfer.files;
      if (!files || !files.length) return;
      try {
        const ok = await enviarArquivos(siteId, tipo, files);
        if (ok) await refreshAposDoc(siteId);
      } catch (err) {
        alert(err.message || "Falha no upload");
      }
    });
  }

  async function loadMeta() {
    const data = await api("/api/meta");
    tiposDoc = data.tipos_documento || [];
    etapasMeta = data.etapas || [];
    const u = data.usuario || {};
    meuUsuarioId = Number(u.id) || 0;
    acessosAtuais = u.acessos || null;
    podeGravar = !acessosAtuais || podeEscreverArea("sites");
    aplicarMarcasNaTela();
    consultarChat();
    if (!chatTimerId) {
      chatTimerId = window.setInterval(() => {
        consultarChat();
      }, 8000);
    }
  }

  function aplicarMarcasNaTela() {
    const menu = (acessosAtuais && acessosAtuais.menu) || {};
    document.body.classList.remove("modo-somente-leitura");
    Object.keys(menu).forEach((chave) => {
      const item = menu[chave] || {};
      document.body.classList.toggle(
        `sem-escrita-${chave}`,
        !(item.leitura && item.escrita)
      );
    });
    const clientes = (acessosAtuais && acessosAtuais.clientes) || ["TIM", "Claro"];
    const temTim = clientes.indexOf("TIM") >= 0;
    const temClaro = clientes.indexOf("Claro") >= 0;
    document.body.classList.toggle("sem-cliente-tim", !temTim);
    document.body.classList.toggle("sem-cliente-claro", !temClaro);
    const bloco = $("#painel-bloco-dados");
    const slot = $("#painel-claro-dados");
    const casa = document.querySelector(".painel-col-tim");
    const placeholder = document.querySelector(".painel-claro-vazio");
    if (!temTim && temClaro && bloco && slot && bloco.parentElement !== slot) {
      slot.hidden = false;
      slot.appendChild(bloco);
      if (placeholder) placeholder.hidden = true;
    }
    $$(".tab").forEach((btn) => {
      if (!btn.dataset.view) return;
      const visivel = podeLerArea(btn.dataset.view);
      btn.classList.toggle("hidden", !visivel);
    });
    const grupoTabelas = $("#menu-grupo-tabelas");
    if (grupoTabelas) {
      const filhosVisiveis = $$(".tab[data-view]", grupoTabelas).some(
        (btn) => !btn.classList.contains("hidden")
      );
      grupoTabelas.classList.toggle("hidden", !filhosVisiveis);
      if (!filhosVisiveis) {
        grupoTabelas.classList.remove("aberto", "fixado");
        const pai = grupoTabelas.querySelector(".menu-pai");
        const sub = grupoTabelas.querySelector(".menu-submenu");
        if (pai) pai.setAttribute("aria-expanded", "false");
        if (sub) sub.hidden = true;
      }
    }
  }

  function exigirGravacao(area) {
    const chave =
      area ||
      (viewAtiva === "docs"
        ? "docs"
        : viewAtiva === "financeiro"
          ? "financeiro"
          : viewAtiva === "importar"
            ? "importar"
            : viewAtiva === "relatorios"
              ? "relatorios"
              : viewAtiva === "usuarios"
                ? "usuarios"
                : "sites");
    if (podeEscreverArea(chave)) return true;
    mostrarToast("Você não pode alterar esta parte.", "erro");
    return false;
  }

  function ordemProjetoNome(nome) {
    const u = String(nome || "").toUpperCase();
    if (u === "ULTRA LOW COST") return 0;
    if (u.includes("B2C")) return 1;
    return 2;
  }

  function numeroIndexValor(valor) {
    const s = String(valor == null ? "" : valor).trim();
    if (!s || !/^-?\d+$/.test(s)) return null;
    return Number(s);
  }

  /** Default: INDEX 1,2,3… dentro do projeto (ULC, depois B2C). */
  function cmpIndexPadrao(a, b, getIndex, getProj, getEnd) {
    const pa = ordemProjetoNome(getProj(a));
    const pb = ordemProjetoNome(getProj(b));
    if (pa !== pb) return pa - pb;
    const na = numeroIndexValor(getIndex(a));
    const nb = numeroIndexValor(getIndex(b));
    if (na == null && nb == null) {
      return String(getEnd(a) || "").localeCompare(String(getEnd(b) || ""), "pt-BR", {
        sensitivity: "base",
      });
    }
    if (na == null) return 1;
    if (nb == null) return -1;
    if (na !== nb) return na - nb;
    return String(getEnd(a) || "").localeCompare(String(getEnd(b) || ""), "pt-BR", {
      sensitivity: "base",
    });
  }

  function cmpIndexSite(a, b) {
    return cmpIndexPadrao(
      a,
      b,
      (x) => x && x.index_site,
      (x) => x && x.projeto,
      (x) => x && x.end_id_vortech
    );
  }

  function numeroPctValido(valor) {
    if (valor === 0 || valor === "0") return 0;
    if (valor == null || valor === "") return null;
    const n = Number(valor);
    return Number.isFinite(n) ? n : null;
  }

  function formatarPctDocSitesRfi(d) {
    const docsRfi = (d && d.docs_rfi) || {};
    const direto = numeroPctValido(
      d && (d.pct_doc_sites_rfi != null ? d.pct_doc_sites_rfi : docsRfi.pct)
    );
    if (direto != null) return `${Math.round(direto)}%`;
    const projetos = Array.isArray(docsRfi.projetos) ? docsRfi.projetos : [];
    let ok = numeroPctValido(docsRfi.ok);
    let total = numeroPctValido(docsRfi.total);
    let nSites = numeroPctValido(d && d.n_sites_rfi);
    if (nSites == null) nSites = numeroPctValido(docsRfi.sites);
    if (ok == null || total == null) {
      ok = 0;
      total = 0;
      for (const bloco of projetos) {
        ok += Number(bloco.ok) || 0;
        total += Number(bloco.total) || 0;
      }
    }
    if (nSites == null) {
      nSites = 0;
      for (const bloco of projetos) {
        nSites +=
          Number(bloco.sites) ||
          (Array.isArray(bloco.itens) ? bloco.itens.length : 0);
      }
    }
    if (nSites > 0) {
      if (total > 0) return `${Math.round((100 * ok) / total)}%`;
      return "0%";
    }
    return "—";
  }

  function renderPainelCards(d) {
    const cards = $("#cards-resumo");
    if (!cards || !d) return;
    const pctDocRfi = formatarPctDocSitesRfi(d);
    cards.innerHTML = `
      <div class="card"><div class="label">Sites Acionados</div><div class="valor">${d.total}</div></div>
      <div class="card ok"><div class="label">Docs completos</div><div class="valor">${d.docs_completos}</div></div>
      <div class="card warn"><div class="label">Docs incompletos</div><div class="valor">${d.docs_incompletos}</div></div>
      <div class="card" title="Documentos OK nos sites em RFI / (sites RFI × 16 tipos obrigatórios)"><div class="label">% Doc Sites RFI</div><div class="valor">${pctDocRfi}</div></div>
    `;
  }

  function blocosStatusPainel(d) {
    // Aceita por_status_projeto (API atual) ou monta a partir de faltando/por_status
    let blocos = Array.isArray(d.por_status_projeto) ? d.por_status_projeto : [];
    if (!blocos.length && Array.isArray(d.faltando) && d.faltando.length) {
      const mapa = {};
      for (const s of d.faltando) {
        const proj = (s.projeto || "").trim() || "(sem projeto)";
        const st = (s.status_geral || "").trim() || "(sem status)";
        if (!mapa[proj]) mapa[proj] = {};
        mapa[proj][st] = (mapa[proj][st] || 0) + 1;
      }
      const ordem = (nome) => {
        const u = String(nome).toUpperCase();
        if (u === "ULTRA LOW COST") return "0" + u;
        if (u === "B2C REMANEJAMENTO") return "1" + u;
        return "2" + u;
      };
      blocos = Object.keys(mapa)
        .sort((a, b) => (ordem(a) < ordem(b) ? -1 : 1))
        .map((projeto) => {
          const itens = Object.entries(mapa[projeto])
            .map(([status, n]) => ({ status, n }))
            .sort((a, b) => b.n - a.n);
          return {
            projeto,
            total: itens.reduce((s, x) => s + (Number(x.n) || 0), 0),
            itens,
          };
        });
    }
    if (!blocos.length && Array.isArray(d.por_status) && d.por_status.length) {
      const itens = d.por_status;
      blocos = [
        {
          projeto: "Todos os projetos",
          total: itens.reduce((s, x) => s + (Number(x.n) || 0), 0),
          itens,
        },
      ];
    }
    return blocos;
  }

  const btnPainelExpandirTim = $("#btn-painel-expandir-tim");
  const painelMetade = $("#painel-metade");
  if (btnPainelExpandirTim && painelMetade) {
    btnPainelExpandirTim.addEventListener("click", () => {
      const expandido = painelMetade.classList.toggle("tim-expandido");
      const rotulo = expandido ? "Exibir painel TIM / Claro" : "Expandir painel TIM";
      btnPainelExpandirTim.setAttribute("aria-expanded", expandido ? "true" : "false");
      btnPainelExpandirTim.setAttribute("aria-label", rotulo);
      btnPainelExpandirTim.title = rotulo;
      window.requestAnimationFrame(() => {
        window.dispatchEvent(new Event("resize"));
      });
    });
  }

  function renderPainelRfiEvolucao(d) {
    const el = $("#rfi-evolucao-chart");
    if (!el) return;
    const serie = Array.isArray(d && d.rfi_evolucao) ? d.rfi_evolucao : [];
    if (!serie.length) {
      el.innerHTML = `<p class="rfi-evolucao-vazio hint">Sem datas em RFI Real na Base de Dados.</p>`;
      return;
    }
    const maxVal = Math.max(
      1,
      ...serie.map((x) =>
        Math.max(Number(x.no_mes) || 0, Number(x.ytd) || 0)
      )
    );
    const alturaMax = 108;
    el.innerHTML = serie
      .map((item) => {
        const noMes = Number(item.no_mes) || 0;
        const ytd = Number(item.ytd) || 0;
        const hMes = noMes > 0 ? Math.max(4, Math.round((alturaMax * noMes) / maxVal)) : 2;
        const hYtd = ytd > 0 ? Math.max(4, Math.round((alturaMax * ytd) / maxVal)) : 2;
        return `<div class="rfi-evolucao-grupo" title="${esc(
          item.rotulo || ""
        )}: ${noMes} no mês · ${ytd} YTD">
          <div class="rfi-evolucao-barras">
            <div class="rfi-evolucao-barra-wrap">
              <span class="rfi-evolucao-valor">${noMes}</span>
              <div class="rfi-evolucao-barra mes" style="height:${hMes}px"></div>
            </div>
            <div class="rfi-evolucao-barra-wrap">
              <span class="rfi-evolucao-valor">${ytd}</span>
              <div class="rfi-evolucao-barra ytd" style="height:${hYtd}px"></div>
            </div>
          </div>
          <span class="rfi-evolucao-rotulo">${esc(item.rotulo || "")}</span>
        </div>`;
      })
      .join("");
  }

  function renderPainelListas() {
    const d = painelDados;
    const statusEl = $("#bars-status-projetos");
    const rfiEl = $("#docs-rfi-projetos");
    if (!d || !statusEl || !rfiEl) return;
    const blocos = blocosStatusPainel(d);
    statusEl.innerHTML =
      blocos
        .map((bloco) => {
          const itens = Array.isArray(bloco.itens) ? bloco.itens : [];
          const total =
            bloco.total != null
              ? Number(bloco.total) || 0
              : itens.reduce((s, x) => s + (Number(x.n) || 0), 0);
          const max = Math.max(1, ...itens.map((x) => Number(x.n) || 0));
          const bars = itens
            .map(
              (x) => `<li>
            <span>${esc(x.status)}</span>
            <div class="bar"><span style="width:${Math.round((100 * (Number(x.n) || 0)) / max)}%"></span></div>
            <strong>${Number(x.n) || 0}</strong>
          </li>`
            )
            .join("");
          return `<div class="status-bloco">
            <h3>${esc(bloco.projeto)} (${total})</h3>
            <ul class="bars">${bars || `<li class="hint">Sem sites.</li>`}</ul>
          </div>`;
        })
        .join("") || `<p class="hint">${d.total ? "Sem dados de status." : "Nenhum site acionado."}</p>`;

    const docsRfi = d.docs_rfi || {};
    const projetosRfi = Array.isArray(docsRfi.projetos) ? docsRfi.projetos : [];
    rfiEl.innerHTML =
      projetosRfi
        .map((bloco) => {
          const itens = Array.isArray(bloco.itens) ? bloco.itens : [];
          const linhas = itens
            .map((site) => {
              const pct = Math.max(0, Math.min(100, Number(site.pct) || 0));
              return `<li title="${Number(site.ok) || 0} de ${Number(site.total) || 0} documentos obrigatórios OK">
                <span>${esc(site.end_id_vortech || "Sem END_ID")}</span>
                <div class="bar"><span style="width:${pct}%"></span></div>
                <strong>${pct}%</strong>
              </li>`;
            })
            .join("");
          const pctProjeto = Math.max(0, Math.min(100, Number(bloco.pct) || 0));
          return `<div class="docs-rfi-bloco">
            <div class="docs-rfi-resumo">
              <h3>${esc(bloco.projeto)} (${Number(bloco.sites) || 0} sites)</h3>
              <strong>${pctProjeto}% OK</strong>
            </div>
            <div class="docs-rfi-lista">
              <ul class="bars">${linhas}</ul>
            </div>
          </div>`;
        })
        .join("") ||
      `<p class="hint">Nenhum site acionado com status RFI.</p>`;
  }

  async function loadPainel() {
    if (acessosAtuais && !podeLerArea("painel")) return;
    const d = await api("/api/dashboard");
    painelDados = d;
    renderPainelCards(d);
    renderPainelListas();
    renderPainelRfiEvolucao(d);
    const resumo = $("#painel-claro-resumo");
    const vazio = document.querySelector(".painel-claro-vazio");
    const claroTotal = d.claro && Number(d.claro.total);
    if (resumo && claroTotal > 0) {
      resumo.hidden = false;
      resumo.textContent = `Sites acionados: ${claroTotal}`;
      if (vazio) vazio.hidden = true;
    } else if (resumo) {
      resumo.hidden = true;
      if (vazio && !document.body.classList.contains("sem-cliente-tim")) vazio.hidden = false;
    }
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const STATUS_CAB = /^(previsto|real|enviada|assinada|assinado|previs[aã]o)$/i;
  const RE_HIFEN_STATUS =
    /^(.*?)\s*[-–—]\s*(Previsto|Real|enviada|assinada|assinado|Enviada|Assinada|Assinado|Previs[aã]o)\s*$/i;
  const RE_SUFIXO_STATUS =
    /^(.*?)\s+(Previsto|Real|enviada|assinada|assinado|Enviada|Assinada|Assinado|Previs[aã]o)\s*$/i;
  const LINHAS_CONTRATO_LOCADOR = ["Contrato", "Locador", "Assinado"];
  const RE_CONTRATO_LOCADOR =
    /^contrato(?:(?:\s+locador)?\s+assinado|\s+locador)$/i;

  function canonStatusCab(texto) {
    const t = String(texto || "").trim();
    const chave = t
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLocaleLowerCase("pt-BR");
    if (chave === "previsto") return "Previsto";
    if (chave === "real") return "Real";
    if (chave === "enviada") return "Enviada";
    if (chave === "assinada") return "Assinada";
    if (chave === "assinado") return "Assinado";
    if (chave === "previsao") return "Previsão";
    return t;
  }

  function splitHifenStatus(texto) {
    const t = String(texto || "").trim();
    const m = RE_HIFEN_STATUS.exec(t) || RE_SUFIXO_STATUS.exec(t);
    if (m && m[1].trim()) return [m[1].trim(), canonStatusCab(m[2])];
    return t ? [t] : [];
  }

  function garantirStatusUltima(partes) {
    const limpas = (Array.isArray(partes) ? partes : [])
      .map((s) => String(s || "").trim())
      .filter(Boolean);
    if (!limpas.length) return [];
    const ultimo = limpas[limpas.length - 1];
    if (STATUS_CAB.test(ultimo) && limpas.length >= 2) {
      const resto = limpas.slice(0, -1);
      const status = canonStatusCab(ultimo);
      return [...resto, status];
    }
    const splitUltimo = splitHifenStatus(ultimo);
    if (splitUltimo.length === 2) {
      const resto = limpas.slice(0, -1);
      if (splitUltimo[0]) resto.push(splitUltimo[0]);
      return resto.length ? [...resto, splitUltimo[1]] : [splitUltimo[1]];
    }
    if (limpas.length === 1) return splitHifenStatus(limpas[0]);
    return limpas;
  }

  function expandirContratoLocador(partes) {
    const limpas = (Array.isArray(partes) ? partes : [])
      .map((s) => String(s || "").trim())
      .filter(Boolean);
    if (!limpas.length) return [];
    let status = null;
    let nome = limpas;
    const ultimo = limpas[limpas.length - 1];
    if (STATUS_CAB.test(ultimo) && limpas.length >= 2) {
      status = canonStatusCab(ultimo);
      nome = limpas.slice(0, -1);
    }
    const plano = nome
      .join(" ")
      .replace(/[-–—]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    const nomeContratoAssinado =
      /^contrato$/i.test(plano) && /^assinado$/i.test(String(status || ""));
    if (RE_CONTRATO_LOCADOR.test(plano) || nomeContratoAssinado) {
      const base = LINHAS_CONTRATO_LOCADOR.slice();
      if (status && !/^assinado$/i.test(status)) base.push(status);
      return base;
    }
    return limpas;
  }

  function linhasRotuloCab(texto) {
    if (Array.isArray(texto)) {
      return garantirStatusUltima(expandirContratoLocador(texto));
    }
    const t = String(texto || "").trim();
    if (!t) return [];
    const partes = t
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
    let exp = expandirContratoLocador(partes.length ? partes : [t]);
    if (exp.length === 1) {
      exp = expandirContratoLocador(splitHifenStatus(exp[0]));
    }
    return garantirStatusUltima(exp);
  }

  function linhasEnergiaForcadas(partes) {
    const limpas = (Array.isArray(partes) ? partes : [])
      .map((s) => String(s || "").trim())
      .filter(Boolean);
    if (
      limpas.length === 3 &&
      /^energia$/i.test(limpas[0]) &&
      /^(provis[oó]ria|definitiva)$/i.test(limpas[1]) &&
      /^(previsto|real)$/i.test(limpas[2])
    ) {
      const meio = /^d/i.test(limpas[1]) ? "Definitiva" : "Provisória";
      return ["Energia", meio, canonStatusCab(limpas[2])];
    }
    if (limpas.length < 2) return null;
    const ultimo = limpas[limpas.length - 1];
    if (!/^(previsto|real)$/i.test(ultimo)) return null;
    const nome = limpas
      .slice(0, -1)
      .join(" ")
      .replace(/\s+/g, " ")
      .trim();
    let meio = "";
    if (/^energia\s+provis[oó]ria$/i.test(nome)) meio = "Provisória";
    else if (/^energia\s+definitiva$/i.test(nome)) meio = "Definitiva";
    else return null;
    return ["Energia", meio, canonStatusCab(ultimo)];
  }

  function htmlLinhasEnergia(linhas) {
    const meio = esc(linhas[1] || "");
    const status = esc(linhas[2] || "");
    return "Energia<br>" + meio + "<br>" + status;
  }

  function htmlRotuloCab(linhasOuTexto) {
    const partes = linhasRotuloCab(linhasOuTexto);
    const energia = linhasEnergiaForcadas(partes);
    if (energia) return htmlLinhasEnergia(energia);
    if (!partes.length) return "";
    const ultimo = partes[partes.length - 1];
    if (partes.length >= 2 && STATUS_CAB.test(ultimo)) {
      const nome = partes.slice(0, -1);
      return `${nome.map(esc).join("<br>")}<br>${esc(canonStatusCab(ultimo))}`;
    }
    return partes.map(esc).join("<br>");
  }

  function rotuloCabPlano(texto) {
    return linhasRotuloCab(texto).join(" ");
  }

  function extrairCodigoMedidor(valor) {
    const t = String(valor == null ? "" : valor).trim();
    const m = /^medidor\s*[-–—:]\s*(.+)$/i.exec(t);
    return m ? m[1].trim() : "";
  }

  function codigoMedidor(valor) {
    const t = String(valor == null ? "" : valor).trim();
    if (!t) return "";
    if (/^energia\s+provis[oó]ria$/i.test(t)) return "";
    const extraido = extrairCodigoMedidor(t);
    if (extraido) return extraido;
    if (/^(CEMIG|LIGHT|ENEL(?:\s+(RJ|SP|CE))?|ELFSM|CPFL|ENERGISA|EQUATORIAL|EDP|COPEL)\s*$/i.test(t)) {
      return "";
    }
    return t;
  }

  function soFornecedorEnergia(valor) {
    const t = String(valor == null ? "" : valor).trim();
    if (/^medidor\s*[-–—:]/i.test(t)) return "";
    if (/^energia\s+provis[oó]ria$/i.test(t)) return "";
    return t;
  }

  function valorColunaSite(site, key) {
    const bruto = site && site[key] != null ? String(site[key]) : "";
    const t = bruto.trim();
    if (key === "index_site") {
      const n = site && site.index_site;
      if (n == null || n === "") return "";
      return String(n);
    }
    if (key === "numero_medidor") {
      return codigoMedidor(t) || extrairCodigoMedidor(site && site.concessionaria_energia);
    }
    if (key === "concessionaria_energia") return soFornecedorEnergia(t);
    return t;
  }

  function rotuloValorFiltro(valor) {
    return valor === "" ? "(vazio)" : valor;
  }

  function normalizarBuscaFiltro(valor) {
    return String(valor == null ? "" : valor)
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLocaleLowerCase("pt-BR")
      .trim();
  }

  function termoPalavraChave(sel) {
    const el = $(sel);
    return normalizarBuscaFiltro(el && el.value);
  }

  function celulasContemPalavra(termo, valores) {
    if (!termo) return true;
    return (Array.isArray(valores) ? valores : []).some((valor) =>
      normalizarBuscaFiltro(valor).includes(termo)
    );
  }

  function limparCampoBusca(sel) {
    const el = $(sel);
    if (el) el.value = "";
  }

  function ligarPalavraChave(sel, aplicar) {
    const el = $(sel);
    if (!el || el.dataset.pkLigada === "1") return;
    el.dataset.pkLigada = "1";
    let timer = 0;
    el.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        aplicar();
        salvarEstadoUi();
      }, 200);
    });
  }

  function htmlFiltroColuna({
    chave,
    rotulo,
    linhasRotulo = null,
    valores,
    selecionados,
    classeBotao = "",
    ordemDir = null,
  }) {
    const ativo = selecionados instanceof Set;
    const marcados = ativo ? selecionados : new Set(valores);
    const textoBotao = htmlRotuloCab(
      Array.isArray(linhasRotulo) && linhasRotulo.length ? linhasRotulo : rotulo
    );
    const seta = ordemDir === "az" ? "▲" : "▼";
    const azAtivo = ordemDir === "az" ? " ativo" : "";
    const zaAtivo = ordemDir === "za" ? " ativo" : "";
    const opcoes = valores
      .map((valor) => {
        const checked = marcados.has(valor) ? " checked" : "";
        return `<label class="visao-filtro-opcao">
          <input type="checkbox" value="${esc(valor)}"${checked} />
          <span>${esc(rotuloValorFiltro(valor))}</span>
        </label>`;
      })
      .join("");
    return `<button type="button" class="${classeBotao} filtro-coluna-btn" data-filtro-chave="${esc(chave)}"
        aria-haspopup="dialog" aria-expanded="false" title="Filtrar ${esc(rotulo)}">
        <span>${textoBotao}</span>
        <span class="visao-th-seta" aria-hidden="true">${seta}</span>
      </button>
      <div class="visao-filtro-painel filtro-coluna-painel" data-filtro-chave="${esc(chave)}"
        role="dialog" aria-label="Filtro da coluna ${esc(rotulo)}">
        <div class="visao-filtro-ordem">
          <button type="button" class="visao-filtro-atalho filtro-coluna-az${azAtivo}">A → Z</button>
          <button type="button" class="visao-filtro-atalho filtro-coluna-za${zaAtivo}">Z → A</button>
        </div>
        <input type="search" class="visao-filtro-busca" placeholder="Buscar valor…"
          aria-label="Buscar valor em ${esc(rotulo)}" autocomplete="off" />
        <div class="visao-filtro-selecao">
          <button type="button" class="visao-filtro-atalho filtro-coluna-todos">Selecionar todos</button>
          <button type="button" class="visao-filtro-atalho filtro-coluna-limpar">Limpar todos</button>
        </div>
        <div class="visao-filtro-lista">
          ${opcoes || `<p class="hint">Sem valores.</p>`}
        </div>
        <div class="visao-filtro-acoes">
          <button type="button" class="btn primary filtro-coluna-aplicar">Aplicar</button>
        </div>
      </div>`;
  }

  function celulaGradePreenchida(valor, ignorarNa) {
    const s = String(valor == null ? "" : valor).trim();
    if (!s) return false;
    if (ignorarNa && valorEhNaData(s)) return false;
    return true;
  }

  function htmlLinhaContagem(itens, extraCells = "") {
    const cols = Array.isArray(itens) ? itens : [];
    const cells = cols
      .map((item) => {
        const n = item && item.n != null ? item.n : 0;
      const extra = item && item.classe ? ` ${item.classe}` : "";
      const attr = item && item.attr ? ` ${item.attr}` : "";
      return `<th class="th-contagem${extra}"${attr}>${n}</th>`;
      })
      .join("");
    return `<tr class="visao-tr-contagem" title="Células preenchidas nas linhas visíveis">${cells}${extraCells}</tr>`;
  }

  function numeroParaOrdenacao(valor) {
    const s = String(valor == null ? "" : valor).trim();
    if (!s) return null;
    const pct = /^(-?\d+)\s*%$/.exec(s);
    if (pct) return Number(pct[1]);
    if (/^-?\d+$/.test(s)) return Number(s);
    const moeda = s.replace(/^\s*R\$\s*/i, "").trim();
    if (/^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(moeda) || /^-?\d+,\d+$/.test(moeda)) {
      return Number(moeda.replace(/\./g, "").replace(",", "."));
    }
    return null;
  }

  function compararValoresColuna(a, b) {
    const va = String(a == null ? "" : a).trim();
    const vb = String(b == null ? "" : b).trim();
    if (!va && !vb) return 0;
    if (!va) return 1;
    if (!vb) return -1;
    const isoA = dataParaIso(va);
    const isoB = dataParaIso(vb);
    if (isoA && isoB && isoA !== isoB) return isoA < isoB ? -1 : 1;
    if (isoA && isoB) return 0;
    if (isoA && valorEhNaData(vb)) return -1;
    if (isoB && valorEhNaData(va)) return 1;
    const numA = numeroParaOrdenacao(va);
    const numB = numeroParaOrdenacao(vb);
    if (numA != null && numB != null && numA !== numB) return numA < numB ? -1 : 1;
    if (numA != null && numB != null) return 0;
    return va.localeCompare(vb, "pt-BR", { sensitivity: "base", numeric: true });
  }

  function aplicarOrdemColuna(lista, ordem, getter) {
    if (!ordem || !ordem.dir || !Array.isArray(lista)) return lista;
    const sinal = ordem.dir === "za" ? -1 : 1;
    return [...lista].sort(
      (a, b) =>
        sinal * compararValoresColuna(getter(a, ordem.chave), getter(b, ordem.chave))
    );
  }

  function textoOrdemColuna(ordem) {
    if (!ordem || !ordem.dir) return "";
    return ordem.dir === "za" ? " · Z → A" : " · A → Z";
  }

  function termoBuscaPainelFiltro(painel) {
    const busca = painel && $(".visao-filtro-busca", painel);
    return busca ? normalizarBuscaFiltro(busca.value) : "";
  }

  function checkboxFiltroVisivel(ck) {
    const opcao = ck.closest(".visao-filtro-opcao");
    return !!(opcao && !opcao.classList.contains("oculta"));
  }

  function ligarFiltrosColunas({ raiz, fechar, aplicar, aoAbrir, ordenar }) {
    $$(".filtro-coluna-btn", raiz).forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const painel = btn.parentElement.querySelector(".filtro-coluna-painel");
        if (!painel) return;
        const jaAberto = painel.classList.contains("aberto");
        fechar();
        if (!jaAberto) {
          painel.classList.add("aberto");
          btn.parentElement.classList.add("painel-aberto");
          btn.setAttribute("aria-expanded", "true");
          if (aoAbrir) aoAbrir(btn.dataset.filtroChave);
          const busca = $(".visao-filtro-busca", painel);
          if (busca) busca.focus();
        }
      });
    });
    $$(".visao-filtro-busca", raiz).forEach((busca) => {
      busca.addEventListener("input", () => {
        const termo = normalizarBuscaFiltro(busca.value);
        $$(".visao-filtro-opcao", busca.closest(".filtro-coluna-painel")).forEach((opcao) => {
          opcao.classList.toggle(
            "oculta",
            !!termo && !normalizarBuscaFiltro(opcao.textContent).includes(termo)
          );
        });
      });
    });
    $$(".filtro-coluna-todos", raiz).forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const painel = btn.closest(".filtro-coluna-painel");
        const soVisiveis = !!termoBuscaPainelFiltro(painel);
        $$('input[type="checkbox"]', painel).forEach((ck) => {
          if (!soVisiveis || checkboxFiltroVisivel(ck)) ck.checked = true;
        });
      });
    });
    $$(".filtro-coluna-limpar", raiz).forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const painel = btn.closest(".filtro-coluna-painel");
        const soVisiveis = !!termoBuscaPainelFiltro(painel);
        $$('input[type="checkbox"]', painel).forEach((ck) => {
          if (!soVisiveis || checkboxFiltroVisivel(ck)) ck.checked = false;
        });
      });
    });
    $$(".filtro-coluna-aplicar", raiz).forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const painel = btn.closest(".filtro-coluna-painel");
        const chave = painel.dataset.filtroChave;
        const checks = $$('input[type="checkbox"]', painel);
        const termo = termoBuscaPainelFiltro(painel);
        if (termo) {
          checks.forEach((ck) => {
            if (!checkboxFiltroVisivel(ck)) ck.checked = false;
          });
        }
        const escolhidos = checks.filter((ck) => ck.checked).map((ck) => ck.value);
        aplicar(chave, escolhidos.length === checks.length ? null : new Set(escolhidos));
      });
    });
    $$(".filtro-coluna-az", raiz).forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const painel = btn.closest(".filtro-coluna-painel");
        if (!painel || !ordenar) return;
        ordenar(painel.dataset.filtroChave, "az");
      });
    });
    $$(".filtro-coluna-za", raiz).forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const painel = btn.closest(".filtro-coluna-painel");
        if (!painel || !ordenar) return;
        ordenar(painel.dataset.filtroChave, "za");
      });
    });
    $$(".filtro-coluna-painel", raiz).forEach((painel) => {
      painel.addEventListener("click", (ev) => ev.stopPropagation());
    });
  }

  function valorCelulaBase(linha, idx) {
    const celulas = Array.isArray(linha && linha.celulas) ? linha.celulas : [];
    return String(celulas[idx] == null ? "" : celulas[idx]).trim();
  }

  function sitesProjetoAtual() {
    const sel = $("#sites-projeto");
    return sel ? String(sel.value || "") : "";
  }

  function sitesLinhasDoProjeto() {
    const proj = sitesProjetoAtual();
    if (!proj) return baseLinhas;
    return baseLinhas.filter((linha) => String(linha.projeto || "") === proj);
  }

  function sitesStatusAtual() {
    const sel = $("#sites-status-filtro");
    return sel ? String(sel.value || "").trim() : "";
  }

  function classificarStatusLinhaBase(linha) {
    const idxSt = baseColunas.findIndex((c) => c && c.chave === "status_geral");
    const st = idxSt >= 0 ? String(valorCelulaBase(linha, idxSt) || "").trim().toUpperCase() : "";
    if (st === "CANCELADO") return "cancelado";
    if (linhaBaseTemHabiteSe(linha)) return "concluido";
    return "em_andamento";
  }

  function sitesComFiltrosAtivos() {
    if (termoPalavraChave("#sites-busca")) return true;
    if (sitesProjetoAtual()) return true;
    if (sitesStatusAtual()) return true;
    return baseColunas.some((col) => col && sitesFiltros[col.id] instanceof Set);
  }

  function linhaBaseTemAtraso(linha, hoje) {
    if (!linha) return false;
    const ref = hoje || hojeIsoLocal();
    return baseColunas.some((col, idx) => !!infoAtrasoCelulaBase(linha, col, idx, ref));
  }

  function linhasBaseFiltradas() {
    const termo = termoPalavraChave("#sites-busca");
    const statusSel = sitesStatusAtual();
    const hoje = statusSel === "atrasados" ? hojeIsoLocal() : "";
    return sitesLinhasDoProjeto().filter((linha) => {
      if (statusSel === "atrasados") {
        if (!linhaBaseTemAtraso(linha, hoje)) return false;
      } else if (statusSel && classificarStatusLinhaBase(linha) !== statusSel) {
        return false;
      }
      const okCols = baseColunas.every((col, idx) => {
        const sel = col && sitesFiltros[col.id];
        if (!(sel instanceof Set)) return true;
        return sel.has(valorCelulaBase(linha, idx));
      });
      if (!okCols) return false;
      return celulasContemPalavra(
        termo,
        baseColunas.map((_, idx) => valorCelulaBase(linha, idx))
      );
    });
  }

  function valorOrdemBase(linha, chave) {
    const idx = baseColunas.findIndex((col) => col && col.id === chave);
    return idx >= 0 ? valorCelulaBase(linha, idx) : "";
  }

  function fecharPaineisFiltroSites() {
    sitesPainelAberto = null;
    $$("#tabela-sites .filtro-coluna-painel").forEach((el) =>
      el.classList.remove("aberto")
    );
    $$("#tabela-sites th.painel-aberto").forEach((th) => th.classList.remove("painel-aberto"));
    $$("#tabela-sites .filtro-coluna-btn").forEach((btn) =>
      btn.setAttribute("aria-expanded", "false")
    );
  }

  const CHAVES_FIXAS_BASE = ["index_site", "end_id_vortech", "id_tim", "end_id_tim"];

  function indiceUltimaColunaFixa() {
    let fim = -1;
    for (let i = 0; i < baseColunas.length; i++) {
      const chave = baseColunas[i] && baseColunas[i].chave;
      if (!CHAVES_FIXAS_BASE.includes(chave)) break;
      fim = i;
      if (chave === "end_id_tim") break;
    }
    return fim;
  }

  function attrsColunaFixa(idx) {
    const fim = indiceUltimaColunaFixa();
    if (fim < 0 || idx > fim) return { classe: "", attr: "" };
    const ultima = idx === fim ? " base-fixa-ultima" : "";
    return { classe: `base-fixa${ultima}`, attr: `data-fixa="${idx}"` };
  }

  function posicionarColunasFixas() {
    const tabela = $("#tabela-sites");
    if (!tabela) return;
    const fim = indiceUltimaColunaFixa();
    const amostra = tabela.querySelectorAll("thead tr.visao-tr-contagem th");
    if (fim < 0 || !amostra.length) return;
    let left = 0;
    for (let i = 0; i <= fim && i < amostra.length; i++) {
      const px = left;
      tabela.querySelectorAll(`.base-fixa[data-fixa="${i}"]`).forEach((el) => {
        el.style.left = `${px}px`;
      });
      left += amostra[i].getBoundingClientRect().width;
    }
  }

  const CHAVES_ID_ESQUERDA = ["index_site", "end_id_vortech", "id_tim", "end_id_tim"];

  function fimColunasIdentificacao(chaves) {
    let fim = -1;
    const lista = Array.isArray(chaves) ? chaves : [];
    for (let i = 0; i < lista.length; i++) {
      if (!CHAVES_ID_ESQUERDA.includes(lista[i])) break;
      fim = i;
    }
    return fim;
  }

  function attrsGradeFixa(idx, fim) {
    if (fim < 0 || idx > fim) return { classe: "", attr: "" };
    const ultima = idx === fim ? " grade-fixa-ultima" : "";
    return { classe: `grade-fixa${ultima}`, attr: `data-fixa="${idx}"` };
  }

  function posicionarColunasFixasEm(tabela) {
    if (!tabela || !tabela.querySelector("[data-fixa]")) return;
    const amostra = tabela.querySelectorAll("thead tr:first-child th");
    if (!amostra.length) return;
    if (amostra[0].getBoundingClientRect().width <= 0) return;
    let fim = -1;
    amostra.forEach((th, i) => {
      if (th.hasAttribute("data-fixa")) fim = i;
    });
    if (fim < 0) return;
    let left = 0;
    for (let i = 0; i <= fim && i < amostra.length; i++) {
      const px = left;
      tabela.querySelectorAll(`[data-fixa="${i}"]`).forEach((el) => {
        el.style.left = `${px}px`;
      });
      left += amostra[i].getBoundingClientRect().width;
    }
  }

  function posicionarDemaisGradesFixas() {
    posicionarColunasFixasEm($("#tabela-resumo"));
    posicionarColunasFixasEm($("#tabela-visao-geral"));
    posicionarColunasFixasEm($("#tabela-docs"));
    posicionarColunasFixasEm($("#tabela-financeiro"));
    posicionarColunasFixasEm($("#tabela-usuarios"));
  }

  function agendarPosicaoColunasFixas() {
    posicionarColunasFixas();
    posicionarDemaisGradesFixas();
    requestAnimationFrame(() => {
      posicionarColunasFixas();
      posicionarDemaisGradesFixas();
    });
  }

  const PX_OBS = 180;
  const FONTE_CAB_GRADE = '700 11px "Segoe UI", Calibri, Arial, sans-serif';
  const FONTE_CELULA_BASE = '13px "Segoe UI", Calibri, Arial, sans-serif';
  const FONTE_CELULA_VISAO = '12px "Segoe UI", Calibri, Arial, sans-serif';
  const FOLGA_CAB = 16;
  const FOLGA_CELULA = 22;

  function ehDataSolta(chave) {
    return (
      chave === "mobilizacao_previsto" ||
      chave === "mobilizacao_real" ||
      chave === "estrutura_vertical_previsto" ||
      chave === "estrutura_vertical_real"
    );
  }

  function chavePrevistoSolta(chaveReal) {
    if (chaveReal === "mobilizacao_real") return "mobilizacao_previsto";
    if (chaveReal === "estrutura_vertical_real") return "estrutura_vertical_previsto";
    return "";
  }
  let medidaCtx = null;

  function pxTexto(texto, fonte) {
    const s = String(texto == null ? "" : texto);
    if (!s) return 0;
    if (!medidaCtx) {
      const canvas = document.createElement("canvas");
      medidaCtx = canvas.getContext("2d");
    }
    if (!medidaCtx) return Math.ceil(s.length * 7.4);
    medidaCtx.font = fonte;
    return medidaCtx.measureText(s).width;
  }

  function pxCabecalhoColuna(col) {
    const linhas = linhasCabColuna(col);
    let maior = 0;
    linhas.forEach((linha) => {
      const w = pxTexto(String(linha || "").trim(), FONTE_CAB_GRADE);
      if (w > maior) maior = w;
    });
    return maior > 0 ? Math.ceil(maior + FOLGA_CAB) : 0;
  }

  function pxConteudoColuna(valores, fonte) {
    let maior = 0;
    (valores || []).forEach((valor) => {
      const w = pxTexto(valor, fonte);
      if (w > maior) maior = w;
    });
    return maior > 0 ? Math.ceil(maior + FOLGA_CELULA) : 0;
  }

  function pxPisoColuna(col, fonteCelula) {
    if (!col) return 0;
    const k = col.chave || "";
    if (col.tipo === "etapa" || ehDataSolta(k)) {
      return pxConteudoColuna(["00/00/0000"], fonteCelula);
    }
    return 0;
  }

  function ehColunaEnergia3(col) {
    return !!(
      col &&
      (col.chave === "energia_provisoria" || col.chave === "energia_definitiva")
    );
  }

  function pxColunaEnergia3(col, fonteCelula) {
    const meio = col.chave === "energia_definitiva" ? "Definitiva" : "Provisória";
    let maior = 0;
    ["Energia", meio, "Previsto"].forEach((linha) => {
      const w = pxTexto(linha, FONTE_CAB_GRADE);
      if (w > maior) maior = w;
    });
    const cab = Math.ceil(maior + FOLGA_CAB);
    const data = Math.ceil(pxTexto("00/00/0000", fonteCelula) + FOLGA_CAB);
    return Math.max(cab, data) + 8;
  }

  function pxColunaAutofit(col, valores, fonteCelula) {
    if (!col) return 72;
    if (col.chave === "observacao") return PX_OBS;
    if (ehColunaEnergia3(col)) return pxColunaEnergia3(col, fonteCelula);
    return Math.max(
      pxCabecalhoColuna(col),
      pxConteudoColuna(valores, fonteCelula),
      pxPisoColuna(col, fonteCelula),
      36
    );
  }

  function aplicarLargurasGrade(tabela, colunas, valorFn, fonteCelula) {
    if (!tabela || !colunas || !colunas.length) return;
    let grupo = tabela.querySelector("colgroup");
    if (!grupo) {
      grupo = document.createElement("colgroup");
      tabela.insertBefore(grupo, tabela.firstChild);
    }
    const larguras = colunas.map((col, idx) => pxColunaAutofit(col, valorFn(idx), fonteCelula));
    grupo.innerHTML = larguras
      .map((px, idx) => {
        const trava = ehColunaEnergia3(colunas[idx])
          ? `;min-width:${px}px;max-width:${px}px`
          : "";
        return `<col style="width:${px}px${trava}">`;
      })
      .join("");
    tabela.querySelectorAll("thead tr").forEach((tr) => {
      let idx = 0;
      Array.from(tr.children).forEach((cel) => {
        const span = Number(cel.colSpan) || 1;
        if (span === 1 && ehColunaEnergia3(colunas[idx])) {
          const px = larguras[idx];
          cel.style.width = `${px}px`;
          cel.style.minWidth = `${px}px`;
          cel.style.maxWidth = `${px}px`;
        }
        idx += span;
      });
    });
    const total = larguras.reduce((soma, px) => soma + px, 0);
    tabela.style.tableLayout = "fixed";
    tabela.style.width = `${total}px`;
    tabela.style.minWidth = `${total}px`;
    tabela.style.maxWidth = `${total}px`;
  }

  function aplicarLargurasBase() {
    aplicarLargurasGrade(
      $("#tabela-sites"),
      baseColunas,
      (idx) => linhasBaseFiltradas().map((linha) => valorCelulaBase(linha, idx)),
      FONTE_CELULA_BASE
    );
    agendarPosicaoColunasFixas();
  }

  function valoresUnicosBase(idx) {
    const set = new Set(sitesLinhasDoProjeto().map((linha) => valorCelulaBase(linha, idx)));
    return [...set].sort((a, b) =>
      a.localeCompare(b, "pt-BR", { sensitivity: "base", numeric: true })
    );
  }

  function montarCabecalhoSites() {
    const thead = $("#tabela-sites thead");
    if (!thead) return;
    const colunas = baseColunas;
    const filtrados = linhasBaseFiltradas();
    const itensContagem = colunas.map((col, idx) => {
      const fixa = attrsColunaFixa(idx);
      const ehDataCol = !!(col && (col.tipo === "etapa" || ehDataSolta(col.chave)));
      return {
        n: filtrados.reduce(
          (acc, linha) => acc + (celulaGradePreenchida(valorCelulaBase(linha, idx), ehDataCol) ? 1 : 0),
          0
        ),
        classe: fixa.classe,
        attr: fixa.attr,
      };
    });
    if (!colunas.length) {
      thead.innerHTML = "";
      return;
    }
    const temCampo = colunas.some((col) => col && !col.so_real && !col.cabecalho_simples);
    const rowspanSimples = temCampo ? 2 : 1;
    const grupos = [];
    colunas.forEach((col, idx) => {
      if (col && (col.so_real || col.cabecalho_simples)) {
        grupos.push({ tipo: "simples", col, idx });
        return;
      }
      const ultimo = grupos[grupos.length - 1];
      if (ultimo && ultimo.tipo === "grupo" && ultimo.grupo === col.grupo) {
        ultimo.span += 1;
      } else {
        grupos.push({ tipo: "grupo", grupo: col && col.grupo, span: 1 });
      }
    });
    const trGrupo = grupos
      .map((g) => {
        if (g.tipo !== "simples") {
          return `<th class="th-grupo" colspan="${g.span}">${escaparHtml(rotuloCabPlano(g.grupo))}</th>`;
        }
        const col = g.col;
        const idx = g.idx;
        const ativo = sitesFiltros[col.id] instanceof Set;
        const linhas = linhasCabColuna(col);
        const plano = rotuloCabPlano(linhas);
        const extra =
          (col.chave === "index_site" ? " th-index" : "") +
          (col.chave === "energia_provisoria" || col.chave === "energia_definitiva"
            ? " th-energia-3"
            : "");
        const fixa = attrsColunaFixa(idx);
        const ordemDir = sitesOrdem && sitesOrdem.chave === col.id ? sitesOrdem.dir : null;
        return `<th class="sites-th th-grupo th-campo th-simples${extra}${fixa.classe ? " " + fixa.classe : ""}${ativo ? " filtro-ativo" : ""}${ordemDir ? " ordem-ativa" : ""}"
          rowspan="${rowspanSimples}" data-col="${esc(col.id)}"${fixa.attr ? " " + fixa.attr : ""} title="${escaparHtml(plano)}">
          ${htmlFiltroColuna({
            chave: col.id,
            rotulo: plano,
            linhasRotulo: linhas,
            valores: valoresUnicosBase(idx),
            selecionados: sitesFiltros[col.id],
            classeBotao: "sites-th-btn",
            ordemDir,
          })}
        </th>`;
      })
      .join("");
    const trCampo = colunas
      .map((col, idx) => {
        if (!col || col.so_real || col.cabecalho_simples) return "";
        const ativo = sitesFiltros[col.id] instanceof Set;
        const linhas = linhasCabColuna(col);
        const plano = rotuloCabPlano(linhas);
        const fixa = attrsColunaFixa(idx);
        const ordemDir = sitesOrdem && sitesOrdem.chave === col.id ? sitesOrdem.dir : null;
        return `<th class="sites-th th-campo${fixa.classe ? " " + fixa.classe : ""}${ativo ? " filtro-ativo" : ""}${ordemDir ? " ordem-ativa" : ""}"
          data-col="${esc(col.id)}"${fixa.attr ? " " + fixa.attr : ""} title="${escaparHtml(rotuloCabPlano(col.grupo))} ${escaparHtml(plano)}">
          ${htmlFiltroColuna({
            chave: col.id,
            rotulo: plano,
            linhasRotulo: linhas,
            valores: valoresUnicosBase(idx),
            selecionados: sitesFiltros[col.id],
            classeBotao: "sites-th-btn",
            ordemDir,
          })}
        </th>`;
      })
      .join("");
    const trContagem = htmlLinhaContagem(itensContagem);
    thead.innerHTML = temCampo
      ? `${trContagem}<tr class="visao-tr-grupo">${trGrupo}</tr><tr class="visao-tr-campo">${trCampo}</tr>`
      : `${trContagem}<tr class="visao-tr-grupo">${trGrupo}</tr>`;
    aplicarLargurasBase();
    ligarCabecalhoSites();
  }

  function ligarCabecalhoSites() {
    const raiz = $("#tabela-sites");
    ligarFiltrosColunas({
      raiz,
      fechar: fecharPaineisFiltroSites,
      aoAbrir: (chave) => {
        sitesPainelAberto = chave;
      },
      aplicar: (chave, selecao) => {
        sitesFiltros[chave] = selecao;
        fecharPaineisFiltroSites();
        renderSites();
        salvarEstadoUi();
      },
      ordenar: (chave, dir) => {
        sitesOrdem = { chave, dir };
        fecharPaineisFiltroSites();
        renderSites();
      },
    });
  }

  const FICHA_INPUT = {
    index_site: "cad-index",
    end_id_vortech: "cad-end-vortech",
    id_tim: "cad-id-tim",
    end_id_tim: "cad-end-tim",
    projeto: "cad-projeto",
    uf: "cad-uf",
    municipio: "cad-municipio",
    lat: "cad-lat",
    long: "cad-long",
    oc: "cad-oc",
    altura_ev: "cad-altura",
    rf_azimute: "cad-rf-azimute",
    tx: "cad-tx",
    status_geral: "cad-status-geral",
    status_detalhado: "cad-status-detalhado",
    atendimento: "cad-atendimento",
    focal: "cad-focal",
    regional: "cad-regional",
    lote: "cad-lote",
    prioridade: "cad-prioridade",
    candidato_aprovado: "cad-candidato",
    valor_aluguel: "cad-aluguel",
    status_licenciamento: "cad-status-lic",
    concessionaria_energia: "cad-concessionaria",
    numero_medidor: "cad-numero-medidor",
    fornecedor_aquisicao: "cad-forn-aquisicao",
    fornecedor_licenciamento: "cad-forn-licenciamento",
    fornecedor_construcao: "cad-forn-construcao",
    observacao: "obs-site",
  };

  function normalizarRetangulo(sel) {
    if (!sel) return null;
    return {
      r1: Math.min(sel.r1, sel.r2),
      r2: Math.max(sel.r1, sel.r2),
      c1: Math.min(sel.c1, sel.c2),
      c2: Math.max(sel.c1, sel.c2),
    };
  }

  function retanguloBase() {
    return normalizarRetangulo(baseSel);
  }

  function pintarSelecaoBase() {
    $$("#tabela-sites td.base-sel, #tabela-sites td.base-foco").forEach((td) => {
      td.classList.remove("base-sel", "base-foco");
    });
    const rect = retanguloBase();
    if (!rect) return;
    for (let r = rect.r1; r <= rect.r2; r += 1) {
      for (let c = rect.c1; c <= rect.c2; c += 1) {
        const td = $(`#tabela-sites td[data-row="${r}"][data-col="${c}"]`);
        if (td) td.classList.add("base-sel");
      }
    }
    if (baseFoco) {
      const foco = $(`#tabela-sites td[data-row="${baseFoco.r}"][data-col="${baseFoco.c}"]`);
      if (foco) foco.classList.add("base-foco");
    }
  }

  function dataCelulaVencida(valor, hoje) {
    if (!valor || /^(n\s*\/\s*a|n\.?\s*a\.?)$/i.test(String(valor).trim())) return false;
    const iso = dataParaIso(valor);
    return !!iso && iso < hoje;
  }

  function linhaBaseCancelada(linha) {
    if (!linha) return false;
    if (Number(linha.cancelado || 0) === 1) return true;
    const idxSt = baseColunas.findIndex((c) => c && c.chave === "status_geral");
    const st = idxSt >= 0 ? String(valorCelulaBase(linha, idxSt) || "").trim().toUpperCase() : "";
    return st === "CANCELADO" || st.startsWith("CANCELAD");
  }

  function infoAtrasoCelulaBase(linha, col, idx, hoje) {
    if (!linha || !col) return null;
    if (linhaBaseCancelada(linha) || linhaBaseTemHabiteSe(linha)) return null;
    const realVal = String(valorCelulaBase(linha, idx) || "").trim();
    if (realVal) return null;
    const prevSolta = chavePrevistoSolta(col.chave);
    let prevIdx = -1;
    if (prevSolta) {
      prevIdx = baseColunas.findIndex((c) => c && c.chave === prevSolta);
    } else if (col.tipo === "etapa" && col.campo === "real" && !col.so_real && !col.envio_assinatura) {
      prevIdx = baseColunas.findIndex(
        (c) => c && c.tipo === "etapa" && c.chave === col.chave && c.campo === "planejado"
      );
    }
    if (prevIdx < 0) return null;
    const prev = String(valorCelulaBase(linha, prevIdx) || "").trim();
    if (!prev || valorEhNaData(prev)) return null;
    const iso = dataParaIso(prev);
    if (!iso || !(iso < hoje)) return null;
    return { previsto: isoParaBr(prev) };
  }

  function celulaBaseAtrasada(linha, col, idx, hoje) {
    return !!infoAtrasoCelulaBase(linha, col, idx, hoje);
  }

  function atualizarAtrasosLinhaBase(siteId) {
    const linha = baseLinhas.find((item) => Number(item.id) === Number(siteId));
    if (!linha) return;
    const hoje = hojeIsoLocal();
    $$(`#tabela-sites tbody tr[data-id="${siteId}"], #tabela-resumo tbody tr[data-id="${siteId}"]`).forEach((tr) => {
      $$("td[data-col]", tr).forEach((td) => {
        const colIdx = Number(td.dataset.col);
        const col = baseColunas[colIdx];
        const info = infoAtrasoCelulaBase(linha, col, colIdx, hoje);
        td.classList.toggle("atrasado", !!info);
        const inp = $("input.base-celula", td);
        if (info) {
          const tip = `Etapa atrasada — Previsto: ${info.previsto}`;
          td.title = tip;
          if (inp) inp.title = tip;
        } else {
          td.removeAttribute("title");
          if (inp && inp.dataset.obs !== "1") {
            const val = String(inp.value || "").trim();
            if (val) inp.title = val;
            else inp.removeAttribute("title");
          }
        }
      });
    });
  }

  function sincronizarFichaCelula(siteId, col, exibir, gravado) {
    if (!siteAberto || Number(siteAberto.id) !== Number(siteId) || !col) return;
    if (col.tipo === "etapa") {
      const lista = Array.isArray(siteAberto.etapas) ? siteAberto.etapas : [];
      let et = lista.find((e) => e && e.chave === col.chave);
      if (!et) {
        et = { chave: col.chave, planejado: "", real: "" };
        lista.push(et);
        siteAberto.etapas = lista;
      }
      et[col.campo] = gravado == null ? "" : gravado;
      const inp = $(
        `#drawer-body .etapa-input[data-chave="${col.chave}"][data-campo="${col.campo}"]`
      );
      if (inp && document.activeElement !== inp) {
        inp.value = exibir;
        inp.dataset.original = exibir;
        inp.classList.remove("alterado", "invalido");
      }
      return;
    }
    const vazio = gravado == null || gravado === "";
    if (col.chave === "projeto" || col.chave === "observacao" || col.chave === "end_id_vortech") {
      siteAberto[col.chave] = vazio ? "" : gravado;
    } else {
      siteAberto[col.chave] = vazio ? null : gravado;
    }
    const linha = baseLinhas.find((item) => Number(item.id) === Number(siteId));
    if (linha && col.chave === "end_id_vortech") linha.end_id_vortech = exibir;
    if (linha && col.chave === "projeto") linha.projeto = exibir;
    if (col.chave === "end_id_vortech") {
      const tit = $("#drawer-titulo");
      if (tit) tit.textContent = exibir;
    }
    if (["projeto", "uf", "municipio", "end_id_vortech"].includes(col.chave)) {
      const sub = $("#drawer-sub");
      if (sub) {
        sub.textContent = `${siteAberto.projeto || ""} · ${siteAberto.uf || ""} · ${siteAberto.municipio || ""}`;
      }
    }
    if (col.chave === "status_geral") {
      const badge = $("#drawer-body .ficha-status .badge");
      if (badge) {
        const statusG = String(exibir || "").trim();
        badge.className = `badge ${statusG === "RFI" ? "ok" : "pendente"}`;
        badge.textContent = `Status Geral: ${statusG || "—"}`;
      }
    }
    if (col.chave === "numero_medidor" || col.chave === "concessionaria_energia") {
      $$("#drawer-body .ficha-dado").forEach((el) => {
        const t = el.textContent || "";
        if (col.chave === "numero_medidor" && t.startsWith("Número Medidor:")) {
          el.textContent = `Número Medidor: ${exibir || "—"}`;
        }
        if (col.chave === "concessionaria_energia" && t.startsWith("Fornecedor de Energia:")) {
          el.textContent = `Fornecedor de Energia: ${exibir || "—"}`;
        }
      });
    }
    const id = FICHA_INPUT[col.chave];
    const el = id ? $("#" + id) : null;
    if (el && document.activeElement !== el) el.value = exibir;
  }

  function atualizarContagemBase() {
    const linhas = linhasBaseFiltradas();
    $$("#tabela-sites thead tr.visao-tr-contagem th").forEach((th, idx) => {
      const col = baseColunas[idx];
      const ehDataCol = !!(col && (col.tipo === "etapa" || ehDataSolta(col.chave)));
      const n = linhas.reduce(
        (acc, linha) => acc + (celulaGradePreenchida(valorCelulaBase(linha, idx), ehDataCol) ? 1 : 0),
        0
      );
      th.textContent = String(n);
    });
  }

  async function gravarCelulaBase(input, valorNovo, opcoes) {
    const opts = opcoes || {};
    if (!input) return { ok: false, mudou: false };
    const siteId = Number(input.dataset.site);
    const colIdx = Number(input.dataset.col);
    const col = baseColunas[colIdx];
    const anterior = input.dataset.salvo || "";
    let proximo = String(valorNovo == null ? "" : valorNovo).trim();
    if (!col || !siteId) return { ok: false, mudou: false };
    if (input.readOnly) {
      input.value = anterior;
      return { ok: false, mudou: false };
    }
    if (proximo === anterior) {
      input.value = anterior;
      input.classList.remove("base-erro", "base-salvando");
      return { ok: true, mudou: false };
    }
    if (celulaBaseEhData(input)) {
      const chk = validarDataDigitada(proximo, { aceitarNa: true });
      if (!chk.ok) {
        input.value = anterior;
        input.classList.remove("base-erro", "base-salvando");
        if (!opts.silencioso) mostrarToast(MSG_DATA_OU_NA, "erro");
        return { ok: false, mudou: false, erro: MSG_DATA_OU_NA };
      }
      proximo = chk.exibir;
      if (proximo === anterior) {
        input.value = anterior;
        input.classList.remove("base-erro", "base-salvando");
        return { ok: true, mudou: false };
      }
    }
    if (!podeEscreverArea("sites")) {
      input.value = anterior;
      if (!opts.silencioso) exigirGravacao();
      return { ok: false, mudou: false };
    }
    const ticket = (Number(input.dataset.ticket) || 0) + 1;
    input.dataset.ticket = String(ticket);
    input.value = proximo;
    input.classList.add("base-salvando");
    input.classList.remove("base-erro");
    try {
      const data = await api(`/api/sites/${siteId}/celula`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tipo: col.tipo,
          chave: col.chave,
          campo: col.campo || "",
          valor: proximo,
        }),
      });
      if (Number(input.dataset.ticket) !== ticket) return { ok: true, mudou: true };
      const exibir = data && data.valor != null ? String(data.valor) : proximo;
      const novo = input.isConnected
        ? input
        : $(`#tabela-sites input.base-celula[data-site="${siteId}"][data-col="${colIdx}"]`);
      const ocupado = !!(novo && novo !== input && Number(novo.dataset.ticket) > 0);
      if (!ocupado) {
        baseUndo.set(`${siteId}|${col.id}`, anterior);
        if (novo) {
          novo.dataset.salvo = exibir;
          novo.value = exibir;
          novo.classList.remove("base-erro");
          if (exibir) novo.title = exibir;
          else novo.removeAttribute("title");
        }
        const linha = baseLinhas.find((item) => Number(item.id) === siteId);
        if (linha) {
          if (!Array.isArray(linha.celulas)) linha.celulas = [];
          linha.celulas[colIdx] = exibir;
          if (col.chave === "habite_se" || col.chave === "status_geral") {
            const idxSt = baseColunas.findIndex((c) => c && c.chave === "status_geral");
            const stAtual = idxSt >= 0 ? String(valorCelulaBase(linha, idxSt) || "").trim().toUpperCase() : "";
            const canceladoAgora = Number(linha.cancelado || 0) === 1 || stAtual.startsWith("CANCELAD");
            const temHabiteSeAgora = linhaBaseTemHabiteSe(linha);
            $$(`#tabela-sites tbody tr[data-id="${siteId}"], #tabela-resumo tbody tr[data-id="${siteId}"]`).forEach((tr) => {
              tr.classList.toggle("linha-cancelado", canceladoAgora);
              tr.classList.toggle("linha-habite-se", !canceladoAgora && temHabiteSeAgora);
            });
          }
        }
        sincronizarFichaCelula(siteId, col, exibir, data ? data.valor_gravado : exibir);
        $$(`input.base-celula[data-site="${siteId}"][data-col="${colIdx}"]`).forEach((el) => {
          if (el === novo || el === document.activeElement) return;
          el.dataset.salvo = exibir;
          el.value = exibir;
          el.classList.remove("base-erro");
          if (exibir) el.title = exibir;
          else el.removeAttribute("title");
        });
        const slaAplicados = Array.isArray(data && data.sla_aplicados) ? data.sla_aplicados : [];
        if (slaAplicados.length) {
          slaAplicados.forEach((itemSla) => {
            const idxSla = baseColunas.findIndex(
              (c) =>
                c &&
                c.tipo === itemSla.tipo &&
                c.chave === itemSla.chave &&
                String(c.campo || "") === String(itemSla.campo || "")
            );
            if (idxSla < 0) return;
            const valSla = itemSla.valor != null ? String(itemSla.valor) : "";
            if (linha) {
              if (!Array.isArray(linha.celulas)) linha.celulas = [];
              linha.celulas[idxSla] = valSla;
            }
            sincronizarFichaCelula(siteId, baseColunas[idxSla], valSla, itemSla.valor_gravado);
            $$(`input.base-celula[data-site="${siteId}"][data-col="${idxSla}"]`).forEach((el) => {
              el.dataset.salvo = valSla;
              el.value = valSla;
              el.classList.remove("base-erro");
              if (valSla) el.title = valSla;
              else el.removeAttribute("title");
            });
          });
        }
        atualizarAtrasosLinhaBase(siteId);
        if (sitesStatusAtual()) {
          renderSites();
        } else {
          atualizarContagemBase();
        }
        atualizarContagemResumo();
        if (!opts.silencioso) {
          aplicarLargurasBase();
          aplicarLargurasResumo();
          if (slaAplicados.length) {
            mostrarToast(
              `Salvo · SLA aplicado em ${slaAplicados.length} data(s) prevista(s).`,
              "ok",
              2600
            );
          } else {
            mostrarToast("Salvo", "ok", 1400);
          }
        }
      }
      return { ok: true, mudou: true };
    } catch (err) {
      if (Number(input.dataset.ticket) === ticket) {
        input.value = anterior;
        input.classList.add("base-erro");
      }
      const erro = (err && err.message) || "Não gravou.";
      if (!opts.silencioso) mostrarToast(erro, "erro");
      return { ok: false, mudou: false, erro };
    } finally {
      if (Number(input.dataset.ticket) === ticket) input.classList.remove("base-salvando");
    }
  }

  async function gravarVariasBase(itens) {
    const fila = itens.slice();
    let ok = 0;
    let falha = 0;
    let primeiroErro = "";
    async function worker() {
      while (fila.length) {
        const item = fila.shift();
        if (!item || !item.input) continue;
        const res = await gravarCelulaBase(item.input, item.valor, { silencioso: true });
        if (res && res.ok && res.mudou) ok += 1;
        else if (!res || !res.ok) {
          falha += 1;
          if (!primeiroErro && res && res.erro) primeiroErro = res.erro;
        }
      }
    }
    const n = Math.min(4, Math.max(fila.length, 1));
    await Promise.all(Array.from({ length: n }, () => worker()));
    if (ok) aplicarLargurasBase();
    if (ok && !falha) mostrarToast("Salvo", "ok", 1400);
    else if (falha) {
      mostrarToast(
        primeiroErro || (ok ? "Parte da colagem não gravou." : "Não gravou a colagem."),
        "erro"
      );
    }
  }

  function parseTsv(texto) {
    const t = String(texto || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    const rows = [];
    let row = [];
    let cell = "";
    let i = 0;
    let quoted = false;
    while (i < t.length) {
      const ch = t[i];
      if (quoted) {
        if (ch === '"') {
          if (t[i + 1] === '"') {
            cell += '"';
            i += 2;
            continue;
          }
          quoted = false;
          i += 1;
          continue;
        }
        cell += ch;
        i += 1;
        continue;
      }
      if (ch === '"' && cell === "") {
        quoted = true;
        i += 1;
        continue;
      }
      if (ch === "\t") {
        row.push(cell);
        cell = "";
        i += 1;
        continue;
      }
      if (ch === "\n") {
        row.push(cell);
        rows.push(row);
        row = [];
        cell = "";
        i += 1;
        continue;
      }
      cell += ch;
      i += 1;
    }
    if (cell.length || row.length) {
      row.push(cell);
      rows.push(row);
    }
    while (rows.length && rows[rows.length - 1].length === 1 && rows[rows.length - 1][0] === "") {
      rows.pop();
    }
    return rows.length ? rows : [[""]];
  }

  function tsvCelula(valor) {
    const s = String(valor == null ? "" : valor);
    if (/[\t\n\r"]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
    return s;
  }

  function colarNaBase(ev) {
    let input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
    if (!input && baseFoco) {
      input = $(
        `#tabela-sites input.base-celula[data-row="${baseFoco.r}"][data-col="${baseFoco.c}"]`
      );
    }
    if (!input) return;
    const bruto = ev.clipboardData ? ev.clipboardData.getData("text/plain") : "";
    if (bruto == null || bruto === "") return;
    if (!podeEscreverArea("sites")) {
      ev.preventDefault();
      exigirGravacao();
      return;
    }
    const matriz = parseTsv(bruto);
    const multi = matriz.length > 1 || (matriz[0] && matriz[0].length > 1);
    if (!multi) {
      ev.preventDefault();
      if (input.readOnly) return;
      input.value = (matriz[0] && matriz[0][0]) || "";
      input.classList.remove("base-erro");
      return;
    }
    ev.preventDefault();
    const r0 = Number(input.dataset.row);
    const c0 = Number(input.dataset.col);
    const jobs = [];
    for (let i = 0; i < matriz.length; i += 1) {
      const r = r0 + i;
      if (r >= baseVisiveis.length) break;
      const cols = matriz[i];
      for (let j = 0; j < cols.length; j += 1) {
        const c = c0 + j;
        if (c >= baseColunas.length) break;
        const alvo = $(`#tabela-sites input.base-celula[data-row="${r}"][data-col="${c}"]`);
        if (alvo && !alvo.readOnly) jobs.push({ input: alvo, valor: cols[j] });
      }
    }
    if (jobs.length) gravarVariasBase(jobs);
  }

  function montarTsvGrade(grade) {
    return (grade || [])
      .map((linha) => (linha || []).map((valor) => tsvCelula(valor)).join("\t"))
      .join("\n");
  }

  function decidirCopiaGrade(rect, parcial) {
    if (!rect) return false;
    const multi = rect.r1 !== rect.r2 || rect.c1 !== rect.c2;
    if (!multi && parcial) return false;
    return true;
  }

  function selecaoParcialInput(input) {
    if (!input || input.selectionStart == null || input.selectionEnd == null) return false;
    const ini = input.selectionStart;
    const fim = input.selectionEnd;
    if (ini === fim) return false;
    if (ini === 0 && fim === String(input.value || "").length) return false;
    return true;
  }

  function atualizarSelecaoArraste(sel, ponteiro, ponto) {
    if (!sel || !ponteiro || !ponto) return { sel, ponteiro, virouArraste: false };
    const dx = Math.abs(ponto.x - ponteiro.x);
    const dy = Math.abs(ponto.y - ponteiro.y);
    const passou = !!ponteiro.moved || dx > 5 || dy > 5;
    if (!passou) return { sel, ponteiro, virouArraste: false };
    const novoPtr = { ...ponteiro, moved: true, editando: false };
    let novoSel = sel;
    if (ponto.r != null && ponto.c != null) {
      novoSel = { r1: sel.r1, c1: sel.c1, r2: ponto.r, c2: ponto.c };
    }
    return { sel: novoSel, ponteiro: novoPtr, virouArraste: !ponteiro.moved };
  }

  function efeitoMouseUpSelecao(ponteiro, x, y) {
    if (!ponteiro) return "nada";
    const dx = Math.abs(x - ponteiro.x);
    const dy = Math.abs(y - ponteiro.y);
    const moved = !!ponteiro.moved || dx > 5 || dy > 5;
    if (!moved && !ponteiro.shift) return ponteiro.editando ? "manter" : "editar";
    return "focar-tabela";
  }

  function valoresRetanguloBase(area) {
    const grade = [];
    for (let r = area.r1; r <= area.r2; r += 1) {
      const linha = [];
      for (let c = area.c1; c <= area.c2; c += 1) {
        const alvo = $(`#tabela-sites input.base-celula[data-row="${r}"][data-col="${c}"]`);
        linha.push(alvo ? alvo.value : "");
      }
      grade.push(linha);
    }
    return grade;
  }

  function textoSelecaoBase() {
    const rect = retanguloBase();
    if (!rect) return "";
    return montarTsvGrade(valoresRetanguloBase(rect));
  }

  function gravarAreaTransferencia(texto) {
    const ta = document.createElement("textarea");
    ta.value = texto;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    ta.style.top = "0";
    document.body.appendChild(ta);
    const antes = document.activeElement;
    ta.focus();
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (e) {
      ok = false;
    }
    ta.remove();
    if (antes && antes.focus) {
      try {
        antes.focus();
      } catch (e2) {
        /* o foco volta para a grade no mouseup */
      }
    }
    if (!ok && navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(texto).catch(() => {});
    }
    return ok;
  }

  function gradeBaseVisivel() {
    const view = $("#view-sites");
    return !!(view && !view.classList.contains("hidden"));
  }

  function inputForaDaCelula(el) {
    if (!el || !el.closest) return false;
    const campo = el.closest("input, textarea");
    if (!campo) return false;
    return !(campo.classList && campo.classList.contains("base-celula"));
  }

  function copiarSelecaoBase(ev) {
    if (!gradeBaseVisivel()) return;
    const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
    const rect = retanguloBase();
    const parcial = !!(input && selecaoParcialInput(input));
    if (!decidirCopiaGrade(rect, parcial)) return;
    if (!ev.clipboardData) return;
    ev.preventDefault();
    ev.clipboardData.setData("text/plain", textoSelecaoBase());
  }

  function tentarCopiarSelecao(ev) {
    if (!gradeBaseVisivel() || !baseSel) return false;
    const ativo = document.activeElement;
    if (inputForaDaCelula(ativo)) return false;
    const tabela = $("#tabela-sites");
    if (!tabela) return false;
    const naGrade = ativo === tabela || (ativo && tabela.contains(ativo));
    const solto = !ativo || ativo === document.body || ativo === document.documentElement;
    if (!naGrade && !solto) return false;
    const input = ativo && ativo.classList && ativo.classList.contains("base-celula") ? ativo : null;
    const rect = retanguloBase();
    if (!decidirCopiaGrade(rect, !!(input && selecaoParcialInput(input)))) return false;
    ev.preventDefault();
    gravarAreaTransferencia(textoSelecaoBase());
    return true;
  }

  function desfazerCelulaBase(input) {
    if (!input) return;
    if (!podeEscreverArea("sites")) {
      exigirGravacao();
      return;
    }
    const col = baseColunas[Number(input.dataset.col)];
    if (!col) return;
    const salvo = input.dataset.salvo || "";
    const atual = String(input.value || "").trim();
    if (atual !== salvo) {
      input.value = salvo;
      input.classList.remove("base-erro");
      if (salvo) input.title = salvo;
      else input.removeAttribute("title");
      return;
    }
    const chave = `${input.dataset.site}|${col.id}`;
    if (!baseUndo.has(chave)) return;
    const antes = baseUndo.get(chave);
    if (antes === salvo) return;
    gravarCelulaBase(input, antes);
  }

  function teclaNaBase(ev) {
    const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
    if (!input) return;
    const ctrl = ev.ctrlKey || ev.metaKey;
    if (ctrl && !ev.shiftKey && String(ev.key || "").toLowerCase() === "z") {
      ev.preventDefault();
      desfazerCelulaBase(input);
      return;
    }
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      const r = Number(input.dataset.row);
      const c = Number(input.dataset.col);
      const abaixo = $(`#tabela-sites input.base-celula[data-row="${r + 1}"][data-col="${c}"]`);
      if (abaixo) abaixo.focus();
      else input.blur();
      return;
    }
    if (ev.key === "Escape") {
      ev.preventDefault();
      input.value = input.dataset.salvo || "";
      input.classList.remove("base-erro");
    }
  }

  let basePonteiro = null;

  function ligarGradeBaseUmaVez() {
    const tabela = $("#tabela-sites");
    if (!tabela || tabela.dataset.gradePronta === "1") return;
    tabela.dataset.gradePronta = "1";
    tabela.tabIndex = -1;
    tabela.addEventListener("paste", colarNaBase);
    tabela.addEventListener("copy", copiarSelecaoBase);
    tabela.addEventListener("input", (ev) => {
      const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
      if (!input || !celulaBaseEhData(input)) return;
      const bruto = String(input.value || "");
      const formatado = formatarDigitacaoData(bruto);
      if (formatado == null || formatado === bruto) {
        input.classList.remove("base-erro");
        return;
      }
      input.value = formatado;
      const fim = formatado.length;
      try {
        input.setSelectionRange(fim, fim);
      } catch (e) {
        /* campo só leitura */
      }
      input.classList.remove("base-erro");
    });
    document.addEventListener(
      "keydown",
      (ev) => {
        const ctrl = ev.ctrlKey || ev.metaKey;
        if (!ctrl || ev.altKey || ev.shiftKey) return;
        if (String(ev.key || "").toLowerCase() !== "c") return;
        tentarCopiarSelecao(ev);
      },
      true
    );
    tabela.addEventListener("keydown", (ev) => {
      const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
      if (input) {
        teclaNaBase(ev);
        return;
      }
      const ctrl = ev.ctrlKey || ev.metaKey;
      if (!ctrl || ev.shiftKey || !baseFoco) return;
      if (String(ev.key || "").toLowerCase() !== "z") return;
      const alvo = $(
        `#tabela-sites input.base-celula[data-row="${baseFoco.r}"][data-col="${baseFoco.c}"]`
      );
      if (!alvo) return;
      ev.preventDefault();
      desfazerCelulaBase(alvo);
    });
    tabela.addEventListener("focusout", (ev) => {
      const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
      if (!input || !tabela.contains(input)) return;
      if (input.dataset.obs === "1") return;
      gravarCelulaBase(input, input.value);
    });
    function celulaSobPonteiro(x, y) {
      const el = document.elementFromPoint(x, y);
      if (!el || !el.closest) return null;
      const input = el.closest("input.base-celula");
      if (input && tabela.contains(input)) return input;
      const td = el.closest("td[data-row][data-col]");
      if (!td || !tabela.contains(td)) return null;
      return td.querySelector("input.base-celula");
    }
    function limparSelecaoBase() {
      baseSel = null;
      baseFoco = null;
      baseArrastando = false;
      basePonteiro = null;
      tabela.classList.remove("selecionando");
      pintarSelecaoBase();
    }
    function cliqueNoBotaoExcluir(alvo) {
      return !!(alvo && alvo.closest && alvo.closest("#btn-sites-excluir"));
    }
    function celulaDoClique(alvo) {
      if (!alvo || !alvo.closest) return null;
      const direto = alvo.closest("input.base-celula");
      if (direto && tabela.contains(direto)) return direto;
      const td = alvo.closest("td[data-row][data-col]");
      if (!td || !tabela.contains(td)) return null;
      return td.querySelector("input.base-celula");
    }
    function sairEscolhaExclusao() {
      exclusaoAguardandoClique = false;
      tabela.classList.remove("escolhendo-excluir");
    }
    document.addEventListener(
      "mousedown",
      (ev) => {
        if (ev.button !== 0) return;
        const noBotao = cliqueNoBotaoExcluir(ev.target);
        if (exclusaoAguardandoClique && !tabela.contains(ev.target) && !noBotao) {
          sairEscolhaExclusao();
        }
        if (!baseSel) return;
        if (tabela.contains(ev.target)) return;
        if (noBotao) return;
        limparSelecaoBase();
      },
      true
    );
    tabela.addEventListener("mousedown", (ev) => {
      if (ev.button !== 0) return;
      if (exclusaoAguardandoClique) {
        const escolhida = celulaDoClique(ev.target);
        if (!escolhida) return;
        ev.preventDefault();
        ev.stopPropagation();
        const id = Number(escolhida.dataset.site);
        const pos = {
          r: Number(escolhida.dataset.row),
          c: Number(escolhida.dataset.col),
        };
        baseSel = { r1: pos.r, c1: pos.c, r2: pos.r, c2: pos.c };
        baseFoco = pos;
        baseArrastando = false;
        basePonteiro = null;
        tabela.classList.remove("selecionando");
        sairEscolhaExclusao();
        pintarSelecaoBase();
        const tr = escolhida.closest("tr");
        if (tr) tr.classList.add("linha-excluir-alvo");
        executarExclusaoSite(id);
        return;
      }
      const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
      if (!input || !tabela.contains(input)) return;
      const pos = { r: Number(input.dataset.row), c: Number(input.dataset.col) };
      const rect = retanguloBase();
      const bloco = !!(rect && (rect.r1 !== rect.r2 || rect.c1 !== rect.c2));
      const editando = document.activeElement === input && !bloco && !ev.shiftKey;
      if (
        !editando &&
        document.activeElement &&
        document.activeElement !== input &&
        tabela.contains(document.activeElement) &&
        document.activeElement.blur
      ) {
        document.activeElement.blur();
      }
      if (!editando) ev.preventDefault();
      basePonteiro = {
        x: ev.clientX,
        y: ev.clientY,
        moved: false,
        shift: !!ev.shiftKey,
        editando,
        r: pos.r,
        c: pos.c,
      };
      if (ev.shiftKey && baseSel) {
        baseSel = { r1: baseSel.r1, c1: baseSel.c1, r2: pos.r, c2: pos.c };
        baseArrastando = false;
        tabela.classList.remove("selecionando");
      } else {
        baseSel = { r1: pos.r, c1: pos.c, r2: pos.r, c2: pos.c };
        baseArrastando = true;
        if (editando) tabela.classList.remove("selecionando");
        else tabela.classList.add("selecionando");
      }
      baseFoco = pos;
      pintarSelecaoBase();
    });
    tabela.addEventListener("click", (ev) => {
      const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
      if (!input || input.dataset.obs !== "1" || !tabela.contains(input)) return;
      const rect = retanguloBase();
      if (rect && (rect.r1 !== rect.r2 || rect.c1 !== rect.c2)) return;
      abrirObservacaoRollout(input);
    });
    document.addEventListener("mousemove", (ev) => {
      if (!baseArrastando || !(ev.buttons & 1) || !baseSel || !basePonteiro) return;
      const sob = celulaSobPonteiro(ev.clientX, ev.clientY);
      const passo = atualizarSelecaoArraste(baseSel, basePonteiro, {
        x: ev.clientX,
        y: ev.clientY,
        r: sob ? Number(sob.dataset.row) : null,
        c: sob ? Number(sob.dataset.col) : null,
      });
      baseSel = passo.sel;
      basePonteiro = passo.ponteiro;
      if (passo.virouArraste) {
        tabela.classList.add("selecionando");
        const ativo = document.activeElement;
        if (ativo && ativo.blur && tabela.contains(ativo)) ativo.blur();
        const marca = window.getSelection ? window.getSelection() : null;
        if (marca && marca.removeAllRanges) marca.removeAllRanges();
      }
      if (passo.ponteiro.moved) pintarSelecaoBase();
    });
    document.addEventListener("mouseup", (ev) => {
      const ponteiro = basePonteiro;
      const efeito = efeitoMouseUpSelecao(ponteiro, ev.clientX, ev.clientY);
      baseArrastando = false;
      basePonteiro = null;
      tabela.classList.remove("selecionando");
      if (!ponteiro || efeito === "nada" || efeito === "manter") return;
      if (efeito === "editar") {
        const input = $(
          `#tabela-sites input.base-celula[data-row="${ponteiro.r}"][data-col="${ponteiro.c}"]`
        );
        if (input) {
          if (input.dataset.obs === "1") {
            abrirObservacaoRollout(input);
            return;
          }
          input.focus();
          const n = input.value.length;
          try {
            input.setSelectionRange(n, n);
          } catch (e) {
            /* campo só leitura */
          }
        }
        return;
      }
      if (document.activeElement && tabela.contains(document.activeElement)) {
        if (document.activeElement.blur) document.activeElement.blur();
      }
      tabela.focus();
    });
    if (typeof ResizeObserver !== "undefined") {
      const obs = new ResizeObserver(() => posicionarColunasFixas());
      obs.observe(tabela);
    }
    window.addEventListener("resize", posicionarColunasFixas);
  }

  let obsRolloutCtx = null;

  function previaObservacao(texto) {
    return String(texto == null ? "" : texto).replace(/\s+/g, " ").trim();
  }

  // Observação rollout: nova linha só em nova entrada (data no início).
  // Não quebra data no meio da frase (ex.: "RFI em 30/09/26", "obras -17/09/26").
  function quebrarDatasObservacao(texto) {
    let src = String(texto == null ? "" : texto).replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    const reData = /(?:0[1-9]|[12]\d|3[01])\/(?:0[1-9]|1[0-2])\/(?:\d{4}|\d{2})(?!\d)/g;
    const reDataIni =
      /^(?:0[1-9]|[12]\d|3[01])\/(?:0[1-9]|1[0-2])\/(?:\d{4}|\d{2})(?!\d)/;
    const midEsq = /(?:\bem|\bpara|\bde|[-–—])\s*$/i;
    // Recompõe quebras falsas já gravadas: "... em\n30/09/26" → mesma linha.
    const fundidas = [];
    for (const linha of src.split("\n")) {
      const dir = linha.replace(/^\s+/, "");
      if (fundidas.length && reDataIni.test(dir) && midEsq.test(fundidas[fundidas.length - 1])) {
        const esq = fundidas[fundidas.length - 1];
        const sep = esq.endsWith(" ") || dir.startsWith(" ") ? "" : " ";
        fundidas[fundidas.length - 1] = esq + sep + dir;
      } else {
        fundidas.push(linha);
      }
    }
    src = fundidas.join("\n");
    let out = "";
    let ultimo = 0;
    let achou;
    while ((achou = reData.exec(src))) {
      const ini = achou.index;
      const fim = ini + achou[0].length;
      out += src.slice(ultimo, ini);
      const antes = src.slice(0, ini);
      const quebra = antes.lastIndexOf("\n");
      const naLinha = quebra < 0 ? antes : antes.slice(quebra + 1);
      const depois = src.slice(fim);
      const pareceEntrada = /^\s*-/.test(depois);
      const midFrase = midEsq.test(naLinha);
      if (naLinha.trim() !== "" && pareceEntrada && !midFrase) out += "\n";
      out += achou[0];
      ultimo = fim;
    }
    out += src.slice(ultimo);
    return out;
  }

  function textoObservacaoGrade(input) {
    const linha =
      baseVisiveis[Number(input.dataset.row)] ||
      baseLinhas.find((item) => Number(item.id) === Number(input.dataset.site));
    const colIdx = Number(input.dataset.col);
    if (linha) return valorCelulaBase(linha, colIdx);
    return String(input.title || "");
  }

  function aplicarObservacaoNaGrade(siteId, colIdx, texto) {
    const cheio = String(texto == null ? "" : texto);
    const previa = previaObservacao(cheio);
    const linha = baseLinhas.find((item) => Number(item.id) === Number(siteId));
    if (linha) {
      if (!Array.isArray(linha.celulas)) linha.celulas = [];
      linha.celulas[colIdx] = cheio;
    }
    $$(`#tabela-sites input.base-celula[data-site="${siteId}"][data-col="${colIdx}"]`).forEach(
      (el) => {
        el.value = previa;
        el.dataset.salvo = previa;
        el.classList.remove("base-erro", "base-salvando");
        el.title = cheio ? quebrarDatasObservacao(cheio) : "Clique para ver a observação";
      }
    );
    const col = baseColunas[colIdx];
    if (col) sincronizarFichaCelula(siteId, col, cheio, cheio);
    atualizarContagemBase();
  }

  function fecharObservacaoRollout() {
    const mask = $("#obs-rollout-mask");
    if (mask) mask.hidden = true;
    obsRolloutCtx = null;
  }

  function garantirDialogObservacao() {
    let mask = $("#obs-rollout-mask");
    if (mask) return mask;
    mask = document.createElement("div");
    mask.id = "obs-rollout-mask";
    mask.className = "obs-rollout-mask";
    mask.hidden = true;
    mask.innerHTML = `
      <div class="obs-rollout-janela" role="dialog" aria-modal="true" aria-labelledby="obs-rollout-titulo">
        <header class="obs-rollout-head">
          <div>
            <strong id="obs-rollout-titulo">Observação Rollout</strong>
            <span id="obs-rollout-sub"></span>
          </div>
          <button type="button" class="obs-rollout-x" id="obs-rollout-fechar" aria-label="Fechar">×</button>
        </header>
        <div class="obs-rollout-corpo">
          <textarea id="obs-rollout-texto" class="obs-rollout-texto" spellcheck="true" autocomplete="off"></textarea>
        </div>
        <footer class="obs-rollout-pe">
          <button type="button" class="btn obs-rollout-fechar-btn" id="obs-rollout-cancelar">Fechar</button>
          <button type="button" class="btn primary" id="obs-rollout-salvar">Salvar</button>
        </footer>
      </div>`;
    document.body.appendChild(mask);
    mask.addEventListener("mousedown", (ev) => {
      if (ev.target !== mask) return;
      ev.preventDefault();
      fecharObservacaoRollout();
    });
    $("#obs-rollout-fechar", mask).addEventListener("click", fecharObservacaoRollout);
    $("#obs-rollout-cancelar", mask).addEventListener("click", fecharObservacaoRollout);
    $("#obs-rollout-salvar", mask).addEventListener("click", () => {
      salvarObservacaoRollout();
    });
    document.addEventListener(
      "keydown",
      (ev) => {
        if (ev.key !== "Escape" || mask.hidden) return;
        ev.preventDefault();
        ev.stopPropagation();
        fecharObservacaoRollout();
      },
      true
    );
    return mask;
  }

  function abrirObservacaoRollout(input) {
    if (!input) return;
    const colIdx = Number(input.dataset.col);
    const col = baseColunas[colIdx];
    if (!col || col.chave !== "observacao") return;
    const siteId = Number(input.dataset.site);
    if (document.activeElement === input && input.blur) input.blur();
    const mask = garantirDialogObservacao();
    if (
      obsRolloutCtx &&
      !mask.hidden &&
      obsRolloutCtx.siteId === siteId &&
      obsRolloutCtx.colIdx === colIdx
    ) {
      const aberto = $("#obs-rollout-texto");
      if (aberto && !aberto.readOnly) aberto.focus();
      return;
    }
    const linha = baseLinhas.find((item) => Number(item.id) === siteId);
    const texto = textoObservacaoGrade(input);
    const exibicao = quebrarDatasObservacao(texto);
    const pode = podeEscreverArea("sites");
    obsRolloutCtx = { siteId, colIdx, original: texto };
    const sub = $("#obs-rollout-sub");
    const partes = [];
    if (linha && linha.end_id_vortech) partes.push(String(linha.end_id_vortech));
    if (linha && linha.projeto) partes.push(String(linha.projeto));
    if (!pode) partes.push("Somente leitura");
    if (sub) sub.textContent = partes.join(" · ");
    const ta = $("#obs-rollout-texto");
    if (ta) {
      ta.value = exibicao;
      ta.readOnly = !pode;
      ta.placeholder = pode ? "Escreva a observação" : "Sem observação";
      ta.scrollTop = 0;
    }
    const btn = $("#obs-rollout-salvar");
    if (btn) btn.hidden = !pode;
    mask.hidden = false;
    if (ta && pode) {
      ta.focus();
      try {
        ta.setSelectionRange(0, 0);
      } catch (e) {
        /* campo só leitura */
      }
      ta.scrollTop = 0;
    }
  }

  async function salvarObservacaoRollout() {
    const ctx = obsRolloutCtx;
    if (!ctx) return;
    if (!podeEscreverArea("sites")) {
      exigirGravacao("sites");
      return;
    }
    const ta = $("#obs-rollout-texto");
    const btn = $("#obs-rollout-salvar");
    const col = baseColunas[ctx.colIdx];
    if (!ta || !col) return;
    // Digitação manual: preserva ENTER e o texto como o operador escreveu.
    const proximo = String(ta.value || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
    if (proximo === String(ctx.original || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim()) {
      ta.value = proximo;
      return;
    }
    if (btn) btn.disabled = true;
    try {
      const data = await api(`/api/sites/${ctx.siteId}/celula`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tipo: col.tipo,
          chave: col.chave,
          campo: col.campo || "",
          valor: proximo,
        }),
      });
      const exibir =
        data && data.valor != null ? String(data.valor) : proximo;
      aplicarObservacaoNaGrade(ctx.siteId, ctx.colIdx, exibir);
      ctx.original = exibir;
      ta.value = exibir;
      mostrarToast("Salvo", "ok", 1400);
    } catch (err) {
      mostrarToast((err && err.message) || "Não gravou.", "erro");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function linhaBaseTemHabiteSe(linha) {
    const idx = baseColunas.findIndex((c) => c && c.tipo === "etapa" && c.chave === "habite_se");
    if (idx < 0) return false;
    const val = valorCelulaBase(linha, idx);
    if (!val || valorEhNaData(val)) return false;
    return !!dataParaIso(val);
  }

  function renderSites() {
    const tb = $("#tabela-sites tbody");
    const status = $("#sites-status");
    const btnLimpar = $("#btn-sites-limpar");
    if (!tb) return;
    ligarGradeBaseUmaVez();
    baseSel = null;
    baseFoco = null;
    montarCabecalhoSites();
    const filtrados = aplicarOrdemColuna(linhasBaseFiltradas(), sitesOrdem, valorOrdemBase);
    baseVisiveis = filtrados;
    const hoje = hojeIsoLocal();
    const nCols = Math.max(baseColunas.length, 1);
    tb.innerHTML = filtrados.length
      ? filtrados
          .map((linha, i) => {
            const tds = baseColunas
              .map((col, idx) => {
                const classes = [];
                if (col.chave === "index_site") classes.push("td-index");
                else if (col.chave === "valor_aluguel") classes.push("td-moeda");
                else if (col.chave === "observacao") classes.push("td-obs");
                else if (col.tipo === "etapa" || ehDataSolta(col.chave)) {
                  classes.push("td-etapa");
                }
                const atrasoInfo = infoAtrasoCelulaBase(linha, col, idx, hoje);
                if (atrasoInfo) classes.push("atrasado");
                const tipAtraso = atrasoInfo
                  ? ` title="${esc(`Etapa atrasada — Previsto: ${atrasoInfo.previsto}`)}"`
                  : "";
                const fixa = attrsColunaFixa(idx);
                if (fixa.classe) classes.push(fixa.classe);
                const rotulo = rotuloCabPlano(linhasCabColuna(col));
                const ehObs = col.chave === "observacao";
                const leitura = podeEscreverArea("sites") && !ehObs ? "" : " readonly";
                const ehDataCol = col.tipo === "etapa" || ehDataSolta(col.chave);
                const extraData = ehDataCol
                  ? ' data-data="1" maxlength="10" inputmode="text"'
                  : "";
                const extraObs = ehObs ? ' data-obs="1" tabindex="-1"' : "";
                return `<td class="${classes.join(" ")}" data-row="${i}" data-col="${idx}"${fixa.attr ? " " + fixa.attr : ""}${tipAtraso}>
                  <input class="base-celula" type="text" size="1" value="" data-salvo=""
                    data-site="${linha.id}" data-row="${i}" data-col="${idx}"${extraData}${extraObs}${leitura}
                    spellcheck="false" autocomplete="off" aria-label="${esc(rotulo)}" />
                </td>`;
              })
              .join("");
            const idxStatus = baseColunas.findIndex((c) => c.chave === "status_geral");
            const stBase = idxStatus >= 0 ? String(valorCelulaBase(linha, idxStatus) || "").trim().toUpperCase() : "";
            const cancelado = Number(linha.cancelado || 0) === 1 || stBase.startsWith("CANCELAD");
            const habiteSeOk = !cancelado && linhaBaseTemHabiteSe(linha);
            const classesTr = [
              i % 2 ? "zebra" : "",
              habiteSeOk ? "linha-habite-se" : "",
              cancelado ? "linha-cancelado" : "",
            ]
              .filter(Boolean)
              .join(" ");
            return `<tr class="${classesTr}" data-id="${linha.id}">${tds}</tr>`;
          })
          .join("")
      : `<tr><td colspan="${nCols}">Nenhum site encontrado com os filtros atuais.</td></tr>`;
    $$("#tabela-sites tbody input.base-celula").forEach((input) => {
      const valor = valorCelulaBase(
        baseVisiveis[Number(input.dataset.row)],
        Number(input.dataset.col)
      );
      if (input.dataset.obs === "1") {
        const exibicao = quebrarDatasObservacao(valor);
        const previa = previaObservacao(exibicao);
        input.value = previa;
        input.dataset.salvo = previa;
        input.title = exibicao ? exibicao : "Clique para ver a observação";
        return;
      }
      input.value = valor;
      input.dataset.salvo = valor;
      const tdPai = input.parentElement;
      if (tdPai && tdPai.classList.contains("atrasado") && tdPai.title) {
        input.title = tdPai.title;
      } else if (valor) {
        input.title = valor;
      } else {
        input.removeAttribute("title");
      }
    });
    aplicarLargurasBase();
    const filtrando = sitesComFiltrosAtivos();
    if (status) status.textContent = "";
    if (btnLimpar) btnLimpar.disabled = !filtrando && !sitesOrdem;
    agendarPosicaoColunasFixas();
  }

  async function loadSites() {
    const tb = $("#tabela-sites tbody");
    const status = $("#sites-status");
    if (status) status.textContent = "Carregando…";
    try {
      const data = await api("/api/visao-geral");
      const ordenado = garantirIdsNoInicioVisao(data.colunas, data.linhas);
      const colunas = ordenado.colunas || [];
      const linhas = ordenado.linhas || [];
      gravarCabEnergia(colunas);
      baseColunas = colunas;
      baseLinhas = linhas.map((linha) => ({
        ...linha,
        celulas: (Array.isArray(linha.celulas) ? linha.celulas : []).map((c, idx) => {
          const col = colunas[idx];
          if (col && (col.tipo === "etapa" || ehDataSolta(col.chave))) {
            return isoParaBr(c);
          }
          return c == null ? "" : String(c);
        }),
      }));
      baseLinhas.sort((a, b) =>
        cmpIndexPadrao(
          a,
          b,
          (linha) => {
            const idx = baseColunas.findIndex((col) => col && col.chave === "index_site");
            return idx >= 0 ? valorCelulaBase(linha, idx) : "";
          },
          (linha) => linha && linha.projeto,
          (linha) => linha && linha.end_id_vortech
        )
      );
      if (sitesOrdem && !baseColunas.some((col) => col && col.id === sitesOrdem.chave)) {
        sitesOrdem = null;
      }
      if (resumoOrdem && !baseColunas.some((col) => col && col.id === resumoOrdem.chave)) {
        resumoOrdem = null;
      }
      renderSites();
      if (viewAtiva === "resumo") renderResumo();
    } catch (err) {
      const msg = (err && err.message) || "Falha ao carregar.";
      if (tb) {
        tb.innerHTML = `<tr><td>${esc(msg)}</td></tr>`;
      }
      if (status) status.textContent = msg;
      if (viewAtiva === "resumo") {
        const tbResumo = $("#tabela-resumo tbody");
        const stResumo = $("#resumo-status");
        if (tbResumo) tbResumo.innerHTML = `<tr><td>${esc(msg)}</td></tr>`;
        if (stResumo) stResumo.textContent = msg;
      }
    }
  }

  const RESUMO_COLUNAS = [
    { chave: "index_site" },
    { chave: "end_id_vortech" },
    { chave: "id_tim" },
    { chave: "end_id_tim" },
    { chave: "projeto" },
    { chave: "uf" },
    { chave: "municipio" },
    { chave: "status_geral" },
    { chave: "regional" },
    { chave: "valor_aluguel" },
    { chave: "fornecedor_aquisicao" },
    { chave: "fornecedor_licenciamento" },
    { chave: "fornecedor_construcao" },
    { chave: "status_licenciamento" },
    { chave: "rfi", campo: "real" },
  ];

  function colunaResumoExiste(col, pedido) {
    if (!col || col.chave !== pedido.chave) return false;
    if (pedido.campo) return String(col.campo || "") === pedido.campo;
    return col.tipo !== "etapa";
  }

  function colunasResumoAtivas() {
    const saida = [];
    RESUMO_COLUNAS.forEach((pedido) => {
      const src = baseColunas.findIndex((col) => colunaResumoExiste(col, pedido));
      if (src < 0) return;
      saida.push({ col: baseColunas[src], src });
    });
    return saida;
  }

  function resumoProjetoAtual() {
    const sel = $("#resumo-projeto");
    return sel ? String(sel.value || "") : "";
  }

  function linhasResumoDoProjeto() {
    const proj = resumoProjetoAtual();
    if (!proj) return baseLinhas;
    return baseLinhas.filter((linha) => String(linha.projeto || "") === proj);
  }

  function resumoComFiltrosAtivos() {
    if (termoPalavraChave("#resumo-busca")) return true;
    if (resumoProjetoAtual()) return true;
    return colunasResumoAtivas().some((item) => item.col && resumoFiltros[item.col.id] instanceof Set);
  }

  function linhasResumoFiltradas() {
    const termo = termoPalavraChave("#resumo-busca");
    const cols = colunasResumoAtivas();
    return linhasResumoDoProjeto().filter((linha) => {
      const okCols = cols.every((item) => {
        const sel = item.col && resumoFiltros[item.col.id];
        if (!(sel instanceof Set)) return true;
        return sel.has(valorCelulaBase(linha, item.src));
      });
      if (!okCols) return false;
      return celulasContemPalavra(
        termo,
        cols.map((item) => valorCelulaBase(linha, item.src))
      );
    });
  }

  function valorOrdemResumo(linha, chave) {
    const item = colunasResumoAtivas().find((col) => col.col && col.col.id === chave);
    return item ? valorCelulaBase(linha, item.src) : "";
  }

  function valoresUnicosResumo(src) {
    const set = new Set(linhasResumoDoProjeto().map((linha) => valorCelulaBase(linha, src)));
    return [...set].sort((a, b) =>
      a.localeCompare(b, "pt-BR", { sensitivity: "base", numeric: true })
    );
  }

  function fimFixoResumo(cols) {
    let fim = -1;
    for (let i = 0; i < cols.length; i++) {
      const chave = cols[i].col && cols[i].col.chave;
      if (!CHAVES_FIXAS_BASE.includes(chave)) break;
      fim = i;
      if (chave === "end_id_tim") break;
    }
    return fim;
  }

  function attrsResumoFixa(idx, fim) {
    if (fim < 0 || idx > fim) return { classe: "", attr: "" };
    const ultima = idx === fim ? " base-fixa-ultima" : "";
    return { classe: `base-fixa${ultima}`, attr: `data-fixa="${idx}"` };
  }

  function fecharPaineisFiltroResumo() {
    resumoPainelAberto = null;
    $$("#tabela-resumo .filtro-coluna-painel").forEach((el) => el.classList.remove("aberto"));
    $$("#tabela-resumo th.painel-aberto").forEach((th) => th.classList.remove("painel-aberto"));
    $$("#tabela-resumo .filtro-coluna-btn").forEach((btn) =>
      btn.setAttribute("aria-expanded", "false")
    );
  }

  function aplicarLargurasResumo() {
    const cols = colunasResumoAtivas();
    if (!cols.length) return;
    aplicarLargurasGrade(
      $("#tabela-resumo"),
      cols.map((item) => item.col),
      (idx) => linhasResumoFiltradas().map((linha) => valorCelulaBase(linha, cols[idx].src)),
      FONTE_CELULA_BASE
    );
    agendarPosicaoColunasFixas();
  }

  function atualizarContagemResumo() {
    const cols = colunasResumoAtivas();
    const linhas = linhasResumoFiltradas();
    $$("#tabela-resumo thead tr.visao-tr-contagem th").forEach((th, idx) => {
      const item = cols[idx];
      if (!item) return;
      const col = item.col;
      const ehDataCol = !!(col && (col.tipo === "etapa" || ehDataSolta(col.chave)));
      const n = linhas.reduce(
        (acc, linha) => acc + (celulaGradePreenchida(valorCelulaBase(linha, item.src), ehDataCol) ? 1 : 0),
        0
      );
      th.textContent = String(n);
    });
  }

  function montarCabecalhoResumo() {
    const thead = $("#tabela-resumo thead");
    if (!thead) return;
    const cols = colunasResumoAtivas();
    const filtrados = linhasResumoFiltradas();
    const fim = fimFixoResumo(cols);
    if (!cols.length) {
      thead.innerHTML = "";
      return;
    }
    const itensContagem = cols.map((item, idx) => {
      const fixa = attrsResumoFixa(idx, fim);
      const col = item.col;
      const ehDataCol = !!(col && (col.tipo === "etapa" || ehDataSolta(col.chave)));
      return {
        n: filtrados.reduce(
          (acc, linha) => acc + (celulaGradePreenchida(valorCelulaBase(linha, item.src), ehDataCol) ? 1 : 0),
          0
        ),
        classe: fixa.classe,
        attr: fixa.attr,
      };
    });
    const trGrupo = cols
      .map((item, idx) => {
        const col = item.col;
        const ativo = resumoFiltros[col.id] instanceof Set;
        const linhas = linhasCabColuna(col);
        const plano = rotuloCabPlano(linhas);
        const extra = col.chave === "index_site" ? " th-index" : "";
        const fixa = attrsResumoFixa(idx, fim);
        const ordemDir = resumoOrdem && resumoOrdem.chave === col.id ? resumoOrdem.dir : null;
        return `<th class="sites-th th-grupo th-campo th-simples${extra}${fixa.classe ? " " + fixa.classe : ""}${ativo ? " filtro-ativo" : ""}${ordemDir ? " ordem-ativa" : ""}"
          data-col="${esc(col.id)}"${fixa.attr ? " " + fixa.attr : ""} title="${escaparHtml(plano)}">
          ${htmlFiltroColuna({
            chave: col.id,
            rotulo: plano,
            linhasRotulo: linhas,
            valores: valoresUnicosResumo(item.src),
            selecionados: resumoFiltros[col.id],
            classeBotao: "sites-th-btn",
            ordemDir,
          })}
        </th>`;
      })
      .join("");
    thead.innerHTML = `${htmlLinhaContagem(itensContagem)}<tr class="visao-tr-grupo">${trGrupo}</tr>`;
    aplicarLargurasResumo();
    ligarCabecalhoResumo();
  }

  function ligarCabecalhoResumo() {
    const raiz = $("#tabela-resumo");
    ligarFiltrosColunas({
      raiz,
      fechar: fecharPaineisFiltroResumo,
      aoAbrir: (chave) => {
        resumoPainelAberto = chave;
      },
      aplicar: (chave, selecao) => {
        resumoFiltros[chave] = selecao;
        fecharPaineisFiltroResumo();
        renderResumo();
        salvarEstadoUi();
      },
      ordenar: (chave, dir) => {
        resumoOrdem = { chave, dir };
        fecharPaineisFiltroResumo();
        renderResumo();
      },
    });
  }

  function ligarGradeResumoUmaVez() {
    const tabela = $("#tabela-resumo");
    if (!tabela || tabela.dataset.gradePronta === "1") return;
    tabela.dataset.gradePronta = "1";
    tabela.addEventListener("input", (ev) => {
      const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
      if (!input || !celulaBaseEhData(input)) return;
      const bruto = String(input.value || "");
      const formatado = formatarDigitacaoData(bruto);
      if (formatado == null || formatado === bruto) {
        input.classList.remove("base-erro");
        return;
      }
      input.value = formatado;
      const fim = formatado.length;
      try {
        input.setSelectionRange(fim, fim);
      } catch (e) {
        /* campo só leitura */
      }
      input.classList.remove("base-erro");
    });
    tabela.addEventListener("keydown", (ev) => {
      const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
      if (!input || !tabela.contains(input)) return;
      if (ev.key !== "Enter" || ev.shiftKey) return;
      ev.preventDefault();
      const r = Number(input.dataset.row);
      const c = Number(input.dataset.col);
      const abaixo = $(`#tabela-resumo input.base-celula[data-row="${r + 1}"][data-col="${c}"]`);
      if (abaixo) abaixo.focus();
      else input.blur();
    });
    tabela.addEventListener("focusout", (ev) => {
      const input = ev.target && ev.target.closest ? ev.target.closest("input.base-celula") : null;
      if (!input || !tabela.contains(input)) return;
      gravarCelulaBase(input, input.value);
    });
  }

  function renderResumo() {
    const tb = $("#tabela-resumo tbody");
    const status = $("#resumo-status");
    const btnLimpar = $("#btn-resumo-limpar");
    if (!tb) return;
    ligarGradeResumoUmaVez();
    const cols = colunasResumoAtivas();
    montarCabecalhoResumo();
    const filtrados = aplicarOrdemColuna(linhasResumoFiltradas(), resumoOrdem, valorOrdemResumo);
    const hoje = hojeIsoLocal();
    const fim = fimFixoResumo(cols);
    const nCols = Math.max(cols.length, 1);
    tb.innerHTML = filtrados.length
      ? filtrados
          .map((linha, i) => {
            const tds = cols
              .map((item, idx) => {
                const col = item.col;
                const classes = [];
                if (col.chave === "index_site") classes.push("td-index");
                else if (col.chave === "valor_aluguel") classes.push("td-moeda");
                else if (col.tipo === "etapa" || ehDataSolta(col.chave)) classes.push("td-etapa");
                if (celulaBaseAtrasada(linha, col, item.src, hoje)) classes.push("atrasado");
                const fixa = attrsResumoFixa(idx, fim);
                if (fixa.classe) classes.push(fixa.classe);
                const rotulo = rotuloCabPlano(linhasCabColuna(col));
                const leitura = podeEscreverArea("sites") ? "" : " readonly";
                const ehDataCol = col.tipo === "etapa" || ehDataSolta(col.chave);
                const extraData = ehDataCol
                  ? ' data-data="1" maxlength="10" inputmode="text"'
                  : "";
                return `<td class="${classes.join(" ")}" data-row="${i}" data-col="${item.src}"${fixa.attr ? " " + fixa.attr : ""}>
                  <input class="base-celula" type="text" size="1" value="" data-salvo=""
                    data-site="${linha.id}" data-row="${i}" data-col="${item.src}"${extraData}${leitura}
                    spellcheck="false" autocomplete="off" aria-label="${esc(rotulo)}" />
                </td>`;
              })
              .join("");
            const idxStatusRes = baseColunas.findIndex((c) => c.chave === "status_geral");
            const stRes = idxStatusRes >= 0 ? String(valorCelulaBase(linha, idxStatusRes) || "").trim().toUpperCase() : "";
            const cancelado = Number(linha.cancelado || 0) === 1 || stRes.startsWith("CANCELAD");
            const classesTr = [i % 2 ? "zebra" : "", cancelado ? "linha-cancelado" : ""]
              .filter(Boolean)
              .join(" ");
            return `<tr class="${classesTr}" data-id="${linha.id}">${tds}</tr>`;
          })
          .join("")
      : `<tr><td colspan="${nCols}">Nenhum site encontrado com os filtros atuais.</td></tr>`;
    $$("#tabela-resumo tbody input.base-celula").forEach((input) => {
      const valor = valorCelulaBase(
        filtrados[Number(input.dataset.row)],
        Number(input.dataset.col)
      );
      input.value = valor;
      input.dataset.salvo = valor;
      const tdPai = input.parentElement;
      if (tdPai && tdPai.classList.contains("atrasado") && tdPai.title) {
        input.title = tdPai.title;
      } else if (valor) {
        input.title = valor;
      } else {
        input.removeAttribute("title");
      }
    });
    aplicarLargurasResumo();
    if (status) status.textContent = "";
    if (btnLimpar) btnLimpar.disabled = !resumoComFiltrosAtivos() && !resumoOrdem;
    agendarPosicaoColunasFixas();
  }

  function loadResumo() {
    const status = $("#resumo-status");
    if (status) status.textContent = "Carregando…";
    return loadSites();
  }

  function limparFiltrosResumo() {
    resumoFiltros = {};
    resumoOrdem = null;
    limparCampoBusca("#resumo-busca");
    const selProjeto = $("#resumo-projeto");
    if (selProjeto) selProjeto.value = "";
    fecharPaineisFiltroResumo();
    renderResumo();
    salvarEstadoUi();
  }

  function limparFiltrosSites() {
    sitesFiltros = {};
    sitesOrdem = null;
    limparCampoBusca("#sites-busca");
    const selProjeto = $("#sites-projeto");
    if (selProjeto) selProjeto.value = "";
    const selStatus = $("#sites-status-filtro");
    if (selStatus) selStatus.value = "";
    fecharPaineisFiltroSites();
    renderSites();
    salvarEstadoUi();
  }

  const ROLLOUT_NOMES_CURTOS = {
    acionamento_cliente: ["Acionamento", "do", "Cliente"],
    recebimento_sarf: ["SARF", "Receb."],
    acionamento_sar: ["SAR", "Acion."],
    recebimento_sar1: ["SAR1", "Receb."],
    recebimento_sar2: ["SAR2", "Receb."],
    qualificacao_tim: ["Qualif.", "TIM"],
    contrato: ["Contrato", "Locador", "Assinado"],
    sondagem: ["Sondagem"],
    executivo: ["Proj. Exec.", "ENVIO"],
    executivo_tim: ["Proj. Exec.", "APROV."],
    prot_urb: ["Licenciamento", "Urb.", "Prot."],
    lic_urb: ["Licenciamento", "Urb."],
    prot_amb: ["Licenciamento", "Amb.", "Prot."],
    lic_amb: ["Licenciamento", "Amb."],
    comar: ["COMAR", "Emissão"],
    cuos: ["CUOS", "Emissão"],
    rcu: ["RCU"],
    ntp: ["NTP"],
    ndd: ["NDD"],
    inicio_obra: ["Início", "obra"],
    energia_provisoria: ["Energia", "prov."],
    energia_definitiva: ["Energia", "def."],
    rfi: ["RFI"],
  };

  function hojeIsoLocal() {
    const hoje = new Date();
    const ano = hoje.getFullYear();
    const mes = String(hoje.getMonth() + 1).padStart(2, "0");
    const dia = String(hoje.getDate()).padStart(2, "0");
    return `${ano}-${mes}-${dia}`;
  }

  const MSG_DATA = "Use a data no formato dd/mm/aaaa";
  const MSG_DATA_OU_NA = "Use a data no formato dd/mm/aaaa ou N/A";

  function valorEhNaData(valor) {
    return /^n\s*\/\s*a$/i.test(String(valor == null ? "" : valor).trim());
  }

  function dataCalendarioOk(ano, mes, dia) {
    const dt = new Date(ano, mes - 1, dia);
    return dt.getFullYear() === ano && dt.getMonth() === mes - 1 && dt.getDate() === dia;
  }

  function celulaBaseEhData(input) {
    if (!input) return false;
    if (input.dataset.data === "1") return true;
    const col = baseColunas[Number(input.dataset.col)];
    return !!(col && (col.tipo === "etapa" || ehDataSolta(col.chave)));
  }

  function validarDataDigitada(valor, opcoes) {
    const s = String(valor == null ? "" : valor).trim();
    if (!s) return { ok: true, iso: "", exibir: "" };
    if (opcoes && opcoes.aceitarNa && valorEhNaData(s)) {
      return { ok: true, iso: "N/A", exibir: "N/A", na: true };
    }
    const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(s);
    if (!m) return { ok: false };
    const dia = +m[1];
    const mes = +m[2];
    const ano = +m[3];
    if (!dataCalendarioOk(ano, mes, dia)) return { ok: false };
    const dd = String(dia).padStart(2, "0");
    const mm = String(mes).padStart(2, "0");
    return { ok: true, iso: `${ano}-${mm}-${dd}`, exibir: `${dd}/${mm}/${ano}` };
  }

  function formatarDigitacaoData(bruto) {
    const s = String(bruto || "");
    if (/^\s*n/i.test(s)) return null;
    if (/[^\d/]/.test(s)) return null;
    const dig = s.replace(/\D/g, "").slice(0, 8);
    if (dig.length > 4) return `${dig.slice(0, 2)}/${dig.slice(2, 4)}/${dig.slice(4)}`;
    if (dig.length > 2) return `${dig.slice(0, 2)}/${dig.slice(2)}`;
    return dig;
  }

  function dataParaIso(valor) {
    const s = String(valor || "").trim();
    if (!s) return "";
    let m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
    if (m) {
      const ano = +m[1];
      const mes = +m[2];
      const dia = +m[3];
      return dataCalendarioOk(ano, mes, dia) ? `${m[1]}-${m[2]}-${m[3]}` : "";
    }
    m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(s);
    if (m) {
      const dia = +m[1];
      const mes = +m[2];
      const ano = +m[3];
      if (!dataCalendarioOk(ano, mes, dia)) return "";
      return `${ano}-${String(mes).padStart(2, "0")}-${String(dia).padStart(2, "0")}`;
    }
    return "";
  }

  function isoParaBr(valor) {
    const s = String(valor == null ? "" : valor).trim();
    if (!s) return "";
    const iso = dataParaIso(s);
    if (!iso) return s;
    const [ano, mes, dia] = iso.split("-");
    return `${dia}/${mes}/${ano}`;
  }

  function brParaIsoCampo(valor) {
    const s = String(valor || "").trim();
    if (!s) return "";
    const chk = validarDataDigitada(s);
    return chk.ok ? chk.iso : null;
  }

  function textoDataDigitada(valor, opcoes) {
    const s = String(valor || "").trim();
    if (!s) return "";
    const chk = validarDataDigitada(s, opcoes);
    return chk.ok ? chk.exibir : null;
  }

  function aplicarMascaraData(input, opcoes) {
    if (!input || input.dataset.mascaraData === "1") return;
    const aceitarNa = !!(opcoes && opcoes.aceitarNa);
    const msgErro = aceitarNa ? MSG_DATA_OU_NA : MSG_DATA;
    input.dataset.mascaraData = "1";
    if (!input.hasAttribute("data-original")) {
      input.dataset.original = String(input.value || "").trim();
    }
    input.addEventListener("input", () => {
      const bruto = String(input.value || "");
      const formatado = formatarDigitacaoData(bruto);
      if (formatado == null) return;
      if (formatado !== bruto) {
        input.value = formatado;
        const fim = formatado.length;
        try {
          input.setSelectionRange(fim, fim);
        } catch (e) {
          /* campo só leitura */
        }
      }
      input.classList.remove("invalido");
    });
    input.addEventListener("blur", () => {
      const bruto = String(input.value || "").trim();
      const original = String(input.dataset.original || "");
      if (!bruto || bruto === original) {
        input.classList.remove("invalido");
        return;
      }
      const chk = validarDataDigitada(bruto, { aceitarNa });
      if (chk.ok) {
        input.value = chk.exibir;
        input.classList.remove("invalido");
        return;
      }
      input.value = original;
      input.classList.remove("invalido");
      mostrarToast(msgErro, "erro");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }

  const ETAPAS_ENVIO_ASSINATURA = new Set(["rcu", "ntp", "ndd"]);

  function etapaEhEnvioAssinatura(etapaOuCol) {
    if (!etapaOuCol) return false;
    if (etapaOuCol.envio_assinatura) return true;
    const chave = String(etapaOuCol.chave || "");
    if (ETAPAS_ENVIO_ASSINATURA.has(chave)) return true;
    const txt = `${etapaOuCol.rotulo || ""} ${etapaOuCol.grupo || ""}`.toLowerCase();
    return /\benviada\b/.test(txt) || /\bassinada\b/.test(txt);
  }

  function indicadorRollout(etapa, hoje) {
    const real = String((etapa && etapa.real) || "").trim();
    const planejado = String((etapa && etapa.planejado) || "").trim();
    const soReal = !!(etapa && etapa.so_real);
    const envioAssinatura = etapaEhEnvioAssinatura(etapa);
    if (valorEhNaData(real) || (!real && valorEhNaData(planejado))) {
      return { classe: "neutro", rotulo: "N/A", detalhe: "Não aplicável (N/A)" };
    }
    if (real) {
      return { classe: "ok", rotulo: "OK", detalhe: `Real: ${isoParaBr(real)}` };
    }
    if (soReal || envioAssinatura) {
      return { classe: "neutro", rotulo: "Sem data", detalhe: envioAssinatura ? "Sem Assinada" : "Sem Real" };
    }
    const previstoIso = dataParaIso(planejado);
    if (!previstoIso) {
      return { classe: "neutro", rotulo: "Sem datas", detalhe: "Sem Previsto e sem Real" };
    }
    if (hoje <= previstoIso) {
      return { classe: "prazo", rotulo: "No prazo", detalhe: `Previsto: ${isoParaBr(planejado)}` };
    }
    return { classe: "atrasado", rotulo: "Atrasado", detalhe: `Previsto: ${isoParaBr(planejado)}` };
  }

  function valorColunaRollout(site, chave, hoje) {
    if (!chave.startsWith("etapa:")) {
      return String(site && site[chave] != null ? site[chave] : "").trim();
    }
    const etapaChave = chave.slice(6);
    const etapa = (site.etapas || []).find((item) => item.chave === etapaChave) || {};
    const meta = (rolloutEtapas || []).find((item) => item.chave === etapaChave);
    return indicadorRollout(
      {
        ...etapa,
        chave: etapaChave,
        so_real: !!(etapa.so_real || (meta && meta.so_real)),
        envio_assinatura: !!(
          etapa.envio_assinatura ||
          (meta && meta.envio_assinatura) ||
          ETAPAS_ENVIO_ASSINATURA.has(etapaChave)
        ),
      },
      hoje
    ).rotulo;
  }

  function valoresUnicosRollout(chave, hoje) {
    return [...new Set(rolloutTodos.map((site) => valorColunaRollout(site, chave, hoje)))].sort(
      (a, b) => a.localeCompare(b, "pt-BR", { sensitivity: "base", numeric: true })
    );
  }

  function rolloutComFiltrosAtivos() {
    if (termoPalavraChave("#rollout-busca")) return true;
    return rolloutColunas.some((col) => rolloutFiltros[col.chave] instanceof Set);
  }

  function rolloutFiltrados(hoje) {
    const termo = termoPalavraChave("#rollout-busca");
    return rolloutTodos.filter((site) => {
      const okCols = rolloutColunas.every((col) => {
        const selecao = rolloutFiltros[col.chave];
        if (!(selecao instanceof Set)) return true;
        return selecao.has(valorColunaRollout(site, col.chave, hoje));
      });
      if (!okCols) return false;
      return celulasContemPalavra(
        termo,
        rolloutColunas.map((col) => valorColunaRollout(site, col.chave, hoje))
      );
    });
  }

  function fecharPaineisFiltroRollout() {
    rolloutPainelAberto = null;
    $$("#tabela-rollout .filtro-coluna-painel").forEach((painel) =>
      painel.classList.remove("aberto")
    );
    $$("#tabela-rollout .rollout-th-filter").forEach((th) =>
      th.classList.remove("painel-aberto")
    );
    $$("#tabela-rollout .filtro-coluna-btn").forEach((btn) =>
      btn.setAttribute("aria-expanded", "false")
    );
  }

  function classesStickyRollout(col) {
    if (!col) return "";
    if (col.chave === "index_site") return "rollout-index-col";
    if (col.chave === "end_id_vortech") return "rollout-id-col rollout-id-col-1";
    if (col.chave === "id_tim") return "rollout-id-col rollout-id-col-2";
    if (col.chave === "end_id_tim") return "rollout-id-col rollout-id-col-3";
    return "";
  }

  function montarCabecalhoRollout(hoje) {
    const thead = $("#tabela-rollout thead");
    if (!thead) return;
    const filtrados = rolloutFiltrados(hoje);
    const itensContagem = rolloutColunas.map((col) => ({
      n: filtrados.reduce(
        (acc, site) =>
          acc + (celulaGradePreenchida(valorColunaRollout(site, col.chave, hoje)) ? 1 : 0),
        0
      ),
      classe: classesStickyRollout(col),
    }));
    thead.innerHTML =
      htmlLinhaContagem(itensContagem) +
      `<tr>` +
      rolloutColunas
        .map((col) => {
          const ativo = rolloutFiltros[col.chave] instanceof Set;
          const ordemDir =
            rolloutOrdem && rolloutOrdem.chave === col.chave ? rolloutOrdem.dir : null;
          const classeFixa = classesStickyRollout(col);
          return `<th class="rollout-th-filter${classeFixa ? ` ${classeFixa}` : ""}${ativo ? " filtro-ativo" : ""}${ordemDir ? " ordem-ativa" : ""}"
            title="${esc(rotuloCabPlano(col.linhas || col.rotulo))}">
            ${htmlFiltroColuna({
              chave: col.chave,
              rotulo: col.rotulo,
              linhasRotulo: col.linhas,
              valores: valoresUnicosRollout(col.chave, hoje),
              selecionados: rolloutFiltros[col.chave],
              classeBotao: "rollout-th-btn",
              ordemDir,
            })}
          </th>`;
        })
        .join("") +
      `</tr>`;
    ligarFiltrosColunas({
      raiz: $("#tabela-rollout"),
      fechar: fecharPaineisFiltroRollout,
      aoAbrir: (chave) => {
        rolloutPainelAberto = chave;
      },
      aplicar: (chave, selecao) => {
        rolloutFiltros[chave] = selecao;
        fecharPaineisFiltroRollout();
        renderRollout();
        salvarEstadoUi();
      },
      ordenar: (chave, dir) => {
        rolloutOrdem = { chave, dir };
        fecharPaineisFiltroRollout();
        renderRollout();
      },
    });
  }

  function renderRollout() {
    const tbody = $("#tabela-rollout tbody");
    const status = $("#rollout-status");
    const btnLimpar = $("#btn-rollout-limpar");
    if (!tbody) return;
    const hoje = hojeIsoLocal();
    montarCabecalhoRollout(hoje);
    const filtrados = rolloutFiltrados(hoje);
    const sites = rolloutOrdem
      ? aplicarOrdemColuna(filtrados, rolloutOrdem, (site, chave) =>
          valorColunaRollout(site, chave, hoje)
        )
      : [...filtrados].sort(cmpIndexSite);
    tbody.innerHTML = sites.length
      ? sites
          .map((site) => {
            const porChave = Object.fromEntries(
              (site.etapas || []).map((etapa) => [etapa.chave, etapa])
            );
            const indicadores = rolloutEtapas
              .map((meta) => {
                const etapa = porChave[meta.chave] || {};
                const indicador = indicadorRollout(
                  {
                    ...etapa,
                    chave: meta.chave,
                    so_real: !!(etapa.so_real || meta.so_real),
                    envio_assinatura: !!(
                      etapa.envio_assinatura ||
                      meta.envio_assinatura ||
                      ETAPAS_ENVIO_ASSINATURA.has(meta.chave)
                    ),
                  },
                  hoje
                );
                return `<td class="rollout-indicador"><span class="rollout-dot ${indicador.classe}"
                  role="img" aria-label="${esc(indicador.rotulo)}"
                  title="${esc(meta.nome)} — ${esc(indicador.rotulo)}. ${esc(indicador.detalhe)}"></span></td>`;
              })
              .join("");
            const idxSite =
              site.index_site == null || site.index_site === ""
                ? ""
                : String(site.index_site).trim();
            return `<tr data-id="${site.id}">
              <td class="rollout-index-col">${esc(idxSite)}</td>
              <td class="rollout-id-col rollout-id-col-1"><button type="button" class="site-id-link site-id-principal" data-id="${site.id}">${esc(site.end_id_vortech)}</button></td>
              <td class="rollout-id-col rollout-id-col-2"><button type="button" class="site-id-link" data-id="${site.id}">${esc(site.id_tim)}</button></td>
              <td class="rollout-id-col rollout-id-col-3"><button type="button" class="site-id-link" data-id="${site.id}">${esc(site.end_id_tim)}</button></td>
              ${indicadores}
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="${rolloutColunas.length}">Nenhum site encontrado com os filtros atuais.</td></tr>`;
    $$("#tabela-rollout tbody [data-id]").forEach((botao) =>
      botao.addEventListener("click", () => openSite(+botao.dataset.id))
    );
    const filtrando = rolloutComFiltrosAtivos();
    if (status) status.textContent = "";
    if (btnLimpar) btnLimpar.disabled = !filtrando && !rolloutOrdem;
  }

  async function loadRollout() {
    const tabela = $("#tabela-rollout");
    const thead = tabela && tabela.querySelector("thead");
    const tbody = tabela && tabela.querySelector("tbody");
    const status = $("#rollout-status");
    if (!thead || !tbody) return;
    if (status) status.textContent = "Carregando…";
    tbody.innerHTML = `<tr><td>Carregando Rollout…</td></tr>`;
    try {
      const data = await api("/api/rollout");
      rolloutEtapas = Array.isArray(data.etapas) ? data.etapas : [];
      rolloutTodos = Array.isArray(data.sites) ? [...data.sites].sort(cmpIndexSite) : [];
      rolloutColunas = [
        { chave: "index_site", rotulo: "INDEX" },
        { chave: "end_id_vortech", rotulo: "END_ID Vortech" },
        { chave: "id_tim", rotulo: "ID TIM" },
        { chave: "end_id_tim", rotulo: "END_ID TIM" },
        ...rolloutEtapas.map((etapa) => ({
          chave: `etapa:${etapa.chave}`,
          rotulo: etapa.nome,
          linhas: ROLLOUT_NOMES_CURTOS[etapa.chave] || [etapa.nome],
          so_real: !!etapa.so_real,
          envio_assinatura: !!etapa.envio_assinatura,
        })),
      ];
      const chavesValidas = new Set(rolloutColunas.map((col) => col.chave));
      Object.keys(rolloutFiltros).forEach((chave) => {
        if (!chavesValidas.has(chave)) delete rolloutFiltros[chave];
      });
      if (rolloutOrdem && !chavesValidas.has(rolloutOrdem.chave)) rolloutOrdem = null;
      renderRollout();
    } catch (err) {
      thead.innerHTML = "";
      tbody.innerHTML = `<tr><td>${esc((err && err.message) || "Falha ao carregar.")}</td></tr>`;
      if (status) status.textContent = (err && err.message) || "Falha.";
    }
  }

  function limparFiltrosRollout() {
    rolloutColunas.forEach((col) => {
      rolloutFiltros[col.chave] = null;
    });
    rolloutOrdem = null;
    limparCampoBusca("#rollout-busca");
    fecharPaineisFiltroRollout();
    renderRollout();
    salvarEstadoUi();
  }

  function ligarRolagemHorizontalTabela(wrap) {
    if (!wrap || wrap.dataset.scrollH === "1") return;
    wrap.dataset.scrollH = "1";
    wrap.addEventListener(
      "wheel",
      (ev) => {
        if (wrap.scrollWidth <= wrap.clientWidth + 1) return;
        const horizontalNativo = Math.abs(ev.deltaX) > Math.abs(ev.deltaY);
        if (!ev.shiftKey && !horizontalNativo) return;
        const desloc = ev.shiftKey ? ev.deltaY : ev.deltaX;
        if (!desloc) return;
        wrap.scrollLeft += desloc;
        ev.preventDefault();
      },
      { passive: false }
    );
  }
  ligarRolagemHorizontalTabela($("#view-sites .sites-wrap"));
  ligarRolagemHorizontalTabela($("#view-resumo .sites-wrap"));
  ligarRolagemHorizontalTabela($("#view-rollout .rollout-wrap"));
  window.addEventListener("resize", () => {
    posicionarColunasFixas();
    posicionarDemaisGradesFixas();
  });

  const btnSitesLimpar = $("#btn-sites-limpar");
  if (btnSitesLimpar) {
    btnSitesLimpar.addEventListener("click", () => limparFiltrosSites());
  }
  const selSitesProjeto = $("#sites-projeto");
  if (selSitesProjeto) {
    selSitesProjeto.addEventListener("change", () => {
      fecharPaineisFiltroSites();
      renderSites();
      salvarEstadoUi();
    });
  }
  const selSitesStatus = $("#sites-status-filtro");
  if (selSitesStatus) {
    selSitesStatus.addEventListener("change", () => {
      fecharPaineisFiltroSites();
      renderSites();
      salvarEstadoUi();
    });
  }
  const btnSitesAtualizar = $("#btn-sites-atualizar");
  if (btnSitesAtualizar) {
    btnSitesAtualizar.addEventListener("click", () => loadSites());
  }
  const btnResumoLimpar = $("#btn-resumo-limpar");
  if (btnResumoLimpar) {
    btnResumoLimpar.addEventListener("click", () => limparFiltrosResumo());
  }
  const selResumoProjeto = $("#resumo-projeto");
  if (selResumoProjeto) {
    selResumoProjeto.addEventListener("change", () => {
      fecharPaineisFiltroResumo();
      renderResumo();
      salvarEstadoUi();
    });
  }
  const btnResumoAtualizar = $("#btn-resumo-atualizar");
  if (btnResumoAtualizar) {
    btnResumoAtualizar.addEventListener("click", () => loadResumo());
  }
  ligarPalavraChave("#resumo-busca", () => renderResumo());
  document.addEventListener("click", () => {
    if (resumoPainelAberto != null) fecharPaineisFiltroResumo();
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && resumoPainelAberto != null) fecharPaineisFiltroResumo();
  });

  function sitesMarcadosNaSelecao() {
    const ids = new Set();
    if (baseSel) {
      const r1 = Math.min(baseSel.r1, baseSel.r2);
      const r2 = Math.max(baseSel.r1, baseSel.r2);
      for (let r = r1; r <= r2; r += 1) {
        const linha = baseVisiveis[r];
        const id = linha ? Number(linha.id) : 0;
        if (id > 0) ids.add(id);
      }
    }
    if (!ids.size && baseFoco) {
      const linha = baseVisiveis[baseFoco.r];
      const id = linha ? Number(linha.id) : 0;
      if (id > 0) ids.add(id);
    }
    if (!ids.size) {
      const ativo = document.activeElement;
      const id = ativo && ativo.dataset ? Number(ativo.dataset.site) : 0;
      if (id > 0) ids.add(id);
    }
    return [...ids];
  }

  function irParaLinhaNova(siteId) {
    const id = Number(siteId);
    const tr = id ? $(`#tabela-sites tbody tr[data-id="${id}"]`) : null;
    const wrap = $("#view-sites .sites-wrap");
    if (!tr) {
      if (wrap) wrap.scrollTop = wrap.scrollHeight;
      return false;
    }
    tr.classList.add("linha-nova-destaque");
    const input = tr.querySelector("input.base-celula:not([readonly])");
    if (input) {
      const r = Number(input.dataset.row);
      const c = Number(input.dataset.col);
      if (Number.isFinite(r) && Number.isFinite(c)) {
        baseSel = { r1: r, c1: c, r2: r, c2: c };
        baseFoco = { r, c };
        pintarSelecaoBase();
      }
      if (wrap) wrap.scrollLeft = 0;
      input.scrollIntoView({ block: "center", inline: "nearest" });
      input.focus();
      const n = String(input.value || "").length;
      try {
        input.setSelectionRange(n, n);
      } catch (e) {
        /* campo só leitura */
      }
    } else {
      tr.scrollIntoView({ block: "center", inline: "nearest" });
    }
    window.setTimeout(() => {
      if (tr.isConnected) tr.classList.remove("linha-nova-destaque");
    }, 1800);
    return true;
  }

  async function executarExclusaoSite(siteId) {
    const id = Number(siteId);
    if (!id || exclusaoEmCurso) return;
    exclusaoEmCurso = true;
    const btn = $("#btn-sites-excluir");
    try {
      const sim = await perguntarSimNao("Excluir este site?");
      $$("#tabela-sites tbody tr.linha-excluir-alvo").forEach((tr) =>
        tr.classList.remove("linha-excluir-alvo")
      );
      if (!sim) return;
      if (btn) btn.disabled = true;
      await api(`/api/sites/${id}`, { method: "DELETE" });
      baseSel = null;
      baseFoco = null;
      await loadSites();
      mostrarToast("Site excluído", "ok", 1600);
    } catch (err) {
      mostrarToast((err && err.message) || "Não consegui excluir.", "erro");
    } finally {
      exclusaoEmCurso = false;
      if (btn) btn.disabled = false;
    }
  }

  function fecharEscolhaProjeto() {
    const caixa = $("#nova-linha-projeto");
    if (caixa) caixa.classList.add("hidden");
  }

  function linhaNovaVisivel(siteId) {
    const id = Number(siteId);
    const tr = id ? $(`#tabela-sites tbody tr[data-id="${id}"]`) : null;
    if (!tr) return false;
    const wrap = $("#view-sites .sites-wrap");
    if (!wrap) return true;
    const caixa = wrap.getBoundingClientRect();
    const linha = tr.getBoundingClientRect();
    if (linha.height <= 0) return false;
    return linha.bottom > caixa.top + 4 && linha.top < caixa.bottom - 4;
  }

  async function abrirEscolhaProjeto() {
    const caixa = $("#nova-linha-projeto");
    const opcoes = $("#nova-linha-opcoes");
    if (!caixa || !opcoes || !caixa.classList.contains("hidden")) return;
    opcoes.replaceChildren();
    const aguarda = document.createElement("p");
    aguarda.className = "recado-rotulo";
    aguarda.textContent = "Carregando projetos…";
    opcoes.appendChild(aguarda);
    caixa.classList.remove("hidden");
    try {
      const data = await api("/api/sites/projetos");
      const projetos = (Array.isArray(data.projetos) ? data.projetos : [])
        .map((nome) => String(nome || "").trim())
        .filter(Boolean);
      opcoes.replaceChildren();
      if (!projetos.length) {
        const vazio = document.createElement("p");
        vazio.className = "recado-rotulo";
        vazio.textContent = "Não há projeto na base.";
        opcoes.appendChild(vazio);
        return;
      }
      projetos.forEach((nome) => {
        const botao = document.createElement("button");
        botao.type = "button";
        botao.className = "btn primary";
        botao.textContent = nome;
        botao.addEventListener("click", () => confirmarNovaLinha(nome));
        opcoes.appendChild(botao);
      });
      const primeiro = opcoes.querySelector("button");
      if (primeiro) primeiro.focus();
    } catch (err) {
      fecharEscolhaProjeto();
      mostrarToast((err && err.message) || "Não consegui abrir os projetos.", "erro");
    }
  }

  async function confirmarNovaLinha(projeto) {
    const nome = String(projeto || "").trim();
    if (!nome || criandoLinhaSite) return;
    criandoLinhaSite = true;
    const btn = $("#btn-sites-nova");
    if (btn) btn.disabled = true;
    $$("#nova-linha-opcoes button").forEach((el) => {
      el.disabled = true;
    });
    try {
      const data = await api("/api/sites/nova-linha", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ projeto: nome }),
      });
      fecharEscolhaProjeto();
      limparCampoBusca("#sites-busca");
      sitesFiltros = {};
      sitesOrdem = null;
      const sel = $("#sites-projeto");
      if (sel && sel.value && sel.value !== nome) {
        const tem = [...sel.options].some((op) => op.value === nome);
        sel.value = tem ? nome : "";
        salvarEstadoUi();
      }
      await loadSites();
      const siteId = data && data.site ? data.site.id : 0;
      linhaNovaEsperandoId = Number(siteId) || 0;
      irParaLinhaNova(siteId);
      mostrarToast("Linha criada", "ok", 1600);
    } catch (err) {
      mostrarToast((err && err.message) || "Não consegui criar a linha.", "erro");
    } finally {
      criandoLinhaSite = false;
      if (btn) btn.disabled = false;
      $$("#nova-linha-opcoes button").forEach((el) => {
        el.disabled = false;
      });
    }
  }

  const btnNovaLinhaCancelar = $("#nova-linha-cancelar");
  if (btnNovaLinhaCancelar) {
    btnNovaLinhaCancelar.addEventListener("click", () => fecharEscolhaProjeto());
  }

  function fecharModalSla() {
    const modal = $("#sla-rollout-modal");
    if (modal) modal.classList.add("hidden");
    const aviso = $("#sla-rollout-aviso");
    if (aviso) {
      aviso.hidden = true;
      aviso.textContent = "";
    }
  }

  async function abrirModalSla() {
    const modal = $("#sla-rollout-modal");
    const lista = $("#sla-rollout-lista");
    const aviso = $("#sla-rollout-aviso");
    const btnSalvar = $("#sla-rollout-salvar");
    if (!modal || !lista) return;
    if (aviso) {
      aviso.hidden = true;
      aviso.textContent = "";
    }
    lista.innerHTML = `<p class="hint" style="padding:10px 4px;">Carregando…</p>`;
    modal.classList.remove("hidden");
    const podeEditar = podeEscreverArea("sites");
    if (btnSalvar) btnSalvar.hidden = !podeEditar;
    try {
      const data = await api("/api/sla-rollout");
      const itens = Array.isArray(data && data.itens) ? data.itens : [];
      if (!itens.length) {
        lista.innerHTML = `<p class="hint" style="padding:10px 4px;">Nenhuma coluna prevista encontrada.</p>`;
        return;
      }
      lista.innerHTML = itens
        .map((item) => {
          const val = item.dias != null && item.dias !== "" ? String(item.dias) : "";
          const readonlyAttr = podeEditar ? "" : " readonly";
          return `<div class="sla-item">
            <label class="sla-item-label" for="sla-inp-${esc(item.chave)}">${esc(item.rotulo || item.chave)}</label>
            <div class="sla-item-input-wrap">
              <input type="text" inputmode="numeric" maxlength="4"
                id="sla-inp-${esc(item.chave)}"
                class="sla-input"
                data-chave="${esc(item.chave)}"
                value="${esc(val)}"
                placeholder="—"
                autocomplete="off"${readonlyAttr} />
              <span class="sla-dias-sufixo">dias</span>
            </div>
          </div>`;
        })
        .join("");
      $$(".sla-input", lista).forEach((inp) => {
        inp.addEventListener("input", () => {
          const limpo = String(inp.value || "").replace(/\D/g, "").slice(0, 4);
          if (limpo !== inp.value) inp.value = limpo;
        });
      });
      const primeiro = $(".sla-input", lista);
      if (primeiro && podeEditar) primeiro.focus();
    } catch (err) {
      lista.innerHTML = "";
      if (aviso) {
        aviso.hidden = false;
        aviso.textContent = (err && err.message) || "Não consegui carregar o SLA.";
      }
    }
  }

  async function salvarModalSla() {
    if (!exigirGravacao("sites")) return;
    const lista = $("#sla-rollout-lista");
    const aviso = $("#sla-rollout-aviso");
    const btnSalvar = $("#sla-rollout-salvar");
    if (!lista) return;
    const itens = {};
    $$(".sla-input", lista).forEach((inp) => {
      const chave = inp.dataset.chave;
      if (!chave) return;
      const v = String(inp.value || "").trim();
      itens[chave] = v === "" ? null : Number(v);
    });
    if (aviso) {
      aviso.hidden = true;
      aviso.textContent = "";
    }
    if (btnSalvar) btnSalvar.disabled = true;
    try {
      await api("/api/sla-rollout", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ itens }),
      });
      fecharModalSla();
      mostrarToast("SLA salvo. Será aplicado apenas em novos sites.", "ok", 2600);
    } catch (err) {
      if (aviso) {
        aviso.hidden = false;
        aviso.textContent = (err && err.message) || "Não consegui salvar o SLA.";
      }
    } finally {
      if (btnSalvar) btnSalvar.disabled = false;
    }
  }

  const btnSitesSla = $("#btn-sites-sla");
  if (btnSitesSla) {
    btnSitesSla.addEventListener("click", () => abrirModalSla());
  }
  const btnSlaFechar = $("#sla-rollout-fechar");
  if (btnSlaFechar) {
    btnSlaFechar.addEventListener("click", () => fecharModalSla());
  }
  const btnSlaSalvar = $("#sla-rollout-salvar");
  if (btnSlaSalvar) {
    btnSlaSalvar.addEventListener("click", () => salvarModalSla());
  }
  const modalSlaOverlay = $("#sla-rollout-modal");
  if (modalSlaOverlay) {
    modalSlaOverlay.addEventListener("click", (ev) => {
      if (ev.target === modalSlaOverlay) fecharModalSla();
    });
  }
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape") return;
    const modal = $("#sla-rollout-modal");
    if (modal && !modal.classList.contains("hidden")) {
      ev.preventDefault();
      fecharModalSla();
    }
  });

  const btnSitesNova = $("#btn-sites-nova");
  if (btnSitesNova) {
    btnSitesNova.addEventListener("click", async () => {
      if (criandoLinhaSite) return;
      if (!exigirGravacao("sites")) return;
      const caixa = $("#nova-linha-projeto");
      if (caixa && !caixa.classList.contains("hidden")) return;
      if (linhaNovaEsperandoId) {
        if (!linhaNovaVisivel(linhaNovaEsperandoId)) {
          irParaLinhaNova(linhaNovaEsperandoId);
          return;
        }
        linhaNovaEsperandoId = 0;
      }
      await abrirEscolhaProjeto();
    });
  }

  const btnSitesExcluir = $("#btn-sites-excluir");
  if (btnSitesExcluir) {
    btnSitesExcluir.addEventListener("click", async () => {
      if (!exigirGravacao("sites")) return;
      const ids = sitesMarcadosNaSelecao();
      if (ids.length > 1) {
        exclusaoAguardandoClique = false;
        const tabela = $("#tabela-sites");
        if (tabela) tabela.classList.remove("escolhendo-excluir");
        mostrarToast("Selecione só um site.", "erro");
        return;
      }
      if (ids.length === 1) {
        exclusaoAguardandoClique = false;
        const tabela = $("#tabela-sites");
        if (tabela) tabela.classList.remove("escolhendo-excluir");
        await executarExclusaoSite(ids[0]);
        return;
      }
      exclusaoAguardandoClique = true;
      const tabela = $("#tabela-sites");
      if (tabela) tabela.classList.add("escolhendo-excluir");
      mostrarToast("Clique no site que deseja excluir.", "ok", 4000);
    });
  }
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape" || !exclusaoAguardandoClique) return;
    exclusaoAguardandoClique = false;
    const tabela = $("#tabela-sites");
    if (tabela) tabela.classList.remove("escolhendo-excluir");
  });
  ligarPalavraChave("#sites-busca", () => renderSites());
  document.addEventListener("click", () => {
    if (sitesPainelAberto != null) fecharPaineisFiltroSites();
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && sitesPainelAberto != null) fecharPaineisFiltroSites();
  });
  const btnRolloutLimpar = $("#btn-rollout-limpar");
  if (btnRolloutLimpar) {
    btnRolloutLimpar.addEventListener("click", () => limparFiltrosRollout());
  }
  ligarPalavraChave("#rollout-busca", () => renderRollout());
  document.addEventListener("click", () => {
    if (rolloutPainelAberto != null) fecharPaineisFiltroRollout();
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && rolloutPainelAberto != null) fecharPaineisFiltroRollout();
  });

  function textoPctDocs(linha) {
    const total = Number(linha && linha.total);
    if (!Number.isFinite(total) || total <= 0) return "—";
    let n = Number(linha && linha.pct);
    if (!Number.isFinite(n)) n = 0;
    n = Math.max(0, Math.min(100, Math.round(n)));
    return `${n}%`;
  }

  function valorColunaDocs(linha, chave) {
    if (chave.startsWith("doc:")) {
      const codigo = chave.slice(4);
      const item = (linha.itens || []).find((it) => String(it.codigo) === codigo);
      return String(item && String(item.status).toUpperCase() === "OK" ? "OK" : "PENDENTE");
    }
    if (chave === "pct") return textoPctDocs(linha);
    return String(linha[chave] == null ? "" : linha[chave]).trim();
  }

  function valoresUnicosDocs(chave) {
    return [...new Set(docsTodos.map((linha) => valorColunaDocs(linha, chave)))].sort(
      (a, b) => a.localeCompare(b, "pt-BR", { sensitivity: "base", numeric: true })
    );
  }

  function fecharPaineisFiltroDocs() {
    docsPainelAberto = null;
    $$("#tabela-docs .filtro-coluna-painel").forEach((painel) =>
      painel.classList.remove("aberto")
    );
    $$("#tabela-docs .docs-th-filtro").forEach((th) =>
      th.classList.remove("painel-aberto")
    );
    $$("#tabela-docs .filtro-coluna-btn").forEach((btn) =>
      btn.setAttribute("aria-expanded", "false")
    );
  }

  function docsComFiltrosAtivos() {
    return docsColunas.some((col) => docsFiltros[col.chave] instanceof Set);
  }

  function docsFiltrados() {
    const termo = termoPalavraChave("#docs-busca");
    return docsTodos.filter((linha) => {
      const okCols = docsColunas.every((col) => {
        const selecionados = docsFiltros[col.chave];
        return !(selecionados instanceof Set) ||
          selecionados.has(valorColunaDocs(linha, col.chave));
      });
      if (!okCols) return false;
      return celulasContemPalavra(
        termo,
        docsColunas.map((col) => valorColunaDocs(linha, col.chave))
      );
    });
  }

  function montarCabecalhoDocs() {
    const thead = $("#tabela-docs thead");
    const filtrados = docsFiltrados();
    const fimFixo = fimColunasIdentificacao(docsColunas.map((col) => col.chave));
    const itensContagem = docsColunas.map((col, idx) => {
      const fixa = attrsGradeFixa(idx, fimFixo);
      if (col.semContagem) return { n: "—", classe: fixa.classe, attr: fixa.attr };
      return {
        n: filtrados.reduce(
          (acc, linha) =>
            acc + (celulaGradePreenchida(valorColunaDocs(linha, col.chave)) ? 1 : 0),
          0
        ),
        classe: fixa.classe,
        attr: fixa.attr,
      };
    });
    thead.innerHTML = `${htmlLinhaContagem(
      itensContagem,
      `<th class="th-acao th-contagem"></th>`
    )}<tr>${docsColunas
      .map((col, idx) => {
        const ativo = docsFiltros[col.chave] instanceof Set;
        const ordemDir = docsOrdem && docsOrdem.chave === col.chave ? docsOrdem.dir : null;
        const fixa = attrsGradeFixa(idx, fimFixo);
        return `<th class="${col.classe} docs-th-filtro${fixa.classe ? " " + fixa.classe : ""}${ativo ? " filtro-ativo" : ""}${ordemDir ? " ordem-ativa" : ""}"${fixa.attr ? " " + fixa.attr : ""}
          title="${esc(col.titulo || col.rotulo)}">
          ${htmlFiltroColuna({
            chave: col.chave,
            rotulo: col.rotulo,
            linhasRotulo: col.linhas,
            valores: valoresUnicosDocs(col.chave),
            selecionados: docsFiltros[col.chave],
            classeBotao: "docs-th-btn",
            ordemDir,
          })}
        </th>`;
      })
      .join("")}<th class="th-acao"></th></tr>`;
    ligarFiltrosColunas({
      raiz: $("#tabela-docs"),
      fechar: fecharPaineisFiltroDocs,
      aoAbrir: (chave) => { docsPainelAberto = chave; },
      aplicar: (chave, selecao) => {
        docsFiltros[chave] = selecao;
        fecharPaineisFiltroDocs();
        montarCabecalhoDocs();
        renderLinhasDocs();
      },
      ordenar: (chave, dir) => {
        docsOrdem = { chave, dir };
        fecharPaineisFiltroDocs();
        montarCabecalhoDocs();
        renderLinhasDocs();
      },
    });
  }

  function ligarAcoesDocs() {
    $$("#tabela-docs .badge-doc-panel").forEach((b) =>
      b.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        abrirPainelDoc(b);
      })
    );
    $$("#tabela-docs .cell-drop").forEach((td) =>
      ligarDropCelula(td, +td.dataset.id, td.dataset.tipo)
    );
    $$("#tabela-docs .btn-site-book").forEach((b) =>
      b.addEventListener("click", () => gerarSiteBook(+b.dataset.id))
    );
  }

  function renderLinhasDocs() {
    const linhas = aplicarOrdemColuna(docsFiltrados(), docsOrdem, valorColunaDocs);
    const tb = $("#tabela-docs tbody");
    tb.innerHTML = linhas.length
      ? linhas.map((L) => {
          const cells = (L.itens || [])
            .map(
              (it) =>
                `<td class="cell-status cell-drop" data-id="${L.id}" data-tipo="${esc(it.codigo)}" title="${esc(rotuloCabPlano(it.nome))} — clique no badge ou arraste arquivos">${badgeDocCell(it, L.id)}</td>`
            )
            .join("");
          const idxSite =
            L.index_site == null || L.index_site === "" ? "" : String(L.index_site);
          const fimFixo = fimColunasIdentificacao(docsColunas.map((col) => col.chave));
          const celId = (idx, extra, html) => {
            const fixa = attrsGradeFixa(idx, fimFixo);
            const cls = [extra, fixa.classe].filter(Boolean).join(" ");
            return `<td class="${cls}"${fixa.attr ? " " + fixa.attr : ""}>${html}</td>`;
          };
          return `<tr data-id="${L.id}">
            ${celId(0, "td-meta td-index", esc(idxSite))}
            ${celId(1, "td-meta", `<strong>${esc(L.end_id_vortech)}</strong>`)}
            ${celId(2, "td-meta", esc(L.id_tim || ""))}
            ${celId(3, "td-meta", esc(L.end_id_tim || ""))}
            <td class="td-meta">${esc(L.projeto)}</td>
            <td class="td-meta">${esc(L.uf || "")}</td>
            <td class="td-meta">${esc(L.municipio || "")}</td>
            <td class="td-meta">${esc(L.status_geral || "")}</td>
            <td class="td-n"><span class="badge ok">${L.ok}</span></td>
            <td class="td-n"><span class="badge pendente">${L.pendentes}</span></td>
            <td class="td-n td-pct-doc">${esc(valorColunaDocs(L, "pct"))}</td>
            ${cells}
            <td class="td-acao">
              <button type="button" class="btn small ghost btn-site-book" data-id="${L.id}" data-end="${esc(L.end_id_vortech)}" title="Gerar Site Book (ZIP)">Site Book</button>
            </td>
          </tr>`;
        }).join("")
      : `<tr><td colspan="${docsColunas.length + 1}">Nenhum site encontrado com os filtros atuais.</td></tr>`;
    const completos = linhas.filter((linha) => Number(linha.pendentes) === 0).length;
    $("#docs-resumo").innerHTML = `
      <div class="pill" style="color:var(--ok)">Completos: ${completos}</div>
      <div class="pill" style="color:var(--pendente)">Incompletos: ${linhas.length - completos}</div>
    `;
    $("#btn-docs-limpar").disabled =
      !docsComFiltrosAtivos() &&
      !$("#docs-projeto").value &&
      !docsOrdem &&
      !termoPalavraChave("#docs-busca");
    ligarAcoesDocs();
    agendarPosicaoColunasFixas();
  }

  function ajustarAreaRolagemDocs() {
    const wrap = $("#view-docs .table-wrap");
    const view = $("#view-docs");
    if (!wrap || !view || view.classList.contains("hidden")) return;
    const margemInferior = 18;
    const topo = wrap.getBoundingClientRect().top;
    const altura = Math.max(180, window.innerHeight - topo - margemInferior);
    wrap.style.height = `${altura}px`;
    wrap.style.maxHeight = `${altura}px`;
  }

  async function loadDocs() {
    fecharCaixasUpload();
    fecharPaineisFiltroDocs();
    const projeto = $("#docs-projeto").value;
    const qs = projeto ? `?projeto=${encodeURIComponent(projeto)}` : "";
    const data = await api("/api/documentacao" + qs);
    const tipos = data.tipos || [];
    const tabela = $("#tabela-docs");
    let colgroup = tabela.querySelector("colgroup");
    if (!colgroup) {
      colgroup = document.createElement("colgroup");
      tabela.prepend(colgroup);
    }
    colgroup.innerHTML =
      `<col class="col-index" /><col class="col-end" /><col class="col-id-tim" /><col class="col-end-tim" />` +
      `<col class="col-proj" /><col class="col-uf" />` +
      `<col class="col-mun" /><col class="col-status" />` +
      `<col class="col-n" /><col class="col-n" /><col class="col-pct-doc" />` +
      tipos.map(() => `<col class="col-doc" />`).join("") +
      `<col class="col-acao" />`;

    docsTodos = Array.isArray(data.linhas)
      ? [...data.linhas].sort(cmpIndexSite)
      : [];
    docsColunas = [
      { chave: "index_site", rotulo: "INDEX", classe: "th-meta th-index" },
      { chave: "end_id_vortech", rotulo: "END_ID Vortech", classe: "th-meta" },
      { chave: "id_tim", rotulo: "ID TIM", classe: "th-meta" },
      { chave: "end_id_tim", rotulo: "END_ID TIM", classe: "th-meta" },
      { chave: "projeto", rotulo: "Projeto", classe: "th-meta" },
      { chave: "uf", rotulo: "UF", classe: "th-meta" },
      { chave: "municipio", rotulo: "Município", classe: "th-meta" },
      { chave: "status_geral", rotulo: "Status Geral", classe: "th-meta" },
      { chave: "ok", rotulo: "OK", classe: "th-n" },
      { chave: "pendentes", rotulo: "Pend.", classe: "th-n" },
      {
        chave: "pct",
        rotulo: "% documentação OK",
        titulo: "% documentação OK",
        linhas: ["%", "documentação", "OK"],
        classe: "th-n th-pct-doc",
        semContagem: true,
      },
      ...tipos.map((t) => ({
        chave: `doc:${t.codigo}`,
        rotulo: t.nome,
        titulo: rotuloCabPlano(t.nome),
        linhas: linhasRotuloCab(t.nome),
        classe: "th-doc",
      })),
    ];
    const chaves = new Set(docsColunas.map((col) => col.chave));
    Object.keys(docsFiltros).forEach((chave) => {
      if (!chaves.has(chave)) delete docsFiltros[chave];
    });
    if (docsOrdem && !chaves.has(docsOrdem.chave)) docsOrdem = null;
    montarCabecalhoDocs();
    renderLinhasDocs();
    ajustarAreaRolagemDocs();
  }

  async function gerarSiteBook(siteId) {
    if (!exigirGravacao("docs")) return;
    const res = await fetch(`/api/sites/${siteId}/site-book`, { method: "POST" });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      alert(data.erro || "Não foi possível gerar o Site Book.");
      return;
    }
    const blob = await res.blob();
    const disposition = res.headers.get("Content-Disposition") || "";
    const utf8 = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    const simples = disposition.match(/filename="?([^";]+)"?/i);
    let nome = "Site-Book.ZIP";
    try {
      nome = decodeURIComponent((utf8?.[1] || simples?.[1] || nome).trim());
    } catch (_) {
      nome = (simples?.[1] || nome).trim();
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = nome;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  $("#btn-docs-atualizar").addEventListener("click", () => {
    salvarEstadoUi();
    loadDocs();
  });
  $("#docs-projeto").addEventListener("change", () => {
    salvarEstadoUi();
    loadDocs();
  });
  $("#btn-docs-limpar").addEventListener("click", () => {
    docsFiltros = {};
    docsOrdem = null;
    $("#docs-projeto").value = "";
    limparCampoBusca("#docs-busca");
    salvarEstadoUi();
    loadDocs();
  });

  let docsSyncEmCurso = false;
  let docsSyncErros = [];
  let docsSyncTimer = null;
  let docsSyncInicioMs = 0;
  let docsSyncEstado = {
    pendentes: 0,
    sites: 0,
    processados: 0,
    sucesso: 0,
    falhas: 0,
    atual: null,
  };
  const DOCS_SYNC_LOTE = 4;

  function fmtSegundos(s) {
    const n = Number(s);
    if (!Number.isFinite(n) || n < 0) return "—";
    if (n < 60) return `${Math.round(n)}s`;
    const m = Math.floor(n / 60);
    const r = Math.round(n % 60);
    return `${m}m ${r}s`;
  }

  function pararRelogioDocsSync() {
    if (docsSyncTimer) {
      window.clearInterval(docsSyncTimer);
      docsSyncTimer = null;
    }
  }

  function iniciarRelogioDocsSync() {
    pararRelogioDocsSync();
    docsSyncInicioMs = Date.now();
    const tick = () => {
      const decorrido = (Date.now() - docsSyncInicioMs) / 1000;
      const dec = $("#docs-sync-dec");
      if (dec) dec.textContent = fmtSegundos(decorrido);
      const processados = Number(docsSyncEstado.processados || 0);
      const total = Number(docsSyncEstado.pendentes || 0);
      const vel = processados > 0 && decorrido > 0 ? processados / decorrido : 0;
      const velEl = $("#docs-sync-vel");
      if (velEl) velEl.textContent = vel > 0 ? `${vel.toFixed(2)} arq/s` : "—";
      const etaEl = $("#docs-sync-eta");
      if (etaEl) {
        if (vel > 0 && processados < total) {
          etaEl.textContent = fmtSegundos((total - processados) / vel);
        } else {
          etaEl.textContent = "—";
        }
      }
    };
    tick();
    docsSyncTimer = window.setInterval(tick, 1000);
  }

  function mostrarErroDocsSync(msg) {
    const el = $("#docs-sync-erro");
    if (!el) return;
    if (msg) {
      el.textContent = msg;
      el.classList.remove("hidden");
    } else {
      el.textContent = "";
      el.classList.add("hidden");
    }
  }

  function abrirModalDocsSync() {
    const mask = $("#docs-sync-mask");
    const modal = $("#docs-sync-modal");
    if (mask) mask.classList.remove("hidden");
    if (modal) modal.classList.remove("hidden");
    docsSyncErros = [];
    mostrarErroDocsSync("");
    const fechar = $("#docs-sync-fechar");
    const copiar = $("#docs-sync-copiar");
    const resumo = $("#docs-sync-resumo");
    const errosWrap = $("#docs-sync-erros-wrap");
    if (fechar) {
      fechar.classList.add("hidden");
      fechar.disabled = true;
    }
    if (copiar) copiar.classList.add("hidden");
    if (resumo) resumo.classList.add("hidden");
    if (errosWrap) errosWrap.classList.add("hidden");
  }

  function fecharModalDocsSync() {
    if (docsSyncEmCurso) return;
    pararRelogioDocsSync();
    const mask = $("#docs-sync-mask");
    const modal = $("#docs-sync-modal");
    if (mask) mask.classList.add("hidden");
    if (modal) modal.classList.add("hidden");
  }

  function atualizarUiDocsSync(ev) {
    const total = Number(ev.pendentes || 0);
    const processados = Number(ev.processados || 0);
    const pct = total > 0 ? Math.min(100, Math.round((processados / total) * 100)) : 0;
    const status = $("#docs-sync-status");
    const pctEl = $("#docs-sync-pct");
    const cont = $("#docs-sync-contagem");
    const fill = $("#docs-sync-bar-fill");
    const ok = $("#docs-sync-ok");
    const falha = $("#docs-sync-falha");
    const atual = $("#docs-sync-atual");
    if (status && ev.mensagem) status.textContent = ev.mensagem;
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (cont) cont.textContent = `${processados} / ${total}`;
    if (fill) fill.style.width = `${pct}%`;
    if (ok) ok.textContent = String(ev.sucesso || 0);
    if (falha) falha.textContent = String(ev.falhas || 0);
    if (atual && Object.prototype.hasOwnProperty.call(ev, "atual")) {
      const a = ev.atual || {};
      const end = a.end_id_vortech || "—";
      const tipo = a.tipo_nome || a.tipo || "—";
      const nome = a.nome_arquivo || "—";
      atual.textContent = `Processando agora: ${end} · ${tipo} · ${nome}`;
    }
  }

  function mostrarResumoDocsSync(ev) {
    pararRelogioDocsSync();
    const resumo = $("#docs-sync-resumo");
    const txt = $("#docs-sync-resumo-txt");
    const errosWrap = $("#docs-sync-erros-wrap");
    const tbody = $("#docs-sync-erros-body");
    const fechar = $("#docs-sync-fechar");
    const copiar = $("#docs-sync-copiar");
    docsSyncErros = Array.isArray(ev.erros) ? ev.erros : [];
    if (resumo) resumo.classList.remove("hidden");
    if (txt) {
      txt.textContent =
        `Concluído: ${ev.sucesso || 0} armazenados com sucesso, ` +
        `${ev.falhas || 0} com falha (status dos painéis não foi alterado).`;
    }
    if (tbody) {
      tbody.innerHTML = docsSyncErros.length
        ? docsSyncErros
            .map(
              (e) => `<tr>
                <td>${esc(e.end_id_vortech || "")}</td>
                <td>${esc(e.tipo_nome || "")}</td>
                <td>${esc(e.nome_arquivo || "")}<br><span style="color:#6b7280;font-size:11px">${esc(e.caminho || "")}</span></td>
                <td>${esc(e.motivo || "")}</td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="4">Nenhuma falha neste lote.</td></tr>`;
    }
    if (errosWrap) {
      if (docsSyncErros.length) errosWrap.classList.remove("hidden");
      else errosWrap.classList.add("hidden");
    }
    if (copiar) {
      if (docsSyncErros.length) copiar.classList.remove("hidden");
      else copiar.classList.add("hidden");
    }
    if (fechar) {
      fechar.classList.remove("hidden");
      fechar.disabled = false;
    }
  }

  async function sincronizarDocsStorage() {
    if (!exigirGravacao("docs")) return;
    if (docsSyncEmCurso) return;
    const btn = $("#btn-docs-sync");
    if (btn) btn.disabled = true;
    try {
      mostrarToast("Verificando arquivos pendentes no Storage…", "ok", 2500);
      const pend = await api("/api/documentacao/sync-storage/pendentes");
      const itens = Array.isArray(pend.itens) ? pend.itens : [];
      const x = Number(pend.pendentes || itens.length || 0);
      const y = Number(pend.sites || 0);
      if (x <= 0 || !itens.length) {
        alert("Todos os documentos já estão sincronizados no Supabase Storage.");
        return;
      }

      docsSyncEmCurso = true;
      docsSyncEstado = {
        pendentes: x,
        sites: y,
        processados: 0,
        sucesso: 0,
        falhas: 0,
        atual: itens[0] || null,
      };
      abrirModalDocsSync();
      iniciarRelogioDocsSync();
      atualizarUiDocsSync({
        mensagem: `${x} imagens referentes a ${y} sites estão sendo baixadas e armazenadas...`,
        processados: 0,
        pendentes: x,
        sucesso: 0,
        falhas: 0,
        atual: itens[0] || null,
      });

      const erros = [];
      for (let i = 0; i < itens.length; i += DOCS_SYNC_LOTE) {
        const lote = itens.slice(i, i + DOCS_SYNC_LOTE);
        const atual = lote[0] || null;
        docsSyncEstado.atual = atual;
        const restantes = Math.max(0, x - docsSyncEstado.processados);
        atualizarUiDocsSync({
          mensagem: `${restantes} imagens referentes a ${y} sites estão sendo baixadas e armazenadas...`,
          processados: docsSyncEstado.processados,
          pendentes: x,
          sucesso: docsSyncEstado.sucesso,
          falhas: docsSyncEstado.falhas,
          atual,
        });

        let data;
        try {
          data = await api("/api/documentacao/sync-storage", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ itens: lote }),
          });
        } catch (errLote) {
          // Marca o lote inteiro como falha visível e segue — não trava a fila.
          const motivo =
            (errLote && errLote.message) || "Falha na requisição do lote.";
          mostrarErroDocsSync(`Aviso no lote: ${motivo}`);
          lote.forEach((item) => {
            docsSyncEstado.falhas += 1;
            docsSyncEstado.processados += 1;
            erros.push({
              end_id_vortech: item.end_id_vortech || "",
              tipo_nome: item.tipo_nome || item.tipo || "",
              nome_arquivo: item.nome_arquivo || "",
              caminho: item.caminho || "",
              motivo,
            });
          });
          atualizarUiDocsSync({
            mensagem: `${Math.max(0, x - docsSyncEstado.processados)} imagens referentes a ${y} sites estão sendo baixadas e armazenadas...`,
            processados: docsSyncEstado.processados,
            pendentes: x,
            sucesso: docsSyncEstado.sucesso,
            falhas: docsSyncEstado.falhas,
            atual: lote[lote.length - 1] || atual,
          });
          continue;
        }

        const resultados = Array.isArray(data.resultados) ? data.resultados : [];
        if (resultados.length) {
          resultados.forEach((r) => {
            docsSyncEstado.processados += 1;
            if (r.resultado === "ok") docsSyncEstado.sucesso += 1;
            else {
              docsSyncEstado.falhas += 1;
              erros.push({
                end_id_vortech: r.end_id_vortech || "",
                tipo_nome: r.tipo_nome || "",
                nome_arquivo: r.nome_arquivo || "",
                caminho: r.caminho || "",
                motivo: r.motivo || "Falha",
              });
            }
            atualizarUiDocsSync({
              mensagem:
                docsSyncEstado.processados < x
                  ? `${Math.max(0, x - docsSyncEstado.processados)} imagens referentes a ${y} sites estão sendo baixadas e armazenadas...`
                  : "Sincronização concluída.",
              processados: docsSyncEstado.processados,
              pendentes: x,
              sucesso: docsSyncEstado.sucesso,
              falhas: docsSyncEstado.falhas,
              atual: r,
            });
          });
        } else {
          // Fallback se a API não devolver resultados detalhados.
          docsSyncEstado.sucesso += Number(data.sucesso || 0);
          docsSyncEstado.falhas += Number(data.falhas || 0);
          docsSyncEstado.processados += lote.length;
          if (Array.isArray(data.erros)) erros.push(...data.erros);
          atualizarUiDocsSync({
            mensagem:
              docsSyncEstado.processados < x
                ? `${Math.max(0, x - docsSyncEstado.processados)} imagens referentes a ${y} sites estão sendo baixadas e armazenadas...`
                : "Sincronização concluída.",
            processados: docsSyncEstado.processados,
            pendentes: x,
            sucesso: docsSyncEstado.sucesso,
            falhas: docsSyncEstado.falhas,
            atual: lote[lote.length - 1] || atual,
          });
        }
      }

      docsSyncEmCurso = false;
      mostrarErroDocsSync("");
      atualizarUiDocsSync({
        mensagem: "Sincronização concluída.",
        processados: docsSyncEstado.processados,
        pendentes: x,
        sucesso: docsSyncEstado.sucesso,
        falhas: docsSyncEstado.falhas,
        atual: docsSyncEstado.atual,
      });
      mostrarResumoDocsSync({
        sucesso: docsSyncEstado.sucesso,
        falhas: docsSyncEstado.falhas,
        erros,
      });
    } catch (err) {
      docsSyncEmCurso = false;
      pararRelogioDocsSync();
      const msg =
        err && err.message
          ? err.message
          : "Não foi possível sincronizar os documentos.";
      const modal = $("#docs-sync-modal");
      if (modal && !modal.classList.contains("hidden")) {
        mostrarErroDocsSync(msg);
        const fechar = $("#docs-sync-fechar");
        if (fechar) {
          fechar.classList.remove("hidden");
          fechar.disabled = false;
        }
      } else {
        alert(msg);
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  const btnDocsSync = $("#btn-docs-sync");
  if (btnDocsSync) {
    btnDocsSync.addEventListener("click", () => {
      sincronizarDocsStorage();
    });
  }
  const btnDocsSyncFechar = $("#docs-sync-fechar");
  if (btnDocsSyncFechar) {
    btnDocsSyncFechar.addEventListener("click", async () => {
      fecharModalDocsSync();
      await loadDocs();
    });
  }
  const btnDocsSyncCopiar = $("#docs-sync-copiar");
  if (btnDocsSyncCopiar) {
    btnDocsSyncCopiar.addEventListener("click", async () => {
      const linhas = [
        "END_ID Vortech;Documento;Arquivo;Caminho;Motivo",
        ...docsSyncErros.map((e) =>
          [e.end_id_vortech, e.tipo_nome, e.nome_arquivo, e.caminho, e.motivo]
            .map((v) => `"${String(v || "").replace(/"/g, '""')}"`)
            .join(";")
        ),
      ];
      try {
        await navigator.clipboard.writeText(linhas.join("\n"));
        mostrarToast("Relatório de erros copiado.", "ok");
      } catch (_) {
        alert("Não foi possível copiar. Selecione e copie manualmente.");
      }
    });
  }
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape") return;
    const modal = $("#docs-sync-modal");
    if (!modal || modal.classList.contains("hidden")) return;
    if (docsSyncEmCurso) {
      ev.preventDefault();
      return;
    }
    fecharModalDocsSync();
  });

  ligarPalavraChave("#docs-busca", () => {
    if (!docsColunas.length) return;
    montarCabecalhoDocs();
    renderLinhasDocs();
  });
  document.addEventListener("click", () => {
    if (docsPainelAberto != null) fecharPaineisFiltroDocs();
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && docsPainelAberto != null) fecharPaineisFiltroDocs();
  });
  window.addEventListener("resize", ajustarAreaRolagemDocs);

  function closeDrawer() {
    $("#drawer").classList.add("hidden");
    $("#drawer-mask").classList.add("hidden");
    $("#drawer").setAttribute("aria-hidden", "true");
    siteAberto = null;
    salvarEstadoUi();
  }

  $("#drawer-fechar").addEventListener("click", closeDrawer);
  $("#drawer-mask").addEventListener("click", closeDrawer);

  async function openSite(id) {
    const data = await api(`/api/sites/${id}`);
    siteAberto = data.site;
    renderDrawer(siteAberto);
    $("#drawer").classList.remove("hidden");
    $("#drawer-mask").classList.remove("hidden");
    $("#drawer").setAttribute("aria-hidden", "false");
    salvarEstadoUi();
  }

  function valCadastro(v) {
    if (v == null || v === "") return "";
    return String(v);
  }

  /** Interpreta valor de aluguel (número, "700", "700,00", "R$ 700,00"). */
  function parseValorAluguel(v) {
    if (v == null || v === "") return null;
    if (typeof v === "number") return Number.isFinite(v) ? v : null;
    let s = String(v).trim();
    if (!s) return null;
    s = s.replace(/R\$\s*/gi, "").trim();
    if (!s) return null;
    if (s.includes(",")) {
      const n = parseFloat(s.replace(/\./g, "").replace(",", "."));
      return Number.isFinite(n) ? n : null;
    }
    if (/^\d{1,3}(\.\d{3})+$/.test(s)) {
      const n = parseFloat(s.replace(/\./g, ""));
      return Number.isFinite(n) ? n : null;
    }
    const n = parseFloat(s.replace(/\s/g, ""));
    return Number.isFinite(n) ? n : null;
  }

  function formatarMoedaBR(v) {
    const n = typeof v === "number" ? v : parseValorAluguel(v);
    if (n == null) return "";
    return n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }

  /** Máscara digitando centavos (700 → R$ 7,00; 70000 → R$ 700,00). */
  function aplicarMascaraMoeda(input) {
    if (!input) return;
    input.addEventListener("input", () => {
      const dig = String(input.value || "").replace(/\D/g, "");
      if (!dig) {
        input.value = "";
        return;
      }
      const n = parseInt(dig, 10) / 100;
      input.value = n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
    });
    input.addEventListener("blur", () => {
      const n = parseValorAluguel(input.value);
      input.value = n == null ? "" : formatarMoedaBR(n);
    });
  }

  function renderDrawer(site) {
    $("#drawer-titulo").textContent = site.end_id_vortech;
    $("#drawer-sub").textContent = `${site.projeto || ""} · ${site.uf || ""} · ${site.municipio || ""}`;
    // Preferir lista oficial do backend (já ordenada + vazias). Fallback: meta/ETAPA_NOMES.
    let etapas = Array.isArray(site.etapas) ? site.etapas.slice() : [];
    const temOficial =
      etapas.length > 0 && etapas.every((e) => e && e.chave && e.nome != null);
    if (!temOficial || !etapas.some((e) => e.chave === "ndd")) {
      const porChave = Object.fromEntries(
        (site.etapas || []).map((e) => [e.chave, e])
      );
      const ordem =
        etapasMeta.length > 0
          ? etapasMeta
          : Object.entries(ETAPA_NOMES).map(([chave, nome]) => ({ chave, nome }));
      etapas = ordem.map((meta) => {
        const row = porChave[meta.chave] || {};
        return {
          chave: meta.chave,
          nome: meta.nome || ETAPA_NOMES[meta.chave] || meta.chave,
          planejado: row.planejado || "",
          real: row.real || "",
          so_real: !!(row.so_real || meta.so_real),
        };
      });
    }
    etapas = etapas.filter(
      (e) =>
        !["energia", "aprovacao_valor", "kit", "kit_aprovado"].includes(e.chave) &&
        (ETAPA_NOMES[e.chave] || (etapasMeta || []).some((m) => m.chave === e.chave))
    );
    const body = $("#drawer-body");
    const campo = (id, label, valor, opts = {}) => {
      const tipo = opts.type || "text";
      const ro = opts.readonly
        ? "readonly tabindex='-1' class='cad-input cad-readonly'"
        : "class='cad-input'";
      const linhasLabel = String(label || "")
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
      const labelHtml = linhasLabel.map((s) => esc(s)).join("<br>");
      return `<label class="cad-field"><span>${labelHtml}</span>
        <input ${ro} type="${tipo}" id="${id}" value="${esc(valCadastro(valor))}" ${opts.attr || ""} /></label>`;
    };
    const statusG = (site.status_geral || "").trim();
    const medidor =
      codigoMedidor(site.numero_medidor) ||
      extrairCodigoMedidor(site.concessionaria_energia) ||
      "—";
    const fornecedor = soFornecedorEnergia(site.concessionaria_energia) || "—";
    body.innerHTML = `
      <div class="ficha-topo">
        <div class="ficha-status">
          <span class="badge ${statusG === "RFI" ? "ok" : "pendente"}">Status Geral: ${esc(statusG || "—")}</span>
          <span class="ficha-dado">Número Medidor: ${esc(medidor)}</span>
          <span class="ficha-dado">Fornecedor de Energia: ${esc(fornecedor)}</span>
        </div>
      </div>

      <div class="cadastro-bloco accordion-section">
        <button type="button" class="accordion-toggle" aria-expanded="false" aria-controls="cadastro-conteudo">
          <span>Cadastro</span>
          <span class="accordion-chevron" aria-hidden="true"></span>
        </button>
        <div class="accordion-content" id="cadastro-conteudo" hidden>
          <p class="hint">Dados do site e acompanhamento do roll-out. END_ID Vortech é a chave.</p>
          <div class="cad-grid">
          ${campo("cad-index", "INDEX", site.index_site == null || site.index_site === "" ? "" : String(site.index_site), { readonly: true })}
          ${campo("cad-end-vortech", "END_ID Vortech", site.end_id_vortech, { readonly: true })}
          ${campo("cad-id-tim", "ID TIM", site.id_tim)}
          ${campo("cad-end-tim", "END_ID TIM", site.end_id_tim)}
          ${campo("cad-projeto", "Projeto", site.projeto)}
          ${campo("cad-uf", "UF", site.uf)}
          ${campo("cad-municipio", "Município", site.municipio)}
          ${campo("cad-lat", "LAT", site.lat, { type: "text", attr: 'inputmode="decimal"' })}
          ${campo("cad-long", "LONG", site.long, { type: "text", attr: 'inputmode="decimal"' })}
          ${campo("cad-oc", "OC", site.oc)}
          ${campo("cad-altura", "Altura (EV)", site.altura_ev, { type: "text", attr: 'inputmode="decimal"' })}
          ${campo("cad-rf-azimute", "RF (azimute)", site.rf_azimute)}
          ${campo("cad-tx", "TX", site.tx)}
          ${campo("cad-status-geral", "Status Geral", site.status_geral)}
          ${campo("cad-status-detalhado", "Status\nDetalhado", site.status_detalhado)}
          ${campo("cad-atendimento", "Atendimento", site.atendimento)}
          ${campo("cad-focal", "Ponto Focal\nRegional", site.focal)}
          ${campo("cad-regional", "Regional", site.regional)}
          ${campo("cad-lote", "Lote", site.lote)}
          ${campo("cad-prioridade", "Prioridade", site.prioridade)}
          ${campo("cad-candidato", "Candidato\nQualificado", site.candidato_aprovado)}
          ${campo("cad-aluguel", "Valor\nAluguel", formatarMoedaBR(site.valor_aluguel), {
            type: "text",
            attr: 'inputmode="decimal" autocomplete="off" placeholder="R$ 0,00"',
          })}
          ${campo("cad-status-lic", "Licenciamento\nStatus Geral", site.status_licenciamento)}
          ${campo("cad-concessionaria", "Fornecedor de Energia", soFornecedorEnergia(site.concessionaria_energia))}
          ${campo("cad-numero-medidor", "Número Medidor", codigoMedidor(site.numero_medidor) || extrairCodigoMedidor(site.concessionaria_energia))}
          ${campo("cad-forn-aquisicao", "Fornecedor de Aquisição", site.fornecedor_aquisicao)}
          ${campo("cad-forn-licenciamento", "Fornecedor de Licenciamento", site.fornecedor_licenciamento)}
          ${campo("cad-forn-construcao", "Fornecedor de Construção", site.fornecedor_construcao)}
          </div>
          <div style="margin-top:10px">
            <button type="button" class="btn primary" id="btn-salvar-cadastro">Salvar cadastro</button>
          </div>
        </div>
      </div>

      <div class="etapas-bloco accordion-section">
        <button type="button" class="accordion-toggle" aria-expanded="false" aria-controls="etapas-conteudo">
          <span>Etapas (previsto / real)</span>
          <span class="accordion-chevron" aria-hidden="true"></span>
        </button>
        <div class="accordion-content" id="etapas-conteudo" hidden>
          <div class="etapas">
            <div><strong>Etapa</strong><strong>Previsto</strong><strong>Real</strong></div>
            ${etapas
              .map((e) => {
                const metaEt = (etapasMeta || []).find((m) => m.chave === e.chave) || {};
                const soReal = !!(e.so_real || metaEt.so_real);
                const rotulos = e.rotulos || metaEt.rotulos || {};
                const planoTitulo = (txt, fallback) =>
                  rotuloCabPlano(txt) || fallback;
                const inputEtapa = (campo, valor, titulo) => {
                  const mostrado = isoParaBr(valor);
                  const tit = titulo || "Data no formato dd/mm/aaaa ou N/A";
                  return `<input type="text" class="etapa-input" data-chave="${esc(e.chave)}"
                    data-campo="${campo}" data-original="${esc(mostrado)}"
                    value="${esc(mostrado)}" maxlength="10" inputmode="text"
                    placeholder="00/00/0000" autocomplete="off" spellcheck="false"
                    title="${esc(tit)}" />`;
                };
                const previsto = soReal
                  ? `<span class="etapa-sem-previsto">—</span>`
                  : inputEtapa(
                      "planejado",
                      e.planejado,
                      planoTitulo(rotulos.planejado, "Previsto")
                    );
                let nomeHtml = htmlRotuloCab(e.nome || labelEtapa(e.chave));
                if (!soReal) {
                  const lp = linhasRotuloCab(rotulos.planejado);
                  const lr = linhasRotuloCab(rotulos.real);
                  const tarefaPartes = lp.length > 1 ? lp.slice(0, -1) : lp;
                  const stP = lp.length > 1 ? lp[lp.length - 1] : "Previsto";
                  const stR = lr.length > 1 ? lr[lr.length - 1] : "Real";
                  const tarefaHtml = htmlRotuloCab(
                    tarefaPartes.length
                      ? tarefaPartes
                      : e.nome || labelEtapa(e.chave)
                  );
                  nomeHtml = `<span>${tarefaHtml}</span><span class="etapa-par">${esc(stP)}</span><span class="etapa-par">${esc(stR)}</span>`;
                }
                return `<div><span class="etapa-nome">${nomeHtml}</span>${previsto}${inputEtapa("real", e.real, planoTitulo(rotulos.real, e.nome || "Real"))}</div>`;
              })
              .join("") || "<div>Sem etapas.</div>"}
          </div>
          <div class="etapas-acoes">
            <button type="button" class="btn primary hidden" id="btn-salvar-etapas">Salvar</button>
            <span class="status" id="etapas-status" role="status"></span>
          </div>
        </div>
      </div>

      <div class="obs-bloco accordion-section">
        <button type="button" class="accordion-toggle" aria-expanded="false" aria-controls="observacao-conteudo">
          <span>OBSERVAÇÃO ROLLOUT</span>
          <span class="accordion-chevron" aria-hidden="true"></span>
        </button>
        <div class="accordion-content" id="observacao-conteudo" hidden>
          <textarea class="obs-box" id="obs-site">${esc(site.observacao || "")}</textarea>
          <div style="margin-top:8px">
            <button type="button" class="btn primary" id="btn-salvar-obs">Salvar OBSERVAÇÃO ROLLOUT</button>
          </div>
        </div>
      </div>
    `;

    $$(".accordion-toggle", body).forEach((toggle) => {
      toggle.addEventListener("click", () => {
        const content = $("#" + toggle.getAttribute("aria-controls"), body);
        const aberto = toggle.getAttribute("aria-expanded") === "true";
        toggle.setAttribute("aria-expanded", String(!aberto));
        if (content) content.hidden = aberto;
      });
    });

    aplicarMascaraMoeda($("#cad-aluguel", body));

    const inputsEtapas = $$(".etapa-input", body);
    inputsEtapas.forEach((input) => aplicarMascaraData(input, { aceitarNa: true }));
    const btnSalvarEtapas = $("#btn-salvar-etapas", body);
    const statusEtapas = $("#etapas-status", body);
    const atualizarDirtyEtapas = () => {
      const alterados = inputsEtapas.filter(
        (input) => input.value !== input.dataset.original
      );
      inputsEtapas.forEach((input) =>
        input.classList.toggle(
          "alterado",
          input.value !== input.dataset.original
        )
      );
      btnSalvarEtapas.classList.toggle("hidden", alterados.length === 0);
      return alterados;
    };
    inputsEtapas.forEach((input) =>
      input.addEventListener("input", () => {
        if (statusEtapas) statusEtapas.textContent = "";
        atualizarDirtyEtapas();
      })
    );
    btnSalvarEtapas.addEventListener("click", async () => {
      if (!exigirGravacao("sites")) return;
      const alterados = atualizarDirtyEtapas();
      if (!alterados.length) return;
      const porChave = {};
      let invalido = null;
      alterados.forEach((input) => {
        const brutoEtapa = String(input.value || "").trim();
        const texto = textoDataDigitada(brutoEtapa, { aceitarNa: true });
        if (texto === null) {
          input.classList.add("invalido");
          if (!invalido) invalido = input;
          return;
        }
        input.classList.remove("invalido");
        const chave = input.dataset.chave;
        porChave[chave] = porChave[chave] || { chave };
        porChave[chave][input.dataset.campo] = texto;
      });
      if (invalido) {
        mostrarToast(MSG_DATA_OU_NA, "erro");
        invalido.focus();
        return;
      }
      btnSalvarEtapas.disabled = true;
      if (statusEtapas) statusEtapas.textContent = "Salvando…";
      try {
        const data = await api(`/api/sites/${site.id}/etapas`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ etapas: Object.values(porChave) }),
        });
        siteAberto = data.site;
        renderDrawer(siteAberto);
        if (viewAtiva === "sites") loadSites();
        if (viewAtiva === "visao-geral") loadVisaoGeral();
      } catch (err) {
        btnSalvarEtapas.disabled = false;
        if (statusEtapas) {
          statusEtapas.textContent = (err && err.message) || "Falha ao salvar.";
        }
      }
    });

    $("#btn-salvar-cadastro", body).addEventListener("click", async () => {
      if (!exigirGravacao("sites")) return;
      const aluguelEl = $("#cad-aluguel", body);
      const aluguelFmt = formatarMoedaBR(aluguelEl && aluguelEl.value);
      if (aluguelEl) aluguelEl.value = aluguelFmt;
      const payload = {
        projeto: $("#cad-projeto", body).value,
        uf: $("#cad-uf", body).value,
        municipio: $("#cad-municipio", body).value,
        lat: $("#cad-lat", body).value,
        long: $("#cad-long", body).value,
        regional: $("#cad-regional", body).value,
        id_tim: $("#cad-id-tim", body).value,
        end_id_tim: $("#cad-end-tim", body).value,
        oc: $("#cad-oc", body).value,
        altura_ev: $("#cad-altura", body).value,
        rf_azimute: $("#cad-rf-azimute", body).value,
        tx: $("#cad-tx", body).value,
        status_geral: $("#cad-status-geral", body).value,
        status_detalhado: $("#cad-status-detalhado", body).value,
        atendimento: $("#cad-atendimento", body).value,
        lote: $("#cad-lote", body).value,
        prioridade: $("#cad-prioridade", body).value,
        candidato_aprovado: $("#cad-candidato", body).value,
        valor_aluguel: aluguelFmt,
        status_licenciamento: $("#cad-status-lic", body).value,
        focal: $("#cad-focal", body).value,
        concessionaria_energia: $("#cad-concessionaria", body).value,
        numero_medidor: $("#cad-numero-medidor", body).value,
        fornecedor_aquisicao: $("#cad-forn-aquisicao", body).value,
        fornecedor_licenciamento: $("#cad-forn-licenciamento", body).value,
        fornecedor_construcao: $("#cad-forn-construcao", body).value,
      };
      if (!String(payload.projeto || "").trim()) {
        alert("Projeto é obrigatório.");
        return;
      }
      const data = await api(`/api/sites/${site.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      siteAberto = data.site;
      renderDrawer(siteAberto);
      if (viewAtiva === "sites") loadSites();
      if (viewAtiva === "visao-geral") loadVisaoGeral();
      alert("Cadastro salvo.");
    });

    $("#btn-salvar-obs", body).addEventListener("click", async () => {
      if (!exigirGravacao("sites")) return;
      const observacao = $("#obs-site", body).value;
      await api(`/api/sites/${site.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ observacao }),
      });
      if (viewAtiva === "sites") loadSites();
      alert("OBSERVAÇÃO ROLLOUT salva.");
    });
  }

  const ETAPA_NOMES = {
    acionamento_cliente: "Acionamento\ndo\nCliente",
    recebimento_sarf: "SARF\nRecebimento",
    acionamento_sar: "SAR\nAcionamento",
    recebimento_sar1: "SAR1\nRecebimento",
    recebimento_sar2: "SAR2\nRecebimento",
    qualificacao_tim: "Qualificação TIM",
    contrato: "Contrato\nLocador\nAssinado",
    sondagem: "Sondagem",
    executivo: "Projeto Executivo\nENVIO",
    executivo_tim: "Projeto Executivo\nAPROVAÇÃO",
    prot_urb: "Licenciamento\nUrbanístico\nPROTOCOLO",
    lic_urb: "Licenciamento\nUrbanístico",
    prot_amb: "Licenciamento\nAmbiental\nPROTOCOLO",
    lic_amb: "Licenciamento\nAmbiental",
    comar: "COMAR\nEmissão",
    cuos: "CUOS\nEmissão",
    rcu: "RCU",
    ntp: "NTP",
    ndd: "NDD",
    inicio_obra: "Início de obra",
    energia_provisoria: "Energia Provisória",
    energia_definitiva: "Energia Definitiva",
    rfi: "RFI",
    habite_se: "Habite-se",
  };
  function labelEtapa(chave) {
    return ETAPA_NOMES[chave] || chave;
  }

  function relStatus(msg) {
    const el = $("#rel-status");
    if (el) el.textContent = msg || "";
  }

  function escaparHtml(texto) {
    return String(texto == null ? "" : texto)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  /** INDEX + IDs no início: INDEX → END_ID Vortech → ID TIM → END_ID TIM. */
  function garantirIdsNoInicioVisao(colunas, linhas) {
    const ordemIds = ["index_site", "end_id_vortech", "id_tim", "end_id_tim"];
    const cols = Array.isArray(colunas) ? colunas.slice() : [];
    if (!cols.length) return { colunas: cols, linhas: Array.isArray(linhas) ? linhas : [] };

    const idxCad = [];
    cols.forEach((col, i) => {
      if (col && col.tipo === "cadastro") idxCad.push(i);
    });
    const porChave = {};
    idxCad.forEach((i) => {
      const k = cols[i] && cols[i].chave;
      if (k) porChave[k] = i;
    });
    const idxIds = ordemIds.map((k) => porChave[k]).filter((i) => i != null);
    if (idxIds.length < 2) return { colunas: cols, linhas: Array.isArray(linhas) ? linhas : [] };

    const setIds = new Set(idxIds);
    const resto = cols.map((_, i) => i).filter((i) => !setIds.has(i));
    const novaOrdem = [...idxIds, ...resto];
    const jaOk = novaOrdem.every((i, pos) => i === pos);
    if (jaOk) return { colunas: cols, linhas: Array.isArray(linhas) ? linhas : [] };

    const colsOrd = novaOrdem.map((i) => cols[i]);
    const linhasOrd = (Array.isArray(linhas) ? linhas : []).map((linha) => {
      const cel = Array.isArray(linha.celulas) ? linha.celulas : [];
      return {
        ...linha,
        celulas: novaOrdem.map((i) => (cel[i] != null ? cel[i] : "")),
      };
    });
    return { colunas: colsOrd, linhas: linhasOrd };
  }

  let visaoColunas = [];
  let visaoLinhas = [];
  let visaoFiltros = [];
  let visaoOrdem = null;
  let visaoGeradoEm = "";
  let visaoPainelAberto = null;
  let visaoProjetoSalvo = "";

  function normalizarFiltroVisao(valor) {
    return normalizarBuscaFiltro(valor);
  }

  function valorCelulaVisao(linha, idx) {
    const celulas = Array.isArray(linha && linha.celulas) ? linha.celulas : [];
    return String(celulas[idx] == null ? "" : celulas[idx]).trim();
  }

  function etapaDaLinhaVisao(linha, chave) {
    const etapa = {
      chave,
      real: "",
      planejado: "",
      so_real: false,
      envio_assinatura: ETAPAS_ENVIO_ASSINATURA.has(chave),
    };
    visaoColunas.forEach((col, idx) => {
      if (!col || col.tipo !== "etapa" || col.chave !== chave) return;
      const v = valorCelulaVisao(linha, idx);
      if (col.campo === "real") etapa.real = v;
      if (col.campo === "planejado") etapa.planejado = v;
      if (col.so_real) etapa.so_real = true;
      if (col.envio_assinatura || etapaEhEnvioAssinatura(col)) {
        etapa.envio_assinatura = true;
      }
    });
    return etapa;
  }

  function celulaEtapaAtrasadaVisao(linha, col, hoje) {
    const prevSolta = col ? chavePrevistoSolta(col.chave) : "";
    if (prevSolta) {
      const iReal = visaoColunas.indexOf(col);
      const iPrev = visaoColunas.findIndex((c) => c && c.chave === prevSolta);
      if (iReal < 0 || iPrev < 0) return false;
      if (valorCelulaVisao(linha, iReal)) return false;
      return dataCelulaVencida(valorCelulaVisao(linha, iPrev), hoje);
    }
    if (!col || col.tipo !== "etapa") return false;
    if (col.so_real || etapaEhEnvioAssinatura(col)) return false;
    return indicadorRollout(etapaDaLinhaVisao(linha, col.chave), hoje).classe === "atrasado";
  }

  function visaoProjetoAtual() {
    const sel = $("#visao-projeto");
    return sel ? String(sel.value || "") : "";
  }

  function visaoLinhasDoProjeto() {
    const proj = visaoProjetoAtual();
    if (!proj) return visaoLinhas;
    return visaoLinhas.filter((linha) => String(linha.projeto || "") === proj);
  }

  function celulaVisaoPreenchida(valor) {
    return String(valor == null ? "" : valor).trim() !== "";
  }

  function linhasVisaoAposFiltro() {
    const termo = termoPalavraChave("#visao-busca");
    const base = visaoLinhasDoProjeto();
    return base.filter((linha) => {
      const okCols = visaoColunas.every((_, idx) => {
        const selecionados = visaoFiltros[idx];
        return !(selecionados instanceof Set) || selecionados.has(valorCelulaVisao(linha, idx));
      });
      if (!okCols) return false;
      return celulasContemPalavra(
        termo,
        visaoColunas.map((_, idx) => valorCelulaVisao(linha, idx))
      );
    });
  }

  function contagensVisao(linhas) {
    const nCols = visaoColunas.length;
    const counts = Array(nCols).fill(0);
    for (const linha of linhas) {
      for (let idx = 0; idx < nCols; idx++) {
        if (celulaVisaoPreenchida(valorCelulaVisao(linha, idx))) counts[idx] += 1;
      }
    }
    return counts;
  }

  function htmlLinhaContagemVisao(colunas, contagens) {
    const cols = Array.isArray(colunas) ? colunas : [];
    const fimFixo = fimColunasIdentificacao(cols.map((col) => col && col.chave));
    return htmlLinhaContagem(
      cols.map((_, idx) => {
        const fixa = attrsGradeFixa(idx, fimFixo);
        return {
          n: Array.isArray(contagens) && contagens[idx] != null ? contagens[idx] : 0,
          classe: fixa.classe,
          attr: fixa.attr,
        };
      })
    );
  }

  function atualizarContagemVisao(linhas) {
    const counts = contagensVisao(linhas);
    $$("#tabela-visao-geral thead tr.visao-tr-contagem th").forEach((th, idx) => {
      th.textContent = String(counts[idx] || 0);
    });
  }

  const PROJETOS_OFICIAIS = ["ULTRA LOW COST", "B2C REMANEJAMENTO"];

  function aplicarProjetoVisaoSalvo() {
    const sel = $("#visao-projeto");
    if (!sel) return;
    const atual = visaoProjetoAtual() || visaoProjetoSalvo || "";
    sel.value = PROJETOS_OFICIAIS.includes(atual) || atual === "" ? atual : "";
    visaoProjetoSalvo = sel.value;
  }

  function valoresUnicosVisao(idx) {
    const valores = new Set(visaoLinhasDoProjeto().map((linha) => valorCelulaVisao(linha, idx)));
    return [...valores].sort((a, b) =>
      a.localeCompare(b, "pt-BR", { sensitivity: "base", numeric: true })
    );
  }

  function filtroVisaoAtivo(idx) {
    return visaoFiltros[idx] instanceof Set;
  }

  function fecharPaineisFiltroVisao() {
    visaoPainelAberto = null;
    $$("#tabela-visao-geral .visao-filtro-painel").forEach((painel) =>
      painel.classList.remove("aberto")
    );
    $$("#tabela-visao-geral .th-campo").forEach((th) =>
      th.classList.remove("painel-aberto")
    );
    $$("#tabela-visao-geral .visao-th-btn").forEach((btn) =>
      btn.setAttribute("aria-expanded", "false")
    );
  }

  function linhasCabEnergia(col) {
    const chave = String((col && col.chave) || "");
    let meio = "";
    if (chave === "energia_provisoria") meio = "Provisória";
    else if (chave === "energia_definitiva") meio = "Definitiva";
    else return null;
    const campo = String((col && col.campo) || "");
    const status = campo === "real" ? "Real" : "Previsto";
    return ["Energia", meio, status];
  }

  function gravarCabEnergia(colunas) {
    (colunas || []).forEach((col) => {
      const linhas = linhasCabEnergia(col);
      if (!linhas || !col) return;
      col.linhas = linhas;
    });
  }

  function quebrarCabEnergia(col, linhas) {
    const forcadas = linhasCabEnergia(col);
    return forcadas || linhas;
  }

  function linhasCabColuna(col) {
    if (!col) return [];
    const linhas =
      Array.isArray(col.linhas) && col.linhas.length
        ? linhasRotuloCab(col.linhas)
        : linhasRotuloCab(col.rotulo || col.grupo);
    return quebrarCabEnergia(col, linhas);
  }

  function montarCabecalhoVisao(colunas) {
    const fimFixo = fimColunasIdentificacao(colunas.map((col) => col && col.chave));
    const temCampo = colunas.some(
      (col) => col && !col.so_real && !col.cabecalho_simples
    );
    const rowspanSimples = temCampo ? 2 : 1;
    const grupos = [];
    colunas.forEach((col, idx) => {
      if (col && (col.so_real || col.cabecalho_simples)) {
        grupos.push({ tipo: "simples", col, idx });
        return;
      }
      const ultimo = grupos[grupos.length - 1];
      if (ultimo && ultimo.tipo === "grupo" && ultimo.grupo === col.grupo) {
        ultimo.span += 1;
      } else {
        grupos.push({ tipo: "grupo", grupo: col.grupo, span: 1 });
      }
    });
    const trGrupo = grupos
      .map((g) => {
        if (g.tipo === "simples") {
          const col = g.col;
          const idx = g.idx;
          const ativo = filtroVisaoAtivo(idx);
          const linhas = linhasCabColuna(col);
          const plano = rotuloCabPlano(linhas);
          const extra =
            (col.chave === "index_site" ? " th-index" : "") +
            (col.chave === "energia_provisoria" || col.chave === "energia_definitiva"
              ? " th-energia-3"
              : "");
          const fixa = attrsGradeFixa(idx, fimFixo);
          const ordemDir =
            visaoOrdem && visaoOrdem.chave === String(idx) ? visaoOrdem.dir : null;
          return `<th class="th-grupo th-campo th-simples${extra}${fixa.classe ? " " + fixa.classe : ""}${ativo ? " filtro-ativo" : ""}${ordemDir ? " ordem-ativa" : ""}"
            rowspan="${rowspanSimples}" data-coluna="${idx}"${fixa.attr ? " " + fixa.attr : ""} title="${escaparHtml(plano)}">
            ${htmlFiltroColuna({
              chave: String(idx),
              rotulo: plano,
              linhasRotulo: linhas,
              valores: valoresUnicosVisao(idx),
              selecionados: visaoFiltros[idx],
              classeBotao: "visao-th-btn",
              ordemDir,
            })}
          </th>`;
        }
        return `<th class="th-grupo" colspan="${g.span}">${escaparHtml(rotuloCabPlano(g.grupo))}</th>`;
      })
      .join("");
    const trCampo = colunas
      .map((col, idx) => {
        if (col && (col.so_real || col.cabecalho_simples)) return "";
        const ativo = filtroVisaoAtivo(idx);
        const valores = valoresUnicosVisao(idx);
        const linhas = linhasCabColuna(col);
        const plano = rotuloCabPlano(linhas);
        const grupoPlano = rotuloCabPlano(col.grupo);
        const fixa = attrsGradeFixa(idx, fimFixo);
        const ordemDir =
          visaoOrdem && visaoOrdem.chave === String(idx) ? visaoOrdem.dir : null;
        return `<th class="th-campo${fixa.classe ? " " + fixa.classe : ""}${ativo ? " filtro-ativo" : ""}${ordemDir ? " ordem-ativa" : ""}" data-coluna="${idx}"${fixa.attr ? " " + fixa.attr : ""}
          title="${escaparHtml(grupoPlano)} ${escaparHtml(plano)}">
          ${htmlFiltroColuna({
            chave: String(idx),
            rotulo: plano,
            linhasRotulo: linhas,
            valores,
            selecionados: visaoFiltros[idx],
            classeBotao: "visao-th-btn",
            ordemDir,
          })}
        </th>`;
      })
      .join("");
    const trContagem = htmlLinhaContagemVisao(colunas, contagensVisao(linhasVisaoAposFiltro()));
    return temCampo
      ? `${trContagem}<tr class="visao-tr-grupo">${trGrupo}</tr><tr class="visao-tr-campo">${trCampo}</tr>`
      : `${trContagem}<tr class="visao-tr-grupo">${trGrupo}</tr>`;
  }

  function renderLinhasVisao() {
    const tbody = $("#tabela-visao-geral tbody");
    const status = $("#visao-status");
    if (!tbody) return;
    const filtradas = linhasVisaoAposFiltro();
    const idxIndex = visaoColunas.findIndex((col) => col && col.chave === "index_site");
    const linhasFiltradas = visaoOrdem
      ? aplicarOrdemColuna(
          filtradas,
          visaoOrdem,
          (linha, chave) => valorCelulaVisao(linha, Number(chave))
        )
      : [...filtradas].sort((a, b) =>
          cmpIndexPadrao(
            a,
            b,
            (linha) => (idxIndex >= 0 ? valorCelulaVisao(linha, idxIndex) : ""),
            (linha) => linha && linha.projeto,
            (linha) => linha && linha.end_id_vortech
          )
        );
    if (!linhasFiltradas.length) {
      tbody.innerHTML = `<tr><td colspan="${Math.max(visaoColunas.length, 1)}">Nenhum site encontrado com os filtros atuais.</td></tr>`;
    } else {
      const hoje = hojeIsoLocal();
      const fimFixo = fimColunasIdentificacao(
        visaoColunas.map((col) => col && col.chave)
      );
      tbody.innerHTML = linhasFiltradas
        .map((linha, i) => {
          const celulas = Array.isArray(linha.celulas) ? linha.celulas : [];
          const tds = visaoColunas
            .map((col, idx) => {
              const bruto = celulas[idx] != null ? String(celulas[idx]) : "";
              const ehData = col.tipo === "etapa" || ehDataSolta(col.chave);
              const valor =
                col.chave === "observacao"
                  ? bruto.replace(/\s+/g, " ").trim()
                  : ehData
                    ? isoParaBr(bruto)
                    : bruto;
              const atrasada = celulaEtapaAtrasadaVisao(linha, col, hoje);
              const classes = [];
              const fixa = attrsGradeFixa(idx, fimFixo);
              if (fixa.classe) {
                fixa.classe.trim().split(/\s+/).forEach((nome) => classes.push(nome));
              }
              if (col.chave === "index_site") classes.push("td-index");
              else if (col.chave === "valor_aluguel") classes.push("td-moeda");
              else if (col.chave === "observacao") classes.push("td-obs");
              else if (ehData) classes.push("td-etapa");
              if (atrasada) classes.push("atrasado");
              const cls = classes.length ? ` class="${classes.join(" ")}"` : "";
              const title =
                atrasada
                  ? ` title="Atrasado — Real vazio e Previsto já passou"`
                  : col.chave === "observacao" && valor
                    ? ` title="${escaparHtml(bruto)}"`
                    : "";
              return `<td${cls}${fixa.attr ? " " + fixa.attr : ""}${title}>${escaparHtml(valor)}</td>`;
            })
            .join("");
          const idxStatusVisao = visaoColunas.findIndex((c) => c.chave === "status_geral");
          const stVisao =
            idxStatusVisao >= 0 && celulas[idxStatusVisao] != null
              ? String(celulas[idxStatusVisao]).trim().toUpperCase()
              : "";
          const cancelado = Number(linha.cancelado || 0) === 1 || stVisao.startsWith("CANCELAD");
          const classesTr = [i % 2 ? "zebra" : "", cancelado ? "linha-cancelado" : ""]
            .filter(Boolean)
            .join(" ");
          return `<tr class="${classesTr}" data-id="${linha.id}">${tds}</tr>`;
        })
        .join("");
    }
    const filtrando = visaoFiltros.some((filtro) => filtro instanceof Set);
    if (status) status.textContent = "";
    const btnLimpar = $("#btn-visao-limpar");
    const projetoVisao = visaoProjetoAtual();
    const buscaVisao = termoPalavraChave("#visao-busca");
    if (btnLimpar) {
      btnLimpar.disabled = !filtrando && !visaoOrdem && !projetoVisao && !buscaVisao;
    }
    atualizarContagemVisao(filtradas);
    aplicarLargurasVisao(filtradas);
  }

  function textoLarguraVisao(col, bruto) {
    const t = String(bruto == null ? "" : bruto).trim();
    if (!col || col.chave === "observacao") return t;
    if (col.tipo === "etapa" || ehDataSolta(col.chave)) {
      return isoParaBr(t);
    }
    return t;
  }

  function aplicarLargurasVisao(linhas) {
    const lista = linhas || [];
    aplicarLargurasGrade(
      $("#tabela-visao-geral"),
      visaoColunas,
      (idx) =>
        lista.map((linha) => textoLarguraVisao(visaoColunas[idx], valorCelulaVisao(linha, idx))),
      FONTE_CELULA_VISAO
    );
    agendarPosicaoColunasFixas();
  }

  function ligarFiltrosVisao() {
    ligarFiltrosColunas({
      raiz: $("#tabela-visao-geral"),
      fechar: fecharPaineisFiltroVisao,
      aoAbrir: (chave) => {
        visaoPainelAberto = Number(chave);
      },
      aplicar: (chave, selecao) => {
        const idx = Number(chave);
        visaoFiltros[idx] = selecao;
        fecharPaineisFiltroVisao();
        const thead = $("#tabela-visao-geral thead");
        thead.innerHTML = montarCabecalhoVisao(visaoColunas);
        ligarFiltrosVisao();
        renderLinhasVisao();
      },
      ordenar: (chave, dir) => {
        visaoOrdem = { chave, dir };
        fecharPaineisFiltroVisao();
        const thead = $("#tabela-visao-geral thead");
        thead.innerHTML = montarCabecalhoVisao(visaoColunas);
        ligarFiltrosVisao();
        renderLinhasVisao();
      },
    });
  }

  async function loadVisaoGeral() {
    const thead = $("#tabela-visao-geral thead");
    const tbody = $("#tabela-visao-geral tbody");
    const status = $("#visao-status");
    if (!thead || !tbody) return;
    if (status) status.textContent = "Carregando…";
    tbody.innerHTML = `<tr><td colspan="8">Carregando visão geral…</td></tr>`;
    try {
      const data = await api("/api/visao-geral");
      const ordenado = garantirIdsNoInicioVisao(data.colunas, data.linhas);
      const colunas = ordenado.colunas;
      const linhas = ordenado.linhas;
      gravarCabEnergia(colunas);
      visaoColunas = colunas;
      visaoLinhas = linhas.map((linha) => ({
        ...linha,
        celulas: (Array.isArray(linha.celulas) ? linha.celulas : []).map((c, idx) => {
          const col = colunas[idx];
          return col && col.tipo === "etapa" ? isoParaBr(c) : c;
        }),
      }));
      visaoLinhas.sort((a, b) =>
        cmpIndexPadrao(
          a,
          b,
          (linha) => {
            const idx = visaoColunas.findIndex((col) => col && col.chave === "index_site");
            return idx >= 0 ? valorCelulaVisao(linha, idx) : "";
          },
          (linha) => linha && linha.projeto,
          (linha) => linha && linha.end_id_vortech
        )
      );
      visaoGeradoEm = data.gerado_em || "";
      visaoFiltros = colunas.map((_, idx) =>
        visaoFiltros[idx] instanceof Set ? visaoFiltros[idx] : null
      );
      if (
        visaoOrdem &&
        (Number(visaoOrdem.chave) < 0 || Number(visaoOrdem.chave) >= colunas.length)
      ) {
        visaoOrdem = null;
      }
      aplicarProjetoVisaoSalvo();
      thead.innerHTML = montarCabecalhoVisao(colunas);
      ligarFiltrosVisao();
      renderLinhasVisao();
    } catch (err) {
      thead.innerHTML = "";
      tbody.innerHTML = `<tr><td colspan="8">${escaparHtml((err && err.message) || "Falha ao carregar.")}</td></tr>`;
      if (status) status.textContent = (err && err.message) || "Falha.";
    }
  }

  const selVisaoProjeto = $("#visao-projeto");
  if (selVisaoProjeto) {
    selVisaoProjeto.addEventListener("change", () => {
      visaoProjetoSalvo = visaoProjetoAtual();
      fecharPaineisFiltroVisao();
      const thead = $("#tabela-visao-geral thead");
      if (thead) thead.innerHTML = montarCabecalhoVisao(visaoColunas);
      ligarFiltrosVisao();
      renderLinhasVisao();
      salvarEstadoUi();
    });
  }
  const btnVisaoAtualizar = $("#btn-visao-atualizar");
  if (btnVisaoAtualizar) {
    btnVisaoAtualizar.addEventListener("click", () => loadVisaoGeral());
  }
  const btnVisaoLimpar = $("#btn-visao-limpar");
  if (btnVisaoLimpar) {
    btnVisaoLimpar.addEventListener("click", () => {
      visaoFiltros = visaoColunas.map(() => null);
      visaoOrdem = null;
      if (selVisaoProjeto) {
        selVisaoProjeto.value = "";
        visaoProjetoSalvo = "";
      }
      limparCampoBusca("#visao-busca");
      fecharPaineisFiltroVisao();
      const thead = $("#tabela-visao-geral thead");
      thead.innerHTML = montarCabecalhoVisao(visaoColunas);
      ligarFiltrosVisao();
      renderLinhasVisao();
      salvarEstadoUi();
    });
  }
  ligarPalavraChave("#visao-busca", () => renderLinhasVisao());
  document.addEventListener("click", () => {
    if (visaoPainelAberto != null) fecharPaineisFiltroVisao();
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && visaoPainelAberto != null) fecharPaineisFiltroVisao();
  });

  function formatosRelatorio() {
    const raiz = document.getElementById("rel-formatos");
    const marcado = (fmt) => !!(raiz && raiz.querySelector(`input[data-fmt="${fmt}"]:checked`));
    return {
      excel: marcado("excel"),
      pdf: marcado("pdf"),
      ppt: marcado("ppt"),
    };
  }

  function nomeDoAnexo(resposta, reserva) {
    const cd = resposta.headers.get("Content-Disposition") || "";
    const mStar = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(cd);
    if (mStar && mStar[1]) {
      try {
        return decodeURIComponent(mStar[1].trim().replace(/"/g, ""));
      } catch {
        /* ignore */
      }
    }
    const m = /filename\s*=\s*"?([^";]+)"?/i.exec(cd);
    if (m && m[1]) return m[1].trim();
    return reserva;
  }

  async function baixarUrlRelatorio(urlApi, reserva, mimeEsperado) {
    const resposta = await fetch(urlApi);
    const tipo = (resposta.headers.get("Content-Type") || "").toLowerCase();
    const okTipo =
      (mimeEsperado === "pdf" && tipo.includes("application/pdf")) ||
      (mimeEsperado === "ppt" &&
        (tipo.includes("presentation") || tipo.includes("officedocument"))) ||
      (mimeEsperado === "xlsx" &&
        (tipo.includes("spreadsheet") || tipo.includes("officedocument")));
    if (!resposta.ok || !okTipo) {
      let msg = "Não consegui gerar o arquivo.";
      if (resposta.status === 404) {
        msg =
          "Feche a janela preta do Vortech Sites e clique de novo no atalho da Área de Trabalho. Depois atualize a página (F5).";
      }
      try {
        const corpo = await resposta.json();
        if (corpo && corpo.erro) msg = corpo.erro;
      } catch {
        /* ignore */
      }
      throw new Error(msg);
    }
    const blob = await resposta.blob();
    let nome = nomeDoAnexo(resposta, reserva);
    const ext =
      mimeEsperado === "pdf" ? ".pdf" : mimeEsperado === "ppt" ? ".pptx" : ".xlsx";
    if (!nome.toLowerCase().endsWith(ext)) nome += ext;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = nome;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    return nome;
  }

  async function gerarFormatosEmSequencia(tarefas) {
    const baixados = [];
    for (let i = 0; i < tarefas.length; i += 1) {
      const nome = await tarefas[i]();
      baixados.push(nome);
      if (i < tarefas.length - 1) await new Promise((r) => setTimeout(r, 450));
    }
    return baixados;
  }

  function semanaIsoDownload() {
    const hoje = new Date();
    const utc = new Date(Date.UTC(hoje.getFullYear(), hoje.getMonth(), hoje.getDate()));
    const dia = utc.getUTCDay() || 7;
    utc.setUTCDate(utc.getUTCDate() + 4 - dia);
    const inicioAno = new Date(Date.UTC(utc.getUTCFullYear(), 0, 1));
    const nSemana = Math.ceil(((utc - inicioAno) / 86400000 + 1) / 7);
    return `W${String(nSemana).padStart(2, "0")}`;
  }

  async function baixarTabelaGeral() {
    if (!exigirGravacao("relatorios")) return;
    const { excel, pdf, ppt } = formatosRelatorio();
    if (!excel && !pdf && !ppt) {
      const mensagem = "Escolha um tipo de arquivo para geração de relatório";
      relStatus(mensagem);
      window.alert(mensagem);
      return;
    }
    const btn = $("#btn-rel-tabela-geral");
    relStatus("Gerando Tabela geral…");
    if (btn) btn.disabled = true;
    try {
      const base = "/api/relatorios/tabela-geral";
      const nomeBase = `VORTECH_SITES_Base_de_Dados_Completa_${semanaIsoDownload()}`;
      const tarefas = [];
      if (pdf) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=pdf`, `${nomeBase}.pdf`, "pdf")
        );
      }
      if (ppt) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=ppt`, `${nomeBase}.pptx`, "ppt")
        );
      }
      if (excel) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=excel`, `${nomeBase}.xlsx`, "xlsx")
        );
      }
      const nomes = await gerarFormatosEmSequencia(tarefas);
      relStatus(
        nomes.length > 1 ? `Baixados: ${nomes.join(" · ")}.` : `Baixado: ${nomes[0]}.`
      );
    } catch (err) {
      relStatus((err && err.message) || "Falha ao gerar Tabela geral.");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  const btnRelTabela = $("#btn-rel-tabela-geral");
  if (btnRelTabela) {
    btnRelTabela.addEventListener("click", () => baixarTabelaGeral());
  }


  async function baixarRelatorioTim() {
    if (!exigirGravacao("relatorios")) return;
    const { excel, pdf, ppt } = formatosRelatorio();
    if (!excel && !pdf && !ppt) {
      const mensagem = "Escolha um tipo de arquivo para geração de relatório";
      relStatus(mensagem);
      window.alert(mensagem);
      return;
    }
    const btn = $("#btn-rel-tim");
    relStatus("Gerando Relatório…");
    if (btn) btn.disabled = true;
    try {
      const base = "/api/relatorios/tim";
      const nomeBase = `VORTECH_SITES_Relatorio_TIM_${semanaIsoDownload()}`;
      const tarefas = [];
      if (pdf) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=pdf`, `${nomeBase}.pdf`, "pdf")
        );
      }
      if (ppt) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=ppt`, `${nomeBase}.pptx`, "ppt")
        );
      }
      if (excel) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=excel`, `${nomeBase}.xlsx`, "xlsx")
        );
      }
      const nomes = await gerarFormatosEmSequencia(tarefas);
      relStatus(
        nomes.length > 1 ? `Baixados: ${nomes.join(" · ")}.` : `Baixado: ${nomes[0]}.`
      );
    } catch (err) {
      relStatus((err && err.message) || "Falha ao gerar Relatório.");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  const btnRelTim = $("#btn-rel-tim");
  if (btnRelTim) {
    btnRelTim.addEventListener("click", () => baixarRelatorioTim());
  }


  async function baixarCronogramaObras() {
    if (!exigirGravacao("relatorios")) return;
    const { excel, pdf, ppt } = formatosRelatorio();
    if (!excel && !pdf && !ppt) {
      const mensagem = "Escolha um tipo de arquivo para geração de relatório";
      relStatus(mensagem);
      window.alert(mensagem);
      return;
    }
    const btn = $("#btn-rel-cronograma");
    relStatus("Gerando Cronograma de Obras…");
    if (btn) btn.disabled = true;
    try {
      const base = "/api/relatorios/cronograma-obras";
      const nomeBase = `VORTECH_SITES_Cronograma_de_Obras_${semanaIsoDownload()}`;
      const tarefas = [];
      if (pdf) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=pdf`, `${nomeBase}.pdf`, "pdf")
        );
      }
      if (ppt) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=ppt`, `${nomeBase}.pptx`, "ppt")
        );
      }
      if (excel) {
        tarefas.push(() =>
          baixarUrlRelatorio(`${base}?formato=excel`, `${nomeBase}.xlsx`, "xlsx")
        );
      }
      const nomes = await gerarFormatosEmSequencia(tarefas);
      relStatus(
        nomes.length > 1 ? `Baixados: ${nomes.join(" · ")}.` : `Baixado: ${nomes[0]}.`
      );
    } catch (err) {
      relStatus((err && err.message) || "Falha ao gerar o Cronograma de Obras.");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  const btnRelCronograma = $("#btn-rel-cronograma");
  if (btnRelCronograma) {
    btnRelCronograma.addEventListener("click", () => baixarCronogramaObras());
  }

  function fecharFormUsuario() {
    const form = $("#form-usuario");
    if (!form) return;
    const eraNovo = modoNovoUsuario;
    form.reset();
    $("#usuario-id").value = "";
    $("#usuario-ativo").checked = true;
    if ($("#usuario-senha")) {
      $("#usuario-senha").required = false;
      $("#usuario-senha").value = "";
    }
    const extra = $("#usuario-extra");
    if (extra) extra.classList.add("hidden");
    form.classList.add("hidden");
    if (eraNovo) limparQuadros();
  }

  function acessosNovoUsuario() {
    const menu = {};
    $$(".perm-leitura").forEach((el) => {
      const liberado = el.dataset.item !== "usuarios";
      menu[el.dataset.item] = { leitura: liberado, escrita: liberado };
    });
    return { clientes: ["TIM", "Claro"], menu };
  }

  function definirQuadros(acessos, travado) {
    const dados = acessos || { clientes: [], menu: {} };
    const clientes = Array.isArray(dados.clientes) ? dados.clientes : [];
    const tim = $("#perm-cliente-tim");
    const claro = $("#perm-cliente-claro");
    if (tim) {
      tim.checked = clientes.indexOf("TIM") >= 0;
      tim.disabled = !!travado;
    }
    if (claro) {
      claro.checked = clientes.indexOf("Claro") >= 0;
      claro.disabled = !!travado;
    }
    const menu = dados.menu || {};
    $$(".perm-leitura").forEach((el) => {
      const item = menu[el.dataset.item] || {};
      el.checked = !!item.leitura;
      el.disabled = !!travado;
    });
    $$(".perm-escrita").forEach((el) => {
      const item = menu[el.dataset.item] || {};
      el.checked = !!(item.escrita && item.leitura);
      el.disabled = !!travado;
    });
    sincronizarMarcasGerais();
  }

  function linhasPermGerais(classe) {
    return $$(classe).filter((el) => el.dataset.item !== "usuarios");
  }

  function sincronizarMarcasGerais() {
    [
      ["#perm-todas-leitura", ".perm-leitura"],
      ["#perm-todas-escrita", ".perm-escrita"],
    ].forEach(([id, classe]) => {
      const geral = $(id);
      if (!geral) return;
      const itens = linhasPermGerais(classe);
      geral.disabled = !itens.length || itens.some((el) => el.disabled);
      geral.indeterminate = false;
      geral.checked = itens.length > 0 && itens.every((el) => el.checked);
    });
  }

  function lerQuadros() {
    const clientes = [];
    if ($("#perm-cliente-tim") && $("#perm-cliente-tim").checked) clientes.push("TIM");
    if ($("#perm-cliente-claro") && $("#perm-cliente-claro").checked) clientes.push("Claro");
    const menu = {};
    $$(".perm-leitura").forEach((el) => {
      const escrita = $(`.perm-escrita[data-item="${el.dataset.item}"]`);
      let leitura = !!el.checked;
      let podeEscrever = !!(escrita && escrita.checked);
      if (podeEscrever) leitura = true;
      if (!leitura) podeEscrever = false;
      menu[el.dataset.item] = { leitura, escrita: podeEscrever };
    });
    return { clientes, menu };
  }

  function limparQuadros() {
    permAlvoId = null;
    modoNovoUsuario = false;
    definirQuadros({ clientes: [], menu: {} }, true);
    const alvo = $("#perm-alvo");
    if (alvo) {
      alvo.textContent = "Marque a bolinha para ver e alterar essa pessoa.";
      alvo.classList.remove("perm-alvo-ativo");
    }
    const btn = $("#btn-salvar-permissoes");
    if (btn) btn.disabled = true;
    marcarLinhaUsuario(usuarioMarcadoId);
  }

  function marcarLinhaUsuario(id) {
    $$("#tabela-usuarios tbody tr").forEach((tr) => {
      tr.classList.toggle("linha-perm", Number(tr.dataset.id) === Number(id));
    });
  }

  function ehContaPrincipal(usuario) {
    return String((usuario && usuario.login) || "").toLowerCase() === "adm";
  }

  function idUsuarioLogado() {
    const secao = $("#view-usuarios");
    return Number((secao && secao.dataset.usuarioId) || 0);
  }

  function podeDeletarUsuario(usuario) {
    if (!usuario || ehContaPrincipal(usuario)) return false;
    return Number(usuario.id) !== idUsuarioLogado();
  }

  function selecionarPermissoes(usuario) {
    modoNovoUsuario = false;
    permAlvoId = usuario.id;
    const travado = ehContaPrincipal(usuario);
    definirQuadros(usuario.acessos, travado);
    const alvo = $("#perm-alvo");
    if (alvo) {
      alvo.classList.add("perm-alvo-ativo");
      alvo.textContent = travado
        ? `${usuario.nome}. Esta conta sempre enxerga os dois clientes e todas as abas. Nome, e-mail, status e senha podem ser salvos.`
        : `${usuario.nome}. Altere os dados ou as marcas e clique em Salvar.`;
    }
    const btn = $("#btn-salvar-permissoes");
    if (btn) btn.disabled = false;
    usuarioMarcadoId = usuario.id;
    marcarLinhaUsuario(usuario.id);
    atualizarMenuUsuario(true);
  }

  function ligarQuadrosPerm() {
    $$(".perm-escrita").forEach((el) => {
      el.addEventListener("change", () => {
        if (el.checked) {
          const leitura = $(`.perm-leitura[data-item="${el.dataset.item}"]`);
          if (leitura) leitura.checked = true;
        }
        sincronizarMarcasGerais();
      });
    });
    $$(".perm-leitura").forEach((el) => {
      el.addEventListener("change", () => {
        if (!el.checked) {
          const escrita = $(`.perm-escrita[data-item="${el.dataset.item}"]`);
          if (escrita) escrita.checked = false;
        }
        sincronizarMarcasGerais();
      });
    });
    const todasLeitura = $("#perm-todas-leitura");
    if (todasLeitura) {
      todasLeitura.addEventListener("change", () => {
        const marcar = todasLeitura.checked;
        linhasPermGerais(".perm-leitura").forEach((el) => {
          if (el.disabled) return;
          el.checked = marcar;
          if (!marcar) {
            const escrita = $(`.perm-escrita[data-item="${el.dataset.item}"]`);
            if (escrita && !escrita.disabled) escrita.checked = false;
          }
        });
        sincronizarMarcasGerais();
      });
    }
    const todasEscrita = $("#perm-todas-escrita");
    if (todasEscrita) {
      todasEscrita.addEventListener("change", () => {
        const marcar = todasEscrita.checked;
        linhasPermGerais(".perm-escrita").forEach((el) => {
          if (el.disabled) return;
          el.checked = marcar;
          if (marcar) {
            const leitura = $(`.perm-leitura[data-item="${el.dataset.item}"]`);
            if (leitura && !leitura.disabled) leitura.checked = true;
          }
        });
        sincronizarMarcasGerais();
      });
    }
  }
  ligarQuadrosPerm();

  function abrirNovoUsuario() {
    const form = $("#form-usuario");
    if (!form) return;
    form.reset();
    $("#usuario-id").value = "";
    $("#usuario-ativo").checked = true;
    if ($("#usuario-senha")) {
      $("#usuario-senha").value = "";
      $("#usuario-senha").required = false;
    }
    const extra = $("#usuario-extra");
    if (extra) extra.classList.add("hidden");
    form.classList.remove("hidden");
    modoNovoUsuario = true;
    permAlvoId = null;
    definirQuadros(acessosNovoUsuario(), false);
    const alvo = $("#perm-alvo");
    if (alvo) {
      alvo.classList.add("perm-alvo-ativo");
      alvo.textContent = "Marque os clientes e as abas antes de salvar o usuário novo.";
    }
    const btn = $("#btn-salvar-permissoes");
    if (btn) btn.disabled = false;
    usuarioMarcadoId = null;
    marcarLinhaUsuario(null);
    atualizarMenuUsuario(false);
    if ($("#usuario-nome")) $("#usuario-nome").focus();
  }

  function marcarPessoa(usuario) {
    if (!usuario) return;
    selecionarPermissoes(usuario);
    abrirFormUsuario(usuario, false);
  }

  function abrirFormUsuario(usuario, focar) {
    const form = $("#form-usuario");
    if (!form || !usuario) return;
    if (modoNovoUsuario && !permAlvoId) limparQuadros();
    modoNovoUsuario = false;
    $("#usuario-id").value = usuario.id;
    $("#usuario-nome").value = usuario.nome || "";
    $("#usuario-login").value = usuario.login || "";
    $("#usuario-email").value = usuario.email || "";
    if ($("#usuario-senha")) {
      $("#usuario-senha").value = "";
      $("#usuario-senha").required = false;
    }
    $("#usuario-ativo").checked = !!usuario.ativo;
    const dica = $("#usuario-senha-dica");
    if (dica) dica.textContent = "(deixe vazia para manter)";
    const extra = $("#usuario-extra");
    if (extra) extra.classList.remove("hidden");
    form.classList.remove("hidden");
    if (focar !== false && $("#usuario-nome")) $("#usuario-nome").focus();
  }

  function textosUsuario(u) {
    return [u.nome, u.login, u.email || "—", u.ativo ? "ATIVO" : "INATIVO"];
  }

  function renderTabelaUsuarios() {
    const tbody = $("#tabela-usuarios tbody");
    if (!tbody) return;
    const status = $("#usuarios-status");
    const termo = termoPalavraChave("#usuarios-busca");
    const usuarios = usuariosLista.filter((u) => celulasContemPalavra(termo, textosUsuario(u)));
    const marcadoVisivel = usuarios.some((u) => Number(u.id) === Number(usuarioMarcadoId));
    tbody.innerHTML = usuarios.length
      ? usuarios
          .map((u) => {
            const marcado = Number(usuarioMarcadoId) === Number(u.id);
            return `<tr data-id="${u.id}" class="${marcado ? "linha-perm" : ""}">
              <td class="grade-fixa" data-fixa="0">${esc(u.nome)}</td>
              <td class="grade-fixa grade-fixa-ultima" data-fixa="1"><strong>${esc(u.login)}</strong></td>
              <td>${esc(u.email || "—")}</td>
              <td>
                <span class="usuario-status-linha">
                  <span class="badge ${u.ativo ? "ok" : "pendente"}">${u.ativo ? "ATIVO" : "INATIVO"}</span>
                  <label class="usuario-bolinha">
                    <input type="radio" class="usuario-bolinha-input" name="usuario-marcado" value="${u.id}"
                      aria-label="Marcar ${esc(u.nome)}" ${marcado ? "checked" : ""} />
                  </label>
                </span>
              </td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="4">${
          usuariosLista.length
            ? "Nenhum usuário encontrado com essa palavra."
            : "Nenhum usuário cadastrado."
        }</td></tr>`;
    if (status && !status.dataset.aviso) {
      status.textContent = termo
        ? `${usuarios.length} de ${usuariosLista.length} usuário(s)`
        : `${usuariosLista.length} usuário(s)`;
    }
    const btnLimpar = $("#btn-usuarios-limpar");
    if (btnLimpar) btnLimpar.disabled = !termo;
    atualizarMenuUsuario(marcadoVisivel);
    agendarPosicaoColunasFixas();
  }

  function atualizarMenuUsuario(marcadoVisivel) {
    const usuario = marcadoVisivel ? usuarioDaLista(usuarioMarcadoId) : null;
    const tem = !!usuario;
    const enviar = $("#btn-usuario-enviar");
    const deletar = $("#btn-usuario-deletar");
    if (enviar) {
      enviar.disabled = !tem;
      enviar.title = tem
        ? ehContaPrincipal(usuario)
          ? "Enviar credenciais atuais sem alterar a senha"
          : "Enviar logon e senha provisória"
        : "Marque a bolinha de um usuário";
    }
    if (deletar) {
      const pode = tem && podeDeletarUsuario(usuario);
      deletar.disabled = !pode;
      deletar.title = !tem
        ? "Marque a bolinha de um usuário"
        : pode
          ? `Deletar ${usuario.nome}`
          : "Esta conta não pode ser deletada";
    }
  }

  function usuarioDaLista(id) {
    return usuariosLista.find((u) => Number(u.id) === Number(id));
  }

  async function enviarAcessoUsuario(usuario, btn) {
    const status = $("#usuarios-status");
    if (!usuario) return;
    if (!usuario.email) {
      const mensagem = "Cadastre um e-mail válido para este usuário antes de enviar.";
      if (status) status.textContent = mensagem;
      mostrarToast(mensagem, "erro");
      return;
    }
    if (btn) btn.disabled = true;
    if (status) status.textContent = "Enviando e-mail de acesso…";
    try {
      await api(`/api/usuarios/${usuario.id}/enviar-acesso`, { method: "POST" });
      if (status) status.textContent = "E-mail enviado";
      mostrarToast("E-mail enviado");
    } catch (err) {
      const mensagem = err.message || "Não foi possível enviar o e-mail.";
      if (status) status.textContent = mensagem;
      mostrarToast(mensagem, "erro");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function deletarUsuario(usuario, btn) {
    const status = $("#usuarios-status");
    if (!usuario || !podeDeletarUsuario(usuario)) return;
    if (btn) btn.disabled = true;
    const sim = await perguntarSimNao(`Deletar o usuário ${usuario.nome}?`);
    if (!sim) {
      if (btn) btn.disabled = false;
      return;
    }
    if (status) status.textContent = "Deletando…";
    try {
      await api(`/api/usuarios/${usuario.id}`, { method: "DELETE" });
      const formAberto = $("#usuario-id") && String($("#usuario-id").value) === String(usuario.id);
      if (formAberto) fecharFormUsuario();
      if (Number(permAlvoId) === Number(usuario.id)) limparQuadros();
      if (Number(usuarioMarcadoId) === Number(usuario.id)) usuarioMarcadoId = null;
      await loadUsuarios();
      if (status) {
        status.dataset.aviso = "1";
        status.textContent = "Usuário deletado.";
        window.setTimeout(() => {
          delete status.dataset.aviso;
          renderTabelaUsuarios();
        }, 2500);
      }
      mostrarToast("Usuário deletado.");
    } catch (err) {
      const mensagem = err.message || "Não foi possível deletar o usuário.";
      if (status) status.textContent = mensagem;
      mostrarToast(mensagem, "erro");
      if (btn) btn.disabled = false;
    }
  }

  function usuarioMarcado() {
    return usuarioDaLista(usuarioMarcadoId);
  }

  const tabelaUsuarios = $("#tabela-usuarios");
  if (tabelaUsuarios) {
    tabelaUsuarios.addEventListener("change", (ev) => {
      const radio = ev.target.closest(".usuario-bolinha-input");
      if (!radio || !tabelaUsuarios.contains(radio)) return;
      const usuario = usuarioDaLista(radio.value);
      if (usuario) marcarPessoa(usuario);
    });
  }
  const btnUsuarioEnviar = $("#btn-usuario-enviar");
  if (btnUsuarioEnviar) {
    btnUsuarioEnviar.addEventListener("click", () => {
      enviarAcessoUsuario(usuarioMarcado(), btnUsuarioEnviar);
    });
  }
  const btnUsuarioDeletar = $("#btn-usuario-deletar");
  if (btnUsuarioDeletar) {
    btnUsuarioDeletar.addEventListener("click", () => {
      deletarUsuario(usuarioMarcado(), btnUsuarioDeletar);
    });
  }

  async function loadUsuarios() {
    const tbody = $("#tabela-usuarios tbody");
    if (!tbody) return;
    const status = $("#usuarios-status");
    if (status) status.textContent = "Carregando…";
    try {
      const data = await api("/api/usuarios");
      usuariosLista = data.usuarios || [];
      renderTabelaUsuarios();
    } catch (err) {
      if (status) status.textContent = err.message || "Falha ao carregar usuários.";
    }
  }

  const formUsuario = $("#form-usuario");
  if (formUsuario) {
    $("#btn-novo-usuario").addEventListener("click", () => abrirNovoUsuario());
    const btnUsuariosLimpar = $("#btn-usuarios-limpar");
    if (btnUsuariosLimpar) {
      btnUsuariosLimpar.addEventListener("click", () => {
        limparCampoBusca("#usuarios-busca");
        renderTabelaUsuarios();
        salvarEstadoUi();
      });
    }
    ligarPalavraChave("#usuarios-busca", () => renderTabelaUsuarios());
    const btnCancelarUsuario = $("#btn-cancelar-usuario");
    if (btnCancelarUsuario) btnCancelarUsuario.addEventListener("click", fecharFormUsuario);
    const btnSalvarPerm = $("#btn-salvar-permissoes");
    if (btnSalvarPerm) {
      btnSalvarPerm.addEventListener("click", () => {
        if (!modoNovoUsuario && !permAlvoId && !$("#usuario-id").value) return;
        formUsuario.requestSubmit();
      });
    }
    formUsuario.addEventListener("submit", async (event) => {
      event.preventDefault();
      const id = $("#usuario-id").value;
      const pessoa = id ? usuarioDaLista(id) : null;
      const payload = {
        nome: $("#usuario-nome").value.trim(),
        login: $("#usuario-login").value.trim(),
        email: $("#usuario-email").value.trim(),
        ativo: $("#usuario-ativo").checked,
      };
      const senha = ($("#usuario-senha") && $("#usuario-senha").value) || "";
      if (id) {
        if (senha) payload.senha = senha;
        if (!pessoa || !ehContaPrincipal(pessoa)) payload.acessos = lerQuadros();
      } else {
        payload.senha = senha || `${payload.login}@123`;
        payload.acessos = lerQuadros();
      }
      if (btnSalvarPerm) btnSalvarPerm.disabled = true;
      try {
        const data = await api(id ? `/api/usuarios/${id}` : "/api/usuarios", {
          method: id ? "PATCH" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        modoNovoUsuario = false;
        const salvoId = id || (data.usuario && data.usuario.id);
        await loadUsuarios();
        const atual = usuarioDaLista(salvoId);
        if (atual) marcarPessoa(atual);
        $("#usuarios-status").textContent = id ? "Usuário atualizado." : "Usuário criado.";
        mostrarToast(id ? "Usuário atualizado." : "Usuário criado.");
      } catch (err) {
        $("#usuarios-status").textContent = err.message || "Não foi possível salvar.";
        mostrarToast(err.message || "Não foi possível salvar.", "erro");
        if (!id && /senha/i.test(err.message || "")) {
          const extra = $("#usuario-extra");
          if (extra) extra.classList.remove("hidden");
        }
        if (btnSalvarPerm) btnSalvarPerm.disabled = false;
      }
    });
  }

  const isMacUI = /Mac|iPhone|iPad|iPod/i.test(navigator.platform || "");
  const atalhoColar = isMacUI ? "Cmd+V" : "Ctrl+V";
  document.querySelectorAll(".atalho-colar").forEach((el) => {
    el.textContent = atalhoColar;
  });

  function ehXlsxArquivo(f) {
    if (!f) return false;
    const nome = String(f.name || "").toLowerCase();
    if (nome.endsWith(".xlsx")) return true;
    const tipo = String(f.type || "").toLowerCase();
    return (
      tipo.includes("spreadsheetml") ||
      tipo === "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    );
  }

  function arquivoXlsxDoClipboard(evento) {
    const dt = evento.clipboardData;
    if (!dt) return null;
    if (dt.files && dt.files.length) {
      for (const f of dt.files) {
        if (ehXlsxArquivo(f)) return f;
      }
    }
    const items = dt.items;
    if (!items) return null;
    for (const item of items) {
      if (item.kind !== "file") continue;
      const arq = item.getAsFile();
      if (ehXlsxArquivo(arq)) return arq;
    }
    return null;
  }

  function arquivoXlsxDoDrop(evento) {
    const files = evento.dataTransfer && evento.dataTransfer.files;
    if (!files || !files.length) return null;
    for (const f of files) {
      if (ehXlsxArquivo(f)) return f;
    }
    return null;
  }

  async function enviarImportacao(arquivo, { modo } = {}) {
    if (!exigirGravacao("importar")) return;
    const msg = $("#import-msg");
    const nomeEl = $("#import-arquivo-nome");
    if (!arquivo) {
      msg.classList.remove("hidden", "ok");
      msg.classList.add("erro");
      msg.textContent = "Selecione um arquivo .xlsx.";
      return;
    }
    if (!ehXlsxArquivo(arquivo)) {
      msg.classList.remove("hidden", "ok");
      msg.classList.add("erro");
      msg.textContent = "Use um arquivo .xlsx (Tabela geral).";
      return;
    }
    msg.classList.remove("hidden", "ok", "erro");
    msg.textContent = "Importando…";
    if (nomeEl) {
      nomeEl.textContent = arquivo.name || "planilha.xlsx";
      nomeEl.classList.remove("hidden");
    }
    const fd = new FormData();
    fd.append("arquivo", arquivo, arquivo.name || "planilha.xlsx");
    if (modo) fd.append("modo", modo);
    try {
      const res = await fetch("/api/importar", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.erro || "Falha");
      let texto = "";
      if (data.modo === "tabela_geral") {
        const parts = [];
        if (data.atualizados) parts.push(`${data.atualizados} atualizado(s)`);
        if (data.criados) parts.push(`${data.criados} novo(s)`);
        texto =
          parts.length > 0
            ? `Tabela geral: ${parts.join(" · ")} — ${data.arquivo}`
            : `Tabela geral: nenhum site na planilha (${data.arquivo}).`;
      } else {
        texto = `Cronograma TIM: ${data.total} site(s) — ${data.arquivo}`;
      }
      msg.textContent = texto;
      msg.classList.add("ok");
      loadPainel();
      if (typeof loadVisaoGeral === "function") {
        const vg = document.getElementById("view-visao-geral");
        if (vg && !vg.classList.contains("hidden")) loadVisaoGeral();
      }
    } catch (err) {
      msg.textContent = err.message || "Falha ao importar.";
      msg.classList.add("erro");
    }
  }

  (function bindImportar() {
    const zone = $("#import-dropzone");
    const input = $("#import-arquivo");
    const btnEscolher = $("#import-escolher");
    const inputLegado = $("#import-arquivo-legado");
    if (!zone || !input) return;

    btnEscolher?.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      input.click();
    });
    zone.addEventListener("click", (e) => {
      if (e.target.closest("#import-escolher") || e.target === input) return;
      zone.focus();
    });
    zone.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        zone.focus();
      }
    });
    input.addEventListener("change", () => {
      const f = input.files && input.files[0];
      if (f) enviarImportacao(f, { modo: "tabela_geral" }).finally(() => {
        input.value = "";
      });
    });
    ["dragenter", "dragover"].forEach((nome) => {
      zone.addEventListener(nome, (ev) => {
        ev.preventDefault();
        zone.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((nome) => {
      zone.addEventListener(nome, (ev) => {
        ev.preventDefault();
        if (nome === "dragleave") zone.classList.remove("dragover");
      });
    });
    zone.addEventListener("drop", (ev) => {
      ev.preventDefault();
      zone.classList.remove("dragover");
      const arq = arquivoXlsxDoDrop(ev);
      if (arq) enviarImportacao(arq, { modo: "tabela_geral" });
      else {
        const msg = $("#import-msg");
        msg.classList.remove("hidden", "ok");
        msg.classList.add("erro");
        msg.textContent = "Solte um arquivo .xlsx da Tabela geral.";
      }
    });
    zone.addEventListener("paste", (ev) => {
      const arq = arquivoXlsxDoClipboard(ev);
      if (!arq) return;
      ev.preventDefault();
      enviarImportacao(arq, { modo: "tabela_geral" });
    });
    document.addEventListener("paste", (ev) => {
      const view = document.getElementById("view-importar");
      if (!view || view.classList.contains("hidden")) return;
      if (ev.target && ev.target.closest && ev.target.closest("input, textarea, [contenteditable]")) {
        return;
      }
      const arq = arquivoXlsxDoClipboard(ev);
      if (!arq) return;
      ev.preventDefault();
      enviarImportacao(arq, { modo: "tabela_geral" });
    });
    inputLegado?.addEventListener("change", () => {
      const f = inputLegado.files && inputLegado.files[0];
      if (f) {
        enviarImportacao(f, { modo: "cronograma_tim" }).finally(() => {
          inputLegado.value = "";
        });
      }
    });
  })();

  const FIN_COLS = [
    { key: "index_site", label: "INDEX" },
    { key: "end_id_vortech", label: "END_ID Vortech" },
    { key: "end_id_tim", label: "END_ID TIM" },
    { key: "projeto", label: "Projeto" },
    { key: "uf", label: "UF" },
    { key: "municipio", label: "Município" },
    { key: "status_geral", label: "Status Geral" },
  ];
  const FIN_LISTAS_PADRAO = {
    periodicidade_locacao: ["Mensal", "Trimestral", "Anual"],
    forma_pagamento: [
      "PIX",
      "Transferência (TED)",
      "Depósito em conta",
      "Boleto",
      "Cheque",
      "Dinheiro",
      "Outro",
    ],
    pix_tipo: ["CPF/CNPJ", "Celular", "E-mail", "Aleatória"],
    tipo_conta: ["Corrente", "Poupança"],
    bancos: [
      "001 — Banco do Brasil",
      "004 — Banco do Nordeste",
      "021 — Banestes",
      "033 — Santander",
      "041 — Banrisul",
      "047 — Banese",
      "070 — BRB",
      "077 — Inter",
      "085 — Ailos",
      "104 — Caixa Econômica Federal",
      "121 — Agibank",
      "133 — Cresol",
      "197 — Stone",
      "208 — BTG Pactual",
      "212 — Original",
      "237 — Bradesco",
      "260 — Nubank",
      "290 — PagSeguro",
      "318 — BMG",
      "336 — C6 Bank",
      "341 — Itaú Unibanco",
      "380 — PicPay",
      "389 — Mercantil do Brasil",
      "422 — Safra",
      "623 — Banco Pan",
      "637 — Sofisa",
      "655 — BV",
      "745 — Citibank",
      "748 — Sicredi",
      "756 — Sicoob",
    ].map((rotulo) => ({ valor: rotulo, rotulo })),
    indice_reajuste: [
      "IGP-M",
      "IPCA",
      "INPC",
      "IGP-DI",
      "IPC-FIPE",
      "Percentual fixo ao ano",
      "Sem reajuste",
      "Outro",
    ],
    reajuste_periodicidade: ["Anual", "Semestral", "Trimestral"],
    operadoras_entrante: ["Vivo", "Claro", "TIM", "Algar", "Brisanet", "Outra"],
    status_entrante: ["Proposta", "Contrato", "Ativo", "Encerrado"],
    status_pagamento: ["Pendente", "Pago"],
    status_cliente_fat: ["Pendente", "Faturado", "Pago"],
    meses: [
      { valor: 1, rotulo: "Janeiro" },
      { valor: 2, rotulo: "Fevereiro" },
      { valor: 3, rotulo: "Março" },
      { valor: 4, rotulo: "Abril" },
      { valor: 5, rotulo: "Maio" },
      { valor: 6, rotulo: "Junho" },
      { valor: 7, rotulo: "Julho" },
      { valor: 8, rotulo: "Agosto" },
      { valor: 9, rotulo: "Setembro" },
      { valor: 10, rotulo: "Outubro" },
      { valor: 11, rotulo: "Novembro" },
      { valor: 12, rotulo: "Dezembro" },
    ],
    dias_vencimento: Array.from({ length: 31 }, (_, i) => i + 1),
  };

  function finListas() {
    return (finDados && finDados.listas) || FIN_LISTAS_PADRAO;
  }

  function mesesEntreFin(isoIni, isoFim) {
    const a = dataParaIso(isoIni);
    const b = dataParaIso(isoFim);
    if (!a || !b) return "";
    const [y1, m1, d1] = a.split("-").map(Number);
    const [y2, m2, d2] = b.split("-").map(Number);
    const t1 = Date.UTC(y1, m1 - 1, d1);
    const t2 = Date.UTC(y2, m2 - 1, d2);
    if (t2 < t1) return "";
    const dias = Math.round((t2 - t1) / 86400000);
    return String(Math.max(0, Math.round(dias / 30.4375)));
  }

  function htmlFinSelect(id, opcoes, valor, vazio) {
    const atual = valor == null || valor === "" ? "" : String(valor);
    const opts = [`<option value="">${esc(vazio == null ? "—" : vazio)}</option>`];
    (opcoes || []).forEach((op) => {
      const val = op && typeof op === "object" ? String(op.valor) : String(op);
      const rot = op && typeof op === "object" ? String(op.rotulo) : String(op);
      opts.push(
        `<option value="${esc(val)}"${atual === val ? " selected" : ""}>${esc(rot)}</option>`
      );
    });
    return `<select id="${id}">${opts.join("")}</select>`;
  }

  function htmlFinCampo(id, label, controle, extraClass) {
    return `<label class="cad-field${extraClass ? ` ${extraClass}` : ""}"><span>${esc(label)}</span>${controle}</label>`;
  }

  function htmlFinAuto(id, valor) {
    return `<input type="text" id="${id}" class="fin-auto-input" value="${esc(
      valor == null || valor === "" ? "—" : valor
    )}" readonly tabindex="-1" />`;
  }

  function htmlFinDiaHist(idSelect, valor, tipo, rotuloBtn, extraAttr) {
    const listas = finListas();
    return `<div class="fin-dia-hist fin-span-2">
      ${htmlFinCampo(idSelect, "Dia do pagamento", htmlFinSelect(idSelect, listas.dias_vencimento, valor))}
      <button type="button" class="btn primary fin-btn-hist" data-tipo="${esc(tipo)}" ${extraAttr || ""}>${esc(rotuloBtn)}</button>
    </div>`;
  }

  function valorSelectBanco(salvo, listas) {
    const s = String(salvo || "").trim();
    const bancos = (listas && listas.bancos) || [];
    if (!s) return "";
    const hit = bancos.find((b) => {
      const v = b && typeof b === "object" ? String(b.valor) : String(b);
      return v === s;
    });
    return hit ? s : "Outros";
  }

  function htmlFinBanco(id, salvo, listas) {
    const sel = valorSelectBanco(salvo, listas);
    const outro = sel === "Outros" && String(salvo || "").trim() !== "Outros" ? String(salvo || "").trim() : "";
    const opcoes = ((listas && listas.bancos) || []).concat([{ valor: "Outros", rotulo: "Outros" }]);
    return `${htmlFinCampo(id, "Banco", htmlFinSelect(id, opcoes, sel))}
      <label class="cad-field${sel === "Outros" ? "" : " hidden"}" id="${id}-outro-wrap">
        <span>Qual banco?</span>
        ${htmlFinInput(id + "-outro", outro, 'placeholder="Nome do banco"')}
      </label>`;
  }

  function coletarBanco(raiz, id) {
    const sel = $(`#${id}`, raiz);
    const v = sel ? String(sel.value || "").trim() : "";
    if (v === "Outros") {
      const outro = String(($(`#${id}-outro`, raiz) || {}).value || "").trim();
      if (!outro) throw new Error("Informe o nome do banco em Qual banco?");
      return outro;
    }
    return v;
  }

  function finToggleBanco(raiz, id) {
    const sel = $(`#${id}`, raiz);
    const wrap = $(`#${id}-outro-wrap`, raiz);
    if (wrap) wrap.classList.toggle("hidden", !sel || sel.value !== "Outros");
  }

  function adicionarMesesIso(iso, meses) {
    const s = dataParaIso(iso);
    if (!s) return "";
    const n = Number(meses);
    if (!Number.isFinite(n)) return "";
    const [y, m, d] = s.split("-").map(Number);
    const base = new Date(Date.UTC(y, m - 1 + n, 1));
    const last = new Date(Date.UTC(base.getUTCFullYear(), base.getUTCMonth() + 1, 0)).getUTCDate();
    const day = Math.min(d, last);
    return `${base.getUTCFullYear()}-${String(base.getUTCMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
  }

  function valorMensalFin(valor, periodicidade) {
    const n = parseValorAluguel(valor);
    if (n == null) return null;
    const p = String(periodicidade || "Mensal").trim().toLowerCase();
    if (p.startsWith("trim")) return n / 3;
    if (p.startsWith("an")) return n / 12;
    return n;
  }

  function sugestaoPrimeiroFat(raiz) {
    const ini = brParaIsoCampo(($("#fin-cli-inicio", raiz) || {}).value || "");
    const car = String(($("#fin-cli-carencia", raiz) || {}).value || "").trim();
    if (!ini || car === "") return "";
    const n = parseInt(car, 10);
    if (!Number.isFinite(n) || n < 0) return "";
    return adicionarMesesIso(ini, n);
  }

  function aplicarSugestaoPrimeiroFat(raiz) {
    const campo = $("#fin-cli-primeiro-fat", raiz);
    if (!campo) return;
    const nova = sugestaoPrimeiroFat(raiz);
    const atual = brParaIsoCampo(campo.value) || "";
    const anterior = campo.dataset.sugestao || "";
    if (nova && (!atual || atual === anterior)) {
      campo.value = isoParaBr(nova);
      campo.classList.remove("invalido");
    }
    campo.dataset.sugestao = nova;
  }

  function recalcularIndicadoresCliente(raiz) {
    const paybackEl = $("#fin-cli-payback", raiz);
    const totalEl = $("#fin-cli-payback-total", raiz);
    const dataEl = $("#fin-cli-payback-data", raiz);
    const resEl = $("#fin-cli-resultado", raiz);
    if (!paybackEl || !totalEl || !dataEl || !resEl) return;
    const capex = parseValorAluguel(($("#fin-cli-capex", raiz) || {}).value);
    const rec = valorMensalFin(($("#fin-cli-valor", raiz) || {}).value, "Mensal");
    const loc = valorMensalFin(
      ($("#fin-valor-locacao", raiz) || {}).value,
      ($("#fin-periodicidade", raiz) || {}).value
    );
    const carRaw = String(($("#fin-cli-carencia", raiz) || {}).value || "").trim();
    const carencia = carRaw === "" ? 0 : parseInt(carRaw, 10);
    const carOk = Number.isFinite(carencia) ? carencia : 0;

    let payback = null;
    if (capex != null && rec && rec > 0) {
      payback = Math.round(capex / rec);
    }
    paybackEl.value = payback == null ? "—" : String(payback);
    totalEl.value = payback == null ? "—" : String(payback + carOk);

    let dataBase = brParaIsoCampo(($("#fin-cli-primeiro-fat", raiz) || {}).value || "");
    if (!dataBase) {
      const ini = brParaIsoCampo(($("#fin-cli-inicio", raiz) || {}).value || "");
      dataBase = ini && carRaw !== "" ? adicionarMesesIso(ini, carOk) : "";
    }
    dataEl.value =
      payback == null || !dataBase ? "—" : isoParaBr(adicionarMesesIso(dataBase, payback));

    const wrapRes = resEl.closest(".cad-field");
    if (rec == null && loc == null) {
      resEl.value = "—";
      if (wrapRes) wrapRes.classList.remove("fin-negativo", "fin-positivo");
    } else {
      const r = (rec || 0) - (loc || 0);
      resEl.value = formatarMoedaBR(r);
      if (wrapRes) {
        wrapRes.classList.toggle("fin-negativo", r < 0);
        wrapRes.classList.toggle("fin-positivo", r > 0);
      }
    }
  }

  function htmlFinInput(id, valor, attrs) {
    return `<input type="text" id="${id}" value="${esc(valor == null ? "" : valor)}" ${attrs || ""} />`;
  }

  function finSitesAtivos(lista) {
    return (Array.isArray(lista) ? lista : []).filter(
      (s) => Number(s.cancelado || 0) !== 1
    );
  }

  function finSitesFiltrados() {
    const termo = normalizarBuscaFiltro(finBusca);
    const lista = finSitesAtivos(finSites);
    if (!termo) return lista;
    return lista.filter((s) =>
      FIN_COLS.some((col) =>
        normalizarBuscaFiltro(valorColunaSite(s, col.key)).includes(termo)
      )
    );
  }

  function renderFinLista() {
    const tb = $("#tabela-financeiro tbody");
    const status = $("#fin-status");
    if (!tb) return;
    const filtrados = finSitesFiltrados();
    tb.innerHTML = filtrados.length
      ? filtrados
          .map((s, i) => {
            const sel = Number(s.id) === Number(finSiteId);
            const classes = [i % 2 ? "zebra" : "", sel ? "fin-sel" : ""]
              .filter(Boolean)
              .join(" ");
            const fimFixo = fimColunasIdentificacao(FIN_COLS.map((col) => col.key));
            const tds = FIN_COLS.map((col, idx) => {
              const fixa = attrsGradeFixa(idx, fimFixo);
              const cls = fixa.classe ? ` class="${fixa.classe.trim()}"` : "";
              const attr = fixa.attr ? ` ${fixa.attr}` : "";
              return `<td${cls}${attr}>${esc(valorColunaSite(s, col.key))}</td>`;
            }).join("");
            return `<tr class="${classes}" data-id="${s.id}" tabindex="0">${tds}</tr>`;
          })
          .join("")
      : `<tr><td colspan="${FIN_COLS.length}">Nenhum site encontrado.</td></tr>`;
    $$("#tabela-financeiro tbody tr[data-id]").forEach((tr) => {
      tr.addEventListener("click", () => selecionarFinSite(+tr.dataset.id));
      tr.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          selecionarFinSite(+tr.dataset.id);
        }
      });
    });
    if (status && viewAtiva === "financeiro") {
      status.textContent = `${filtrados.length} site(s)`;
    }
    const btnFinLimpar = $("#btn-fin-limpar");
    if (btnFinLimpar) btnFinLimpar.disabled = !String(finBusca || "").trim();
    agendarPosicaoColunasFixas();
  }

  function finToggleCondicionais(raiz) {
    const indice = $("#fin-indice-reajuste", raiz);
    const pctWrap = $("#fin-pct-wrap", raiz);
    if (pctWrap) {
      pctWrap.classList.toggle(
        "hidden",
        !indice || indice.value !== "Percentual fixo ao ano"
      );
    }
  }

  function recalcularTempoLocacao(raiz) {
    const ini = $("#fin-contrato-inicio", raiz);
    const fim = $("#fin-contrato-fim", raiz);
    const meses = $("#fin-tempo-meses", raiz);
    if (!ini || !fim || !meses) return;
    if (!String(ini.value || "").trim() || !String(fim.value || "").trim()) return;
    const calc = mesesEntreFin(ini.value, fim.value);
    if (calc !== "") meses.value = calc;
  }

  function htmlBlocoLocacao(loc, listas) {
    const L = loc || {};
    return `
      <article class="fin-bloco" id="fin-bloco-locacao">
        <div class="fin-bloco-head">
          <h3>1. Locação com o locador</h3>
        </div>
        <div class="cad-grid">
          ${htmlFinCampo("fin-locador-contato", "Contato do locador", htmlFinInput("fin-locador-contato", L.locador_contato))}
          ${htmlFinCampo("fin-locador-prop", "Nome do proprietário", htmlFinInput("fin-locador-prop", L.locador_proprietario, 'placeholder="se diferente do contato"'))}
          ${htmlFinCampo("fin-locador-doc", "CPF ou CNPJ", htmlFinInput("fin-locador-doc", L.locador_cpf_cnpj))}
          ${htmlFinCampo("fin-tel1", "Telefone 1", htmlFinInput("fin-tel1", L.locador_telefone1, 'inputmode="tel"'))}
          ${htmlFinCampo("fin-tel2", "Telefone 2", htmlFinInput("fin-tel2", L.locador_telefone2, 'inputmode="tel"'))}
          ${htmlFinCampo("fin-email1", "E-mail 1", htmlFinInput("fin-email1", L.locador_email1))}
          ${htmlFinCampo("fin-email2", "E-mail 2", htmlFinInput("fin-email2", L.locador_email2))}
          ${htmlFinCampo("fin-valor-locacao", "Valor da Locação", htmlFinInput("fin-valor-locacao", formatarMoedaBR(L.valor_aluguel), 'inputmode="decimal" autocomplete="off" placeholder="R$ 0,00"'))}
          ${htmlFinCampo("fin-periodicidade", "Periodicidade", htmlFinSelect("fin-periodicidade", listas.periodicidade_locacao, L.locacao_periodicidade))}
          ${htmlFinCampo("fin-forma-pag", "Forma de Pagamento", htmlFinSelect("fin-forma-pag", listas.forma_pagamento, L.locacao_forma_pagamento))}
          ${htmlFinDiaHist("fin-dia-venc", L.locacao_dia_vencimento, "locador", "Histórico")}
          <div class="fin-subgrupo">
            <strong>Dados de pagamento</strong>
            ${htmlFinCampo("fin-pix-tipo", "Tipo da chave PIX", htmlFinSelect("fin-pix-tipo", listas.pix_tipo, L.pix_tipo_chave))}
            ${htmlFinCampo("fin-pix-chave", "Chave PIX", htmlFinInput("fin-pix-chave", L.pix_chave))}
            ${htmlFinBanco("fin-banco", L.banco_nome, listas)}
            ${htmlFinCampo("fin-agencia", "Agência", htmlFinInput("fin-agencia", L.banco_agencia))}
            ${htmlFinCampo("fin-conta", "Conta", htmlFinInput("fin-conta", L.banco_conta))}
            ${htmlFinCampo("fin-tipo-conta", "Tipo de conta", htmlFinSelect("fin-tipo-conta", listas.tipo_conta, L.banco_tipo_conta))}
            ${htmlFinCampo("fin-titular", "Titular", htmlFinInput("fin-titular", L.banco_titular))}
            ${htmlFinCampo("fin-fav-doc", "CPF/CNPJ do favorecido", htmlFinInput("fin-fav-doc", L.banco_cpf_cnpj))}
          </div>
          ${htmlFinCampo("fin-contrato-inicio", "Data Início do Contrato", htmlFinInput("fin-contrato-inicio", isoParaBr(L.contrato_inicio), 'maxlength="10" inputmode="numeric" placeholder="00/00/0000" autocomplete="off"'))}
          ${htmlFinCampo("fin-contrato-fim", "Data Fim do Contrato", htmlFinInput("fin-contrato-fim", isoParaBr(L.contrato_fim), 'maxlength="10" inputmode="numeric" placeholder="00/00/0000" autocomplete="off"'))}
          ${htmlFinCampo("fin-tempo-meses", "Tempo de locação (meses)", htmlFinInput("fin-tempo-meses", L.tempo_locacao_meses, 'inputmode="numeric"'))}
          ${htmlFinCampo("fin-indice-reajuste", "Índice de Reajuste", htmlFinSelect("fin-indice-reajuste", listas.indice_reajuste, L.indice_reajuste))}
          ${htmlFinCampo("fin-reajuste-mes", "Mês do aniversário do reajuste", htmlFinSelect("fin-reajuste-mes", listas.meses, L.reajuste_mes))}
          ${htmlFinCampo("fin-reajuste-per", "Periodicidade do reajuste", htmlFinSelect("fin-reajuste-per", listas.reajuste_periodicidade, L.reajuste_periodicidade || "Anual", null))}
          <label class="cad-field${String(L.indice_reajuste || "") === "Percentual fixo ao ano" ? "" : " hidden"}" id="fin-pct-wrap">
            <span>% ao ano</span>
            ${htmlFinInput("fin-reajuste-pct", L.reajuste_percentual, 'inputmode="decimal" placeholder="0,00"')}
          </label>
          ${htmlFinCampo("fin-loc-obs", "Observação", `<textarea id="fin-loc-obs">${esc(L.locacao_observacao || "")}</textarea>`, "fin-span-2")}
        </div>
        <div class="fin-bloco-acoes">
          <button type="button" class="btn primary fin-salvar" data-bloco="locacao">Salvar locação</button>
          <span class="status" id="fin-status-locacao" role="status"></span>
        </div>
      </article>`;
  }

  function htmlBlocoCliente(cli, operadora, listas) {
    const C = cli || {};
    const logo =
      operadora === "Claro"
        ? "logo-claro.png"
        : "logo-tim.png";
    return `
      <article class="fin-bloco" id="fin-bloco-cliente">
        <div class="fin-bloco-head">
          <h3>2. Cliente atual — ${esc(operadora || "TIM")}
            <img src="/static/${logo}" alt="${esc(operadora || "TIM")}" class="fin-cliente-logo" />
          </h3>
        </div>
        <div class="cad-grid">
          ${htmlFinCampo("fin-cli-mla", "Nº do contrato / MLA", htmlFinInput("fin-cli-mla", C.cliente_contrato_mla))}
          ${htmlFinCampo("fin-cli-valor", "Valor mensal que o cliente paga", htmlFinInput("fin-cli-valor", formatarMoedaBR(C.cliente_valor), 'inputmode="decimal" autocomplete="off" placeholder="R$ 0,00"'))}
          ${htmlFinCampo("fin-cli-inicio", "Data início vigência", htmlFinInput("fin-cli-inicio", isoParaBr(C.cliente_inicio), 'maxlength="10" inputmode="numeric" placeholder="00/00/0000" autocomplete="off"'))}
          ${htmlFinCampo("fin-cli-fim", "Data fim vigência", htmlFinInput("fin-cli-fim", isoParaBr(C.cliente_fim), 'maxlength="10" inputmode="numeric" placeholder="00/00/0000" autocomplete="off"'))}
          ${htmlFinCampo("fin-cli-carencia", "Tempo de carência (meses)", htmlFinInput("fin-cli-carencia", C.cliente_carencia_meses, 'inputmode="numeric" placeholder="0"'))}
          ${htmlFinCampo("fin-cli-primeiro-fat", "Data do primeiro faturamento", htmlFinInput("fin-cli-primeiro-fat", isoParaBr(C.cliente_primeiro_faturamento), 'maxlength="10" inputmode="numeric" placeholder="00/00/0000" autocomplete="off"'))}
          ${htmlFinCampo("fin-cli-capex", "CAPEX investido", htmlFinInput("fin-cli-capex", formatarMoedaBR(C.cliente_capex), 'inputmode="decimal" autocomplete="off" placeholder="R$ 0,00"'), "fin-span-2")}
          <div class="fin-subgrupo fin-indicadores">
            <strong>Calculado automaticamente</strong>
            ${htmlFinCampo("fin-cli-payback", "Payback (meses)", htmlFinAuto("fin-cli-payback"), "fin-campo-auto")}
            ${htmlFinCampo("fin-cli-payback-total", "Payback incluindo carência (meses)", htmlFinAuto("fin-cli-payback-total"), "fin-campo-auto")}
            ${htmlFinCampo("fin-cli-payback-data", "Data estimada do payback", htmlFinAuto("fin-cli-payback-data"), "fin-campo-auto")}
            ${htmlFinCampo("fin-cli-resultado", "Resultado mensal (cliente − locação)", htmlFinAuto("fin-cli-resultado"), "fin-campo-auto")}
          </div>
          ${htmlFinCampo("fin-cli-indice", "Índice de reajuste", htmlFinSelect("fin-cli-indice", listas.indice_reajuste, C.cliente_indice_reajuste))}
          ${htmlFinDiaHist("fin-cli-dia-pag", C.cliente_dia_pagamento, "cliente", "Histórico")}
          ${htmlFinCampo("fin-cli-obs", "Observação", `<textarea id="fin-cli-obs">${esc(C.cliente_observacao || "")}</textarea>`, "fin-span-2")}
        </div>
        <div class="fin-bloco-acoes">
          <button type="button" class="btn primary fin-salvar" data-bloco="cliente">Salvar cliente</button>
          <span class="status" id="fin-status-cliente" role="status"></span>
        </div>
      </article>`;
  }

  function htmlLinhaEntrante(row, listas) {
    const r = row || {};
    const listId = "fin-ops-list";
    const eid = r.id ? String(r.id) : "";
    return `<tr data-id="${esc(eid)}">
      <td><input class="fin-ent-op" list="${listId}" value="${esc(r.operadora || "")}" /></td>
      <td><input class="fin-ent-valor" inputmode="decimal" placeholder="R$ 0,00" value="${esc(formatarMoedaBR(r.valor))}" /></td>
      <td><input class="fin-ent-data fin-ent-ini" maxlength="10" inputmode="numeric" placeholder="00/00/0000" value="${esc(isoParaBr(r.data_inicio))}" /></td>
      <td><input class="fin-ent-data fin-ent-fim" maxlength="10" inputmode="numeric" placeholder="00/00/0000" value="${esc(isoParaBr(r.data_fim))}" /></td>
      <td><select class="fin-ent-status">${['<option value="">—</option>']
        .concat(
          (listas.status_entrante || []).map(
            (s) =>
              `<option value="${esc(s)}"${String(r.status || "") === s ? " selected" : ""}>${esc(s)}</option>`
          )
        )
        .join("")}</select></td>
      <td><input class="fin-ent-obs" value="${esc(r.observacao || "")}" /></td>
      <td><button type="button" class="btn primary small fin-btn-hist" data-tipo="entrante" data-entrante-id="${esc(eid)}">Histórico</button></td>
      <td><button type="button" class="btn ghost small fin-del-entrante">Excluir</button></td>
    </tr>`;
  }

  function htmlBlocoEntrantes(linhas, listas) {
    const rows = Array.isArray(linhas) && linhas.length ? linhas : [{}];
    const ops = listas.operadoras_entrante || [];
    return `
      <article class="fin-bloco" id="fin-bloco-entrantes">
        <div class="fin-bloco-head">
          <h3>3. Outras operadoras entrantes</h3>
        </div>
        <datalist id="fin-ops-list">${ops.map((o) => `<option value="${esc(o)}"></option>`).join("")}</datalist>
        <div class="fin-entrantes-wrap">
          <table class="fin-entrantes" id="tabela-entrantes">
            <thead>
              <tr>
                <th>Operadora</th>
                <th>Valor</th>
                <th>Início</th>
                <th>Fim</th>
                <th>Status</th>
                <th>Observação</th>
                <th></th>
                <th></th>
              </tr>
            </thead>
            <tbody>${rows.map((r) => htmlLinhaEntrante(r, listas)).join("")}</tbody>
          </table>
        </div>
        <div class="fin-bloco-acoes">
          <button type="button" class="btn ghost small fin-add-entrante">Adicionar linha</button>
          <button type="button" class="btn primary fin-salvar" data-bloco="entrantes">Salvar entrantes</button>
          <span class="status" id="fin-status-entrantes" role="status"></span>
        </div>
      </article>`;
  }

  function ligarLinhaEntrante(tr) {
    aplicarMascaraMoeda($(".fin-ent-valor", tr));
    $$(".fin-ent-data", tr).forEach((el) => aplicarMascaraData(el));
    const del = $(".fin-del-entrante", tr);
    if (del) {
      del.addEventListener("click", () => {
        const tb = $("#tabela-entrantes tbody");
        if (!tb) return;
        tr.remove();
        if (!tb.querySelector("tr")) {
          tb.insertAdjacentHTML("beforeend", htmlLinhaEntrante({}, finListas()));
          ligarLinhaEntrante(tb.querySelector("tr"));
        }
      });
    }
  }

  let finHistCtx = { tipo: "locador", entranteId: null };

  function metaHist(tipo) {
    if (tipo === "locador") {
      return {
        titulo: "Histórico de pagamentos ao locador",
        sub: "Aluguel do terreno — o que pagamos ao locador.",
        rotuloData: "Data do pagamento",
        situacoes: finListas().status_pagamento || ["Pendente", "Pago"],
      };
    }
    if (tipo === "cliente") {
      return {
        titulo: "Histórico de faturamento",
        sub: "O que o cliente (TIM ou Claro) paga neste site.",
        rotuloData: "Data do faturamento",
        situacoes: finListas().status_cliente_fat || ["Pendente", "Faturado", "Pago"],
      };
    }
    return {
      titulo: "Histórico da operadora entrante",
      sub: "O que essa operadora paga neste site.",
      rotuloData: "Data do pagamento",
      situacoes: finListas().status_pagamento || ["Pendente", "Pago"],
    };
  }

  function linhasHistDoCtx() {
    const fats = (finDados && finDados.faturamentos) || {};
    if (finHistCtx.tipo === "locador") return fats.locador || [];
    if (finHistCtx.tipo === "cliente") return fats.cliente || [];
    const mapa = fats.entrantes || {};
    return mapa[String(finHistCtx.entranteId || "")] || [];
  }

  function aplicarMascaraCompetencia(input) {
    if (!input) return;
    input.addEventListener("input", () => {
      const dig = String(input.value || "").replace(/\D/g, "").slice(0, 6);
      input.value = dig.length > 2 ? `${dig.slice(0, 2)}/${dig.slice(2)}` : dig;
    });
  }

  function htmlAnexosFat(anexos, fatId) {
    const lista = Array.isArray(anexos) ? anexos : [];
    const itens = lista.length
      ? lista
          .map((a) => {
            const nome = a.nome_arquivo || "arquivo";
            const baixar = urlArquivoAnexo(a.caminho, true);
            return `<li class="fin-hist-anexo" title="${esc(nome)}">
              <span class="fin-hist-anexo-ico" aria-hidden="true">📄</span>
              <span class="fin-hist-anexo-nome">${esc(nome)}</span>
              <a class="doc-link" href="${baixar}">Baixar</a>
              ${
                podeEscreverArea("financeiro")
                  ? `<button type="button" class="btn ghost small fin-del-comp" data-comp-id="${esc(a.id)}">Excluir</button>`
                  : ""
              }
            </li>`;
          })
          .join("")
      : `<li class="fin-hist-anexo-vazio">Nenhum comprovante ainda</li>`;
    const drop = fatId
      ? `<div class="dropzone fin-hist-drop" tabindex="0">
          <input type="file" class="input-doc" multiple accept=".pdf,.png,.jpg,.jpeg,.webp,.gif" />
          <div class="dropzone-txt">
            <strong>Arraste o comprovante aqui</strong>
            <span>PDF, foto ou comprovante PIX</span>
          </div>
          <button type="button" class="btn small primary btn-escolher">Escolher</button>
        </div>`
      : `<p class="hint fin-hist-drop-dica">Salve o histórico para anexar comprovante nesta linha.</p>`;
    return `${drop}<ul class="fin-hist-anexo-lista">${itens}</ul>`;
  }

  function htmlCardHist(row, meta) {
    const r = row || {};
    const sits = meta.situacoes || [];
    const opts = [`<option value="">—</option>`]
      .concat(
        sits.map(
          (s) =>
            `<option value="${esc(s)}"${String(r.situacao || "") === s ? " selected" : ""}>${esc(s)}</option>`
        )
      )
      .join("");
    return `<article class="fin-hist-card" data-id="${esc(r.id || "")}">
      <div class="fin-hist-card-grid">
        <label class="cad-field"><span>Competência (mês/ano)</span>
          <input class="fin-fat-comp" maxlength="7" inputmode="numeric" placeholder="00/0000" value="${esc(r.competencia || "")}" />
        </label>
        <label class="cad-field"><span>Valor</span>
          <input class="fin-fat-valor" inputmode="decimal" placeholder="R$ 0,00" value="${esc(formatarMoedaBR(r.valor))}" />
        </label>
        <label class="cad-field"><span>${esc(meta.rotuloData)}</span>
          <input class="fin-fat-data" maxlength="10" inputmode="numeric" placeholder="00/00/0000" value="${esc(isoParaBr(r.data_evento))}" />
        </label>
        <label class="cad-field"><span>Situação</span>
          <select class="fin-fat-sit">${opts}</select>
        </label>
        <button type="button" class="btn ghost fin-del-fat">Excluir linha</button>
      </div>
      ${htmlAnexosFat(r.anexos, r.id)}
    </article>`;
  }

  function ligarCardHist(card) {
    aplicarMascaraMoeda($(".fin-fat-valor", card));
    aplicarMascaraData($(".fin-fat-data", card));
    aplicarMascaraCompetencia($(".fin-fat-comp", card));
    const del = $(".fin-del-fat", card);
    if (del) {
      del.addEventListener("click", () => {
        card.remove();
        const body = $("#fin-hist-cards");
        if (body && !body.querySelector(".fin-hist-card")) incluirLinhaHist();
      });
    }
    $$(".fin-del-comp", card).forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!exigirGravacao("financeiro")) return;
        try {
          await api(
            `/api/sites/${finSiteId}/financeiro/comprovantes/${btn.dataset.compId}`,
            { method: "DELETE" }
          );
          btn.closest(".fin-hist-anexo").remove();
        } catch (err) {
          mostrarToast((err && err.message) || "Não excluí o comprovante.", "erro");
        }
      });
    });
    const zone = $(".fin-hist-drop", card);
    const input = zone && $(".input-doc", zone);
    const escolher = zone && $(".btn-escolher", zone);
    if (escolher && input) {
      escolher.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        input.click();
      });
    }
    if (zone && input) {
      zone.addEventListener("click", (e) => {
        if (e.target === escolher || (escolher && escolher.contains(e.target))) return;
        if (e.target === input) return;
        input.click();
      });
      zone.addEventListener("dragover", (e) => {
        e.preventDefault();
        zone.classList.add("dragover");
      });
      zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
      zone.addEventListener("drop", async (e) => {
        e.preventDefault();
        zone.classList.remove("dragover");
        if (e.dataTransfer && e.dataTransfer.files) {
          await enviarComprovantesFat(card, e.dataTransfer.files);
        }
      });
      input.addEventListener("change", async () => {
        if (input.files && input.files.length) {
          await enviarComprovantesFat(card, input.files);
          input.value = "";
        }
      });
    }
  }

  function incluirLinhaHist() {
    const body = $("#fin-hist-cards");
    if (!body) return;
    const meta = metaHist(finHistCtx.tipo);
    body.insertAdjacentHTML("beforeend", htmlCardHist({}, meta));
    ligarCardHist(body.lastElementChild);
  }

  function pintarHistoricoFin() {
    const meta = metaHist(finHistCtx.tipo);
    const titulo = $("#fin-hist-titulo");
    const sub = $("#fin-hist-sub");
    const cards = $("#fin-hist-cards");
    if (titulo) titulo.textContent = meta.titulo;
    if (sub) sub.textContent = meta.sub;
    if (!cards) return;
    const linhas = linhasHistDoCtx();
    const lista = linhas.length ? linhas : [{}];
    cards.innerHTML = lista.map((r) => htmlCardHist(r, meta)).join("");
    $$(".fin-hist-card", cards).forEach((c) => ligarCardHist(c));
  }

  function abrirHistoricoFin(btn) {
    const tipo = btn.dataset.tipo || "locador";
    const eid = btn.dataset.entranteId || "";
    if (tipo === "entrante" && !eid) {
      mostrarToast("Salve as operadoras primeiro, depois abra o histórico.", "erro");
      return;
    }
    finHistCtx = { tipo, entranteId: eid || null };
    pintarHistoricoFin();
    const modal = $("#fin-hist-modal");
    const mask = $("#fin-hist-mask");
    if (modal) modal.classList.remove("hidden");
    if (mask) mask.classList.remove("hidden");
  }

  function fecharHistoricoFin() {
    const modal = $("#fin-hist-modal");
    const mask = $("#fin-hist-mask");
    if (modal) modal.classList.add("hidden");
    if (mask) mask.classList.add("hidden");
  }

  function coletarHistoricoFin() {
    const dataIso = (el) => {
      const v = el ? String(el.value || "").trim() : "";
      if (!v) return "";
      const texto = textoDataDigitada(v);
      if (texto === null) throw new Error(MSG_DATA);
      return texto;
    };
    return $$("#fin-hist-cards .fin-hist-card").map((card) => ({
      id: card.dataset.id || "",
      competencia: ($(".fin-fat-comp", card) && $(".fin-fat-comp", card).value) || "",
      valor: formatarMoedaBR(($(".fin-fat-valor", card) && $(".fin-fat-valor", card).value) || ""),
      data_evento: dataIso($(".fin-fat-data", card)),
      situacao: ($(".fin-fat-sit", card) && $(".fin-fat-sit", card).value) || "",
    }));
  }

  async function salvarHistoricoFin() {
    if (!exigirGravacao("financeiro")) return;
    if (!finSiteId) return;
    const statusEl = $("#fin-status-faturamentos");
    const btn = $("#fin-hist-salvar");
    let linhas;
    try {
      linhas = coletarHistoricoFin();
    } catch (err) {
      mostrarToast((err && err.message) || "Dados inválidos.", "erro");
      if (statusEl) statusEl.textContent = (err && err.message) || "Dados inválidos.";
      return false;
    }
    if (btn) btn.disabled = true;
    if (statusEl) statusEl.textContent = "Salvando…";
    try {
      const data = await api(`/api/sites/${finSiteId}/financeiro`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          bloco: "faturamentos",
          tipo: finHistCtx.tipo,
          entrante_id: finHistCtx.entranteId,
          faturamentos: linhas,
        }),
      });
      finDados = data;
      pintarHistoricoFin();
      mostrarToast("Histórico gravado");
      if (statusEl) statusEl.textContent = "Histórico gravado";
      return true;
    } catch (err) {
      mostrarToast((err && err.message) || "Falha ao salvar o histórico.", "erro");
      if (statusEl) statusEl.textContent = (err && err.message) || "Falha ao salvar.";
      return false;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function enviarComprovantesFat(card, fileList) {
    if (!exigirGravacao("financeiro")) return;
    let fatId = card.dataset.id;
    if (!fatId) {
      const ok = await salvarHistoricoFin();
      if (!ok) return;
      return;
    }
    const fd = new FormData();
    fd.append("faturamento_id", fatId);
    [...fileList].forEach((f) => fd.append("arquivo", f));
    try {
      const data = await api(`/api/sites/${finSiteId}/financeiro/comprovantes`, {
        method: "POST",
        body: fd,
      });
      if (data.financeiro) finDados = data.financeiro;
      pintarHistoricoFin();
      mostrarToast("Comprovante anexado");
    } catch (err) {
      mostrarToast((err && err.message) || "Falha ao anexar.", "erro");
    }
  }

  const finHistFechar = $("#fin-hist-fechar");
  if (finHistFechar) finHistFechar.addEventListener("click", fecharHistoricoFin);
  const finHistMask = $("#fin-hist-mask");
  if (finHistMask) finHistMask.addEventListener("click", fecharHistoricoFin);
  const finHistAdd = $("#fin-hist-add");
  if (finHistAdd) finHistAdd.addEventListener("click", incluirLinhaHist);
  const finHistSalvar = $("#fin-hist-salvar");
  if (finHistSalvar) finHistSalvar.addEventListener("click", () => salvarHistoricoFin());
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && $("#fin-hist-modal") && !$("#fin-hist-modal").classList.contains("hidden")) {
      fecharHistoricoFin();
    }
  });

  function coletarLocacao(raiz) {
    const dataIso = (el) => {
      const v = el ? String(el.value || "").trim() : "";
      if (!v) return "";
      const texto = textoDataDigitada(v);
      if (texto === null) throw new Error(MSG_DATA);
      return texto;
    };
    const ini = $("#fin-contrato-inicio", raiz);
    const fim = $("#fin-contrato-fim", raiz);
    if (ini && ini.classList.contains("invalido")) throw new Error(MSG_DATA);
    if (fim && fim.classList.contains("invalido")) throw new Error(MSG_DATA);
    return {
      locador_contato: $("#fin-locador-contato", raiz).value,
      locador_proprietario: $("#fin-locador-prop", raiz).value,
      locador_cpf_cnpj: $("#fin-locador-doc", raiz).value,
      locador_telefone1: $("#fin-tel1", raiz).value,
      locador_telefone2: $("#fin-tel2", raiz).value,
      locador_email1: $("#fin-email1", raiz).value,
      locador_email2: $("#fin-email2", raiz).value,
      valor_aluguel: formatarMoedaBR($("#fin-valor-locacao", raiz).value),
      locacao_periodicidade: $("#fin-periodicidade", raiz).value,
      locacao_dia_vencimento: $("#fin-dia-venc", raiz).value,
      locacao_forma_pagamento: $("#fin-forma-pag", raiz).value,
      pix_tipo_chave: $("#fin-pix-tipo", raiz).value,
      pix_chave: $("#fin-pix-chave", raiz).value,
      banco_nome: coletarBanco(raiz, "fin-banco"),
      banco_agencia: $("#fin-agencia", raiz).value,
      banco_conta: $("#fin-conta", raiz).value,
      banco_tipo_conta: $("#fin-tipo-conta", raiz).value,
      banco_titular: $("#fin-titular", raiz).value,
      banco_cpf_cnpj: $("#fin-fav-doc", raiz).value,
      contrato_inicio: dataIso(ini),
      contrato_fim: dataIso(fim),
      tempo_locacao_meses: $("#fin-tempo-meses", raiz).value,
      indice_reajuste: $("#fin-indice-reajuste", raiz).value,
      reajuste_mes: $("#fin-reajuste-mes", raiz).value,
      reajuste_periodicidade: $("#fin-reajuste-per", raiz).value || "Anual",
      reajuste_percentual: $("#fin-reajuste-pct", raiz) ? $("#fin-reajuste-pct", raiz).value : "",
      locacao_observacao: $("#fin-loc-obs", raiz).value,
    };
  }

  function coletarCliente(raiz) {
    const dataIso = (el) => {
      const v = el ? String(el.value || "").trim() : "";
      if (!v) return "";
      const texto = textoDataDigitada(v);
      if (texto === null) throw new Error(MSG_DATA);
      return texto;
    };
    const primeiro = $("#fin-cli-primeiro-fat", raiz);
    if (primeiro && primeiro.classList.contains("invalido")) {
      throw new Error(MSG_DATA);
    }
    return {
      cliente_contrato_mla: $("#fin-cli-mla", raiz).value,
      cliente_valor: formatarMoedaBR($("#fin-cli-valor", raiz).value),
      cliente_inicio: dataIso($("#fin-cli-inicio", raiz)),
      cliente_fim: dataIso($("#fin-cli-fim", raiz)),
      cliente_carencia_meses: ($("#fin-cli-carencia", raiz) || {}).value || "",
      cliente_primeiro_faturamento: dataIso($("#fin-cli-primeiro-fat", raiz)),
      cliente_capex: formatarMoedaBR(($("#fin-cli-capex", raiz) || {}).value),
      cliente_dia_pagamento: ($("#fin-cli-dia-pag", raiz) || {}).value || "",
      cliente_indice_reajuste: $("#fin-cli-indice", raiz).value,
      cliente_observacao: $("#fin-cli-obs", raiz).value,
    };
  }

  function coletarEntrantes(raiz) {
    const dataIso = (el) => {
      const v = el ? String(el.value || "").trim() : "";
      if (!v) return "";
      const texto = textoDataDigitada(v);
      if (texto === null) throw new Error(MSG_DATA);
      return texto;
    };
    return $$("#tabela-entrantes tbody tr", raiz)
      .map((tr) => ({
        id: tr.dataset.id || "",
        operadora: ($(".fin-ent-op", tr) && $(".fin-ent-op", tr).value) || "",
        valor: formatarMoedaBR(($(".fin-ent-valor", tr) && $(".fin-ent-valor", tr).value) || ""),
        data_inicio: dataIso($(".fin-ent-ini", tr)),
        data_fim: dataIso($(".fin-ent-fim", tr)),
        status: ($(".fin-ent-status", tr) && $(".fin-ent-status", tr).value) || "",
        observacao: ($(".fin-ent-obs", tr) && $(".fin-ent-obs", tr).value) || "",
      }))
      .filter((row) =>
        Object.values(row).some((v) => String(v || "").trim())
      );
  }

  function preencherFinDetalhe(dados) {
    const detalhe = $("#fin-detalhe");
    const vazio = $("#fin-site-vazio");
    if (!detalhe) return;
    if (!dados) {
      detalhe.classList.add("hidden");
      detalhe.innerHTML = "";
      if (vazio) vazio.classList.remove("hidden");
      return;
    }
    const listas = dados.listas || FIN_LISTAS_PADRAO;
    detalhe.innerHTML =
      htmlBlocoLocacao(dados.locacao, listas) +
      htmlBlocoCliente(dados.cliente, dados.cliente_operadora, listas) +
      htmlBlocoEntrantes(dados.entrantes, listas);
    detalhe.classList.remove("hidden");
    if (vazio) vazio.classList.add("hidden");

    aplicarMascaraMoeda($("#fin-valor-locacao", detalhe));
    aplicarMascaraMoeda($("#fin-cli-valor", detalhe));
    aplicarMascaraMoeda($("#fin-cli-capex", detalhe));
    [
      "fin-contrato-inicio",
      "fin-contrato-fim",
      "fin-cli-inicio",
      "fin-cli-fim",
      "fin-cli-primeiro-fat",
    ].forEach((id) => aplicarMascaraData($("#" + id, detalhe)));
    ["fin-contrato-inicio", "fin-contrato-fim"].forEach((id) => {
      const el = $("#" + id, detalhe);
      if (!el) return;
      el.addEventListener("blur", () => recalcularTempoLocacao(detalhe));
      el.addEventListener("input", () => recalcularTempoLocacao(detalhe));
    });
    const indice = $("#fin-indice-reajuste", detalhe);
    if (indice) indice.addEventListener("change", () => finToggleCondicionais(detalhe));
    const bancoSel = $("#fin-banco", detalhe);
    if (bancoSel) bancoSel.addEventListener("change", () => finToggleBanco(detalhe, "fin-banco"));
    finToggleBanco(detalhe, "fin-banco");
    finToggleCondicionais(detalhe);

    const primeiro = $("#fin-cli-primeiro-fat", detalhe);
    if (primeiro) primeiro.dataset.sugestao = sugestaoPrimeiroFat(detalhe);
    aplicarSugestaoPrimeiroFat(detalhe);
    ["fin-cli-inicio", "fin-cli-carencia"].forEach((id) => {
      const el = $("#" + id, detalhe);
      if (!el) return;
      el.addEventListener("input", () => {
        aplicarSugestaoPrimeiroFat(detalhe);
        recalcularIndicadoresCliente(detalhe);
      });
      el.addEventListener("blur", () => {
        aplicarSugestaoPrimeiroFat(detalhe);
        recalcularIndicadoresCliente(detalhe);
      });
    });
    [
      "fin-cli-valor",
      "fin-cli-capex",
      "fin-cli-primeiro-fat",
      "fin-valor-locacao",
      "fin-periodicidade",
    ].forEach((id) => {
      const el = $("#" + id, detalhe);
      if (!el) return;
      el.addEventListener("input", () => recalcularIndicadoresCliente(detalhe));
      el.addEventListener("change", () => recalcularIndicadoresCliente(detalhe));
      el.addEventListener("blur", () => recalcularIndicadoresCliente(detalhe));
    });
    recalcularIndicadoresCliente(detalhe);

    $$("#tabela-entrantes tbody tr", detalhe).forEach((tr) => ligarLinhaEntrante(tr));
    const add = $(".fin-add-entrante", detalhe);
    if (add) {
      add.addEventListener("click", () => {
        const tb = $("#tabela-entrantes tbody", detalhe);
        if (!tb) return;
        tb.insertAdjacentHTML("beforeend", htmlLinhaEntrante({}, finListas()));
        ligarLinhaEntrante(tb.lastElementChild);
        const hb = $(".fin-btn-hist", tb.lastElementChild);
        if (hb) hb.addEventListener("click", () => abrirHistoricoFin(hb));
      });
    }

    $$(".fin-btn-hist", detalhe).forEach((btn) => {
      btn.addEventListener("click", () => abrirHistoricoFin(btn));
    });

    if (!podeEscreverArea("financeiro")) {
      $$("input, select, textarea", detalhe).forEach((el) => {
        el.disabled = true;
      });
    }

    $$(".fin-salvar", detalhe).forEach((btn) => {
      btn.addEventListener("click", () => salvarFinBloco(btn.dataset.bloco));
    });
  }

  async function salvarFinBloco(bloco) {
    if (!exigirGravacao("financeiro")) return;
    if (!finSiteId) return;
    const detalhe = $("#fin-detalhe");
    const statusEl = $(`#fin-status-${bloco}`, detalhe);
    const btn = $(`.fin-salvar[data-bloco="${bloco}"]`, detalhe);
    let payload = { bloco };
    try {
      if (bloco === "locacao") payload.locacao = coletarLocacao(detalhe);
      else if (bloco === "cliente") payload.cliente = coletarCliente(detalhe);
      else if (bloco === "entrantes") payload.entrantes = coletarEntrantes(detalhe);
      else return;
    } catch (err) {
      mostrarToast((err && err.message) || "Dados inválidos.", "erro");
      if (statusEl) statusEl.textContent = (err && err.message) || "Dados inválidos.";
      return;
    }
    if (btn) btn.disabled = true;
    if (statusEl) statusEl.textContent = "Salvando…";
    try {
      const data = await api(`/api/sites/${finSiteId}/financeiro`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      finDados = data;
      const rotulo =
        bloco === "locacao"
          ? "Locação gravada"
          : bloco === "cliente"
            ? "Cliente gravado"
            : "Entrantes gravados";
      mostrarToast(rotulo);
      if (statusEl) statusEl.textContent = rotulo;
      if (bloco === "locacao" && data.locacao) {
        const s = finSites.find((x) => Number(x.id) === Number(finSiteId));
        if (s) s.valor_aluguel = data.locacao.valor_aluguel;
        const idxAluguel = baseColunas.findIndex((c) => c && c.chave === "valor_aluguel");
        const cad = baseLinhas.find((x) => Number(x.id) === Number(finSiteId));
        if (cad && idxAluguel >= 0) {
          const exibir = formatarMoedaBR(data.locacao.valor_aluguel);
          if (!Array.isArray(cad.celulas)) cad.celulas = [];
          cad.celulas[idxAluguel] = exibir;
          const campo = $(
            `#tabela-sites input.base-celula[data-site="${cad.id}"][data-col="${idxAluguel}"]`
          );
          if (campo && document.activeElement !== campo) {
            campo.value = exibir;
            campo.dataset.salvo = exibir;
          }
        }
      }
      preencherFinDetalhe(finDados);
      const novoStatus = $(`#fin-status-${bloco}`);
      if (novoStatus) novoStatus.textContent = rotulo;
    } catch (err) {
      if (statusEl) statusEl.textContent = (err && err.message) || "Falha ao salvar.";
      mostrarToast((err && err.message) || "Falha ao salvar.", "erro");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function selecionarFinSite(siteId) {
    if (!siteId) return;
    finSiteId = Number(siteId);
    renderFinLista();
    salvarEstadoUi();
    const detalhe = $("#fin-detalhe");
    const vazio = $("#fin-site-vazio");
    if (vazio) vazio.classList.add("hidden");
    if (detalhe) {
      detalhe.classList.remove("hidden");
      detalhe.innerHTML = `<p class="hint">Carregando financeiro do site…</p>`;
    }
    try {
      const data = await api(`/api/sites/${finSiteId}/financeiro`);
      finDados = data;
      preencherFinDetalhe(data);
    } catch (err) {
      finDados = null;
      if (detalhe) {
        detalhe.innerHTML = `<p class="hint">${esc((err && err.message) || "Não carreguei o financeiro.")}</p>`;
      }
    }
  }

  async function loadFinanceiro() {
    const status = $("#fin-status");
    if (status) status.textContent = "Carregando…";
    try {
      const data = await api("/api/financeiro");
      finSites = finSitesAtivos(
        Array.isArray(data.sites) ? [...data.sites].sort(cmpIndexSite) : []
      );
      renderFinLista();
      if (finSiteId) {
        const existe = finSites.some((s) => Number(s.id) === Number(finSiteId));
        if (existe) await selecionarFinSite(finSiteId);
        else {
          finSiteId = null;
          finDados = null;
          preencherFinDetalhe(null);
        }
      } else {
        preencherFinDetalhe(null);
      }
    } catch (err) {
      if (status) status.textContent = (err && err.message) || "Falha ao carregar.";
    }
  }

  const finBuscaEl = $("#fin-busca");
  ligarPalavraChave("#fin-busca", () => {
    finBusca = (finBuscaEl && finBuscaEl.value) || "";
    renderFinLista();
  });
  const btnFinLimpar = $("#btn-fin-limpar");
  if (btnFinLimpar) {
    btnFinLimpar.addEventListener("click", () => {
      finBusca = "";
      if (finBuscaEl) finBuscaEl.value = "";
      renderFinLista();
      salvarEstadoUi();
    });
  }

  async function aplicarEstadoUi(estado) {
    restaurandoUi = true;
    try {
      const viewSalva =
        estado && VIEWS_OK.has(estado.view) ? estado.view : "painel";
      if (estado) aplicarFiltrosSalvos(estado);
      showView(viewSalva, { semCarregar: true });
      if (viewAtiva === "painel") await loadPainel();
      if (viewAtiva === "sites") await loadSites();
      if (viewAtiva === "rollout") await loadRollout();
      if (viewAtiva === "docs") await loadDocs();
      if (viewAtiva === "financeiro") await loadFinanceiro();
      if (viewAtiva === "visao-geral") await loadVisaoGeral();
      if (viewAtiva === "usuarios") await loadUsuarios();
      const drawerId = estado ? Number(estado.drawerSiteId) : NaN;
      if (Number.isFinite(drawerId) && drawerId > 0) {
        try {
          await openSite(drawerId);
        } catch {
          /* site removido */
        }
      }
      if (
        estado &&
        (estado.linhaSiteId || Number.isFinite(Number(estado.scrollTop)))
      ) {
        rolarAteLinha(estado);
        window.requestAnimationFrame(() => rolarAteLinha(estado));
      }
    } finally {
      restaurandoUi = false;
      salvarEstadoUi();
    }
  }

  (async () => {
    await loadMeta();
    const reinicio = consumirReinicio();
    if (reinicio) {
      await aplicarEstadoUi(reinicio);
      return;
    }
    const mesmaJanela = ehMesmaJanela();
    const estado = lerEstadoUi() || {};
    estado.view = abaInicial();
    if (!mesmaJanela) estado.drawerSiteId = null;
    await aplicarEstadoUi(estado);
  })();
})();
