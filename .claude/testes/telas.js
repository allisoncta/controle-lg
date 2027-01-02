// Abre as telas do projeto no tamanho do Galaxy S23, tira prints e procura coisas cortadas ou fora da tela.
// Usa dados inventados e nao liga o programa: nenhum pedido chega a TV, ar, lampada, modem ou internet.
//
// Uso: node .claude/testes/telas.js PASTA_DOS_PRINTS [controle|internet] [parte do nome da tela]
const { execFileSync } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
const { chromium } = require('playwright');

const RAIZ = path.resolve(__dirname, '..', '..');
const [saida, qual = '', filtro = ''] = process.argv.slice(2);
if (!saida || !['', 'controle', 'internet'].includes(qual)) {
  console.error('Uso: node .claude/testes/telas.js PASTA_DOS_PRINTS [controle|internet] [parte do nome da tela]');
  process.exit(2);
}
fs.mkdirSync(saida, { recursive: true });

// S23: 360 x 780 pontos, densidade 3. As alturas abaixo sao aproximadas: descontam as barras do Android e do Chrome.
const TAMANHOS = [
  { nome: 'chrome', height: 660 },
  { nome: 'telacheia', height: 750 },
  { nome: 'grande', height: 660, grande: true },   // ajuste "botoes grandes" do Controle de Casa
];

function pagina(arquivo, nome) {
  const py = 'import importlib.util as u,sys\nsys.dont_write_bytecode=True\ns=u.spec_from_file_location("m",sys.argv[1])\n' +
    'm=u.module_from_spec(s);s.loader.exec_module(m);import json;sys.stdout.buffer.write(eval(sys.argv[2],{"m":m,"json":json}).encode())';
  return execFileSync('python3', ['-c', py, path.join(RAIZ, arquivo), nome], { maxBuffer: 1 << 26 }).toString();
}

// ------------------------------------------------------------------ dados inventados: Controle de Casa
const apps = ['Netflix', 'YouTube', 'Prime Video', 'Disney+', 'Globoplay', 'Max', 'Apple TV', 'Spotify', 'Navegador da Web', 'Galeria de Fotos e Vídeos']
  .map((nome, i) => ({ id: 'app' + i, nome, cor: i % 2 ? '#7a1f1f' : '' }));
const tvLG = { situacao: 'conectada', motivo: '', externo: false, volume: 18, mudo: false, alerta: '', modelo: '', apps,
  entradas: [{ id: 'HDMI_1', nome: 'HDMI 1', ligada: true }, { id: 'HDMI_2', nome: 'Videogame', ligada: false }] };
const arLG = { pronto: true, erro: null, ligado: true, modo: 'COOL', modos: ['COOL', 'HEAT', 'FAN', 'AIR_DRY', 'AUTO'], alvo: 22.5, ambiente: 27.5,
  muda_alvo: true, min: 16, max: 30, passo: 0.5, vento: 'MID', ventos: ['SLOW', 'LOW', 'LOW_MID', 'MID', 'MID_HIGH', 'HIGH', 'POWER', 'AUTO'],
  vertical: true, lados: false, economia: false, luz: true, horarios: { ligar: { relogio: 1110 }, desligar: { relogio: 1410 } } };
const arHS = { ...arLG, alvo: 22, ambiente: 27, passo: 1, silencio: true, rapido: false, dormir: true, pelo_celular: true, recado: '',
  paleta: { total: 6, lugar: 3 }, horarios: { ligar: null, desligar: { fim: Date.now() / 1000 + 7200 } } };
const arEL = { ...arLG, alvo: 23, ambiente: 27, passo: 1, modos: ['COOL', 'AIR_DRY', 'FAN', 'AUTO'], vento: 'AUTO', ventos: ['AUTO', 'SLOW', 'LOW', 'MID', 'HIGH'],
  vertical: false, lados: null, economia: null, luz: null, dormir: false, visor: true, ion: true, limpeza: null, mofo: null, paleta: null, horarios: {} };
const aparelhos = [
  { id: 'tv:a', nome: 'TV da Sala de Estar', comodo: 'Sala', casa: 'Casa', marca: '', modelo: '', info: 'TV · 192.168.0.101' },
  { id: 'tv:r', nome: 'Roku do quarto', comodo: 'Quarto', casa: 'Casa', marca: 'roku', modelo: '', info: 'Roku · 192.168.0.102' },
  { id: 'tv:s', nome: 'Samsung 7 Series (50)', comodo: 'Quarto de hóspedes', casa: 'Praia', marca: 'samsung', modelo: null, info: 'Samsung · 192.168.0.103' },
  { id: 'ar:l', nome: 'Ar-condicionado do escritório', comodo: 'Escritório', casa: 'Casa', marca: '', modelo: '', info: 'Ar-condicionado LG' },
  { id: 'ar:h', nome: 'Ar do quarto', comodo: 'Quarto', casa: 'Casa', marca: 'hisense', modelo: '', info: 'Ar-condicionado Hisense' },
  { id: 'ar:e', nome: 'Ar da sala', comodo: 'Sala', casa: 'Casa de campo', marca: 'elgin', modelo: null, info: 'Ar-condicionado Elgin' },
  { id: 'ir:z', nome: 'Lâmpada da varanda', comodo: 'Varanda', casa: 'Praia', info: 'Lâmpada · infravermelho' },
];
const base = { versao: '9.99', aparelhos, casa: 'Casa', procurando: false, achadas: [{ nome: 'TV da cozinha', ip: '192.168.0.120', marca: '' }, { nome: 'Samsung Crystal UHD 65 da varanda', ip: '192.168.0.121', marca: 'samsung' }, { nome: 'Roku Express', ip: '192.168.0.122', marca: 'roku' }],
  tv: null, ar: null, ir: null, lg: true, hs: true, el: true, internet: 8770, fora: '', ajustes: { favoritos: null, cor: 'coral', grande: false, vibrar: false } };
function com(id, dados, modelo = '') {
  const tipo = id.slice(0, 2);
  return { ...base, ativo: id, tipo, [tipo]: dados, aparelhos: aparelhos.map(a => a.id === id && a.modelo != null ? { ...a, modelo } : a) };
}
// Botoes e recados vem do proprio programa, para o teste nao ficar para tras.
const PROGRAMA = JSON.parse(pagina('controle-lg.py', 'json.dumps({"botoes":list(m.Samsung.TECLAS),"recusou":m.Samsung.RECUSOU,"antiga":m.Samsung.ANTIGA,"longe":m.EL_LONGE,"duvida":m.EL_DUVIDA,"chave":m.EL_RECUSOU,"fora":[m.FORA_DESLIGADO,m.FORA_FECHADA,m.FORA_MUDO]})'));
const roku = { ...tvLG, marca: 'roku', volume: null, energia: false, entradas: [],
  botoes: ['UP', 'DOWN', 'LEFT', 'RIGHT', 'ENTER', 'HOME', 'BACK', 'PLAY', 'REWIND', 'FASTFORWARD', 'INFO', 'REPLAY'] };
const rokuTV = { ...roku, energia: true, botoes: undefined };
const samsung = { ...tvLG, marca: 'samsung', volume: null, energia: true, recado: '',
  entradas: [{ id: 'KEY_HDMI', nome: 'HDMI', ligada: false }, { id: 'KEY_SOURCE', nome: 'Escolher na tela da TV', ligada: false }],
  botoes: PROGRAMA.botoes };
const TV = com('tv:a', tvLG), semLogin = { ...TV, lg: false, hs: false, el: false };
const aba = n => `folha='';aba='${n}';pinta();topo()`, folha = n => `ir('${n}')`;
const CONTROLE = [
  ['inicio', TV, folha('aparelhos')],
  ['tv', TV, aba('controle')],
  ['tv-toque', TV, aba('controle') + ';modo(true)'],
  ['tv-numeros', TV, aba('numeros')],
  ['tv-apps', TV, aba('apps')],
  ['tv-texto', TV, aba('texto')],
  ['tv-original', com('tv:a', tvLG, 'original'), aba('controle')],
  ['tv-magic', com('tv:a', tvLG, 'magic'), aba('controle')],
  ['tv-magic-desligada', com('tv:a', { ...tvLG, situacao: 'desligada', mudo: true }, 'magic'), aba('controle')],
  ['tv-alerta', com('tv:a', { ...tvLG, alerta: 'Para ligar pelo celular, ative na TV: Configurações, Geral, Dispositivos, Ligar pelo celular.' }), aba('controle')],
  ['tv-desligada', com('tv:a', { ...tvLG, situacao: 'desligada' }), aba('controle')],
  ['tv-desligada-original', com('tv:a', { ...tvLG, situacao: 'desligada' }, 'original'), aba('controle')],
  ['tv-desligada-numeros', com('tv:a', { ...tvLG, situacao: 'desligada' }), aba('numeros')],
  ['tv-desligada-apps', com('tv:a', { ...tvLG, situacao: 'desligada', apps: [], entradas: [] }), aba('apps')],
  ['tv-desligada-texto', com('tv:a', { ...tvLG, situacao: 'desligada' }), aba('texto')],
  ['tv-nao-ligou', com('tv:a', { ...tvLG, situacao: 'desligada', alerta: 'A TV não ligou. Sinais enviados: 312. Endereços da TV: Wi-Fi, cabo. Ela respondeu dormindo: não.' }), aba('controle')],
  ['roku-tv-desligado-original', com('tv:r', { ...rokuTV, situacao: 'desligada' }, 'original'), aba('controle')],
  ['samsung-desligada', com('tv:s', { ...samsung, situacao: 'desligada' }), aba('controle')],
  ['tv-recusada', com('tv:a', { ...tvLG, situacao: 'negado', motivo: 'too many pairing requests' }), aba('controle')],
  ['tv-autorizar', com('tv:a', { ...tvLG, situacao: 'autorizar' }), aba('controle')],
  ['tv-conectando', com('tv:a', { ...tvLG, situacao: 'conectando' }), aba('controle')],
  ['roku-desligado', com('tv:r', { ...roku, situacao: 'desligada' }), aba('controle')],
  ['roku', com('tv:r', roku), aba('controle')],
  ['roku-original', com('tv:r', rokuTV, 'original'), aba('controle')],
  ['roku-stick-original', com('tv:r', roku, 'original'), aba('controle')],
  ['samsung', com('tv:s', samsung), aba('controle')],
  ['samsung-numeros', com('tv:s', samsung), aba('numeros')],
  ['samsung-apps', com('tv:s', { ...samsung, apps: samsung.apps.slice(0, 3) }), aba('apps')],
  ['samsung-texto', com('tv:s', samsung), aba('texto')],
  ['samsung-autorizar', com('tv:s', { ...samsung, situacao: 'autorizar' }), aba('controle')],
  ['samsung-recusada', com('tv:s', { ...samsung, situacao: 'negado', recado: PROGRAMA.recusou }), aba('controle')],
  ['samsung-antiga', com('tv:s', { ...samsung, situacao: 'negado', recado: PROGRAMA.antiga }), aba('controle')],
  ['samsung-nao-ligou', com('tv:s', { ...samsung, situacao: 'desligada', alerta: 'A TV não ligou. Ligue pelo controle dela desta vez e procure, nas configurações de rede da TV, a opção de ligar pelo celular. Sinais enviados: 312. Ela respondeu dormindo: sim.' }), aba('controle')],
  ['ar-lg', com('ar:l', arLG), aba('controle')],
  ['ar-lg-original', com('ar:l', arLG, 'original'), aba('controle')],
  ['ar-hisense', com('ar:h', arHS), aba('controle')],
  ['ar-hisense-original', com('ar:h', arHS, 'original'), aba('controle')],
  ['ar-lg-desligado', com('ar:l', { ...arLG, ligado: false }), aba('controle')],
  ['ar-erro', com('ar:h', { ...arHS, erro: 'O ar está sem Wi-Fi ou fora da tomada.' }), aba('controle')],
  ['ar-elgin', com('ar:e', arEL), aba('controle')],
  ['ar-elgin-desligado', com('ar:e', { ...arEL, ligado: false, limpeza: false, mofo: false }), aba('controle')],
  ...['longe', 'duvida', 'chave'].map(k => ['ar-elgin-' + k, com('ar:e', { pronto: false, erro: PROGRAMA[k] }), aba('controle')]),
  ['lampada', com('ir:z', { erro: null, codigos: 0, total: 4 }), aba('controle')],
  ['adicionar', TV, folha('adicionar')],
  ['adicionar-procurando', { ...TV, procurando: true, achadas: [] }, folha('adicionar')],
  ['adicionar-nada', { ...TV, achadas: [] }, folha('adicionar')],
  ['editar', TV, 'edita(est.aparelhos[0])'],
  ['conta-lg', semLogin, folha('conta')],
  ['conta-lg-conectada', TV, folha('conta')],
  ['hisense', semLogin, folha('hisense')],
  ['hisense-conectada', TV, folha('hisense')],
  ['elgin', semLogin, folha('elgin')],
  ['elgin-conectado', TV, folha('elgin')],
  ['elgin-casa', { ...TV, casa: 'Casa de campo' }, folha('aparelhos')],
  ['emissor', TV, folha('emissor')],
  ['voz', TV, folha('voz')],
  ['ajustes', TV, folha('ajustes')],
  ['ajustes-relogio', TV, folha('ajustes') + ";$('relB').hidden=false"],
  ['ajustes-relogio-sem-ar', { ...TV, aparelhos: aparelhos.slice(0, 3) }, folha('ajustes') + ";$('relB').hidden=false"],
  ['ajustes-relogio-ligado', TV, folha('ajustes') + ";$('relB').hidden=false;[$('cRel'),$('lRel').children[1]].forEach(b=>b.setAttribute('aria-pressed',true));relDiz(REL_SIM)"],
  ['ajustes-fora-endereco', TV, folha('ajustes') + ";$('verFora').click()"],
  ...PROGRAMA.fora.map((m, i) => ['ajustes-fora-erro' + (i + 1), { ...TV, fora: 'http://100.64.0.10:8770/' }, folha('ajustes') +
    `;$('pFora').textContent=${JSON.stringify(m)};$('pFora').hidden=$('trocaFora').hidden=false`]),
];

// ------------------------------------------------------------------ dados inventados: Internet de Casa
const agora = Math.floor(Date.now() / 1000);
const mac = i => 'AA:BB:CC:00:00:0' + i;
const ap = (i, nome, x) => ({ mac: mac(i), nome, meu_nome: nome, do_modem: 'android-' + i, ativo: true, por: 'Wi-Fi 5 GHz', sinal: 'bom',
  bloqueado: false, ate: null, horario: null, novo: false, eu: false, ...x });
const lista = [ap(1, 'Celular antigo', { bloqueado: true }), ap(2, 'Tablet das crianças', { ate: agora + 3600 }),
  ap(3, 'Videogame da sala', { horario: { agora: true, quando: [{ inicio: 1320, fim: 360, dias: [0, 1, 2, 4, 6] }] } }),
  ap(4, 'Meu celular', { eu: true }), ap(5, 'Notebook do escritório de casa'), ap(6, 'Sem nome', { novo: true, sinal: 'fraco' }),
  ap(7, 'Impressora', { ativo: false })];
const casa = { versao: '9.9', agora, situacao: 'casa', oscila: true, testando: false, erro_teste: null, automatico: true, vigia: false, remoto: false, endereco: '',
  minutos: Array.from({ length: 700 }, (_, i) => [agora - (700 - i) * 60, 18 + 30 * Math.abs(Math.sin(i / 25)), 0]), medidos7: 4200,
  quedas: [{ inicio: agora - 90000, fim: agora - 89000, causa: 'operadora' }, { inicio: agora - 9000, fim: agora - 8000, causa: 'painel' }], reinicios: [agora - 200000],
  velocidades: [0, 1, 2].map(i => ({ t: agora - 5000 - i * 86400, baixar: 487.3 - i, enviar: 243.1 - i })),
  modem: { entrou: true, usuario: '', erro: null, lista, tem_horario: true, relogio: '03:15', desde: agora - 200000 } };
const abreTudo = "document.querySelectorAll('details').forEach(d=>d.open=true)";
const INTERNET = [
  ['net-inicio', casa, ''],
  ['net-tudo-aberto', casa, abreTudo],
  ['net-bloquear', casa, `abre='${mac(3)}';lista()`],
  ['net-horario', casa, `prog={mac:'${mac(5)}',inicio:1320,fim:360,dias:[0,1,2,3,4,5]};lista()`],
  ['net-renomear', casa, `edita='${mac(5)}';lista()`],
  ['net-entrar-modem', { ...casa, modem: { ...casa.modem, entrou: false, lista: null } }, ''],
  ['net-queda', { ...casa, situacao: 'queda', quedas: [{ inicio: agora - 700, fim: null, causa: 'operadora' }] }, ''],
  ['net-perguntar', { ...casa, situacao: 'perguntar', minutos: [], velocidades: [], quedas: [], medidos7: 0 }, ''],
  ['net-vigia', { ...casa, vigia: true, endereco: 'http://100.100.100.100:8770' }, ''],
  ['net-senha', casa, '', 'PAGINA_SENHA'],
];

// ------------------------------------------------------------------ o que conta como problema (roda dentro da pagina)
async function conferir() {
  const achados = new Set(), W = innerWidth, H = innerHeight;
  const quem = e => { const t = (e.getAttribute('aria-label') || e.textContent || e.placeholder || '').trim().replace(/\s+/g, ' ').slice(0, 45);
    return `<${e.tagName.toLowerCase()}${e.id ? '#' + e.id : ''}> "${t}"`; };
  const passaDeLado = e => { for (let p = e.parentElement; p; p = p.parentElement)
    if (/auto|scroll/.test(getComputedStyle(p).overflowX) && p.scrollWidth > p.clientWidth + 1 && !p.matches('main,body,html')) return p; };
  for (const p of [document.scrollingElement, document.querySelector('main')])
    if (p && p.scrollWidth > p.clientWidth + 1) achados.add(`ROLAGEM LATERAL: a tela tem ${p.scrollWidth} de largura e só cabem ${p.clientWidth}`);
  const vistos = [...document.body.querySelectorAll('*')].filter(e => !e.closest('svg,script,style,option') && e.checkVisibility({ visibilityProperty: true, opacityProperty: true }));
  for (const e of vistos) {
    const r = e.getBoundingClientRect(), c = getComputedStyle(e);
    if (!r.width || !r.height) continue;
    if ((r.left < -1 || r.right > W + 1) && !passaDeLado(e)) achados.add(`FORA DA TELA: ${quem(e)} vai de ${Math.round(r.left)} a ${Math.round(r.right)}, a tela tem ${W}`);
    if (e.matches('button') && c.borderRadius === '50%' && c.backgroundColor !== 'rgba(0, 0, 0, 0)' && Math.abs(e.offsetWidth - e.offsetHeight) > 2) achados.add(`BOTÃO REDONDO ESPREMIDO: ${quem(e)} tem ${e.offsetWidth} por ${e.offsetHeight}`);
    const temTexto = [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim());
    if (!(temTexto || e.matches('button')) || c.display === 'inline' || e.matches('select')) continue;
    if (e.scrollWidth > e.clientWidth + 1 && !/auto|scroll/.test(c.overflowX)) achados.add(`${c.textOverflow === 'ellipsis' ? 'TEXTO COM RETICÊNCIAS' : 'TEXTO CORTADO OU VAZANDO NA LARGURA'}: ${quem(e)} precisa de ${e.scrollWidth}, tem ${e.clientWidth}`);
    if (e.scrollHeight > e.clientHeight + 3 && /hidden|clip/.test(c.overflowY)) achados.add(`TEXTO CORTADO NA ALTURA: ${quem(e)} precisa de ${e.scrollHeight}, tem ${e.clientHeight}`);
  }
  // Rola ate cada botao e campo e ve se da para tocar no meio dele.
  const botoes = vistos.filter(e => e.matches('button,input,select,summary,a[href]') && !e.disabled && getComputedStyle(e).pointerEvents !== 'none');
  for (const e of botoes) {
    e.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
    const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (!r.width || !r.height) continue;
    if (x < 0 || x > W || y < 0 || y > H) { achados.add(`NÃO DÁ PARA ALCANÇAR: ${quem(e)}`); continue; }
    const t = document.elementFromPoint(x, y);
    if (t && !e.contains(t) && !t.contains(e) && !(e.labels && [...e.labels].some(l => l.contains(t)))) achados.add(`COBERTO: ${quem(e)} fica atrás de ${quem(t)}`);
  }
  document.querySelectorAll('*').forEach(e => { if (e.scrollTop) e.scrollTop = 0; if (e.scrollLeft) e.scrollLeft = 0; });
  return [...achados];
}

(async () => {
  const navegador = await chromium.launch();
  const grupos = [];
  if (qual !== 'internet') grupos.push(['controle-lg.py', CONTROLE]);
  if (qual !== 'controle') grupos.push(['internet-de-casa.py', INTERNET]);
  // Junta a lista de telas e abre poucas de cada vez, para ser rapido sem pesar no computador.
  const html = {}, fila = [], prontas = [];
  for (const [arquivo, lista] of grupos)
    for (const [nome, estado, acao, qualPagina = 'PAGINA'] of lista) {
      if (!nome.includes(filtro)) continue;
      html[arquivo + qualPagina] ??= pagina(arquivo, 'm.' + qualPagina);
      for (const t of TAMANHOS)
        if (!t.grande || arquivo === 'controle-lg.py') fila.push({ i: fila.length, arquivo, nome, estado, acao, t, qualPagina, html: html[arquivo + qualPagina] });
    }
  if (!fila.length) { console.error('Nenhuma tela com esse nome.'); process.exit(2); }
  async function abrir({ arquivo, nome, estado, acao, t, qualPagina, html }) {
    const id = `${nome}--${t.nome}`, erros = [];
    const ctx = await navegador.newContext({ viewport: { width: 360, height: t.height }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'pt-BR', timezoneId: 'America/Sao_Paulo' });
    const p = await ctx.newPage();
    p.on('pageerror', e => erros.push('ERRO NA PÁGINA: ' + e.message));
    const dados = t.grande ? { ...estado, ajustes: { ...estado.ajustes, grande: true } } : estado;
    // Tudo o que a pagina pedir e respondido aqui. Nada sai para a rede.
    await ctx.route('**/*', r => { const u = new URL(r.request().url());
      if (u.hostname !== 'teste.local') return r.abort();
      if (u.pathname === '/') return r.fulfill({ contentType: 'text/html; charset=utf-8', body: html });
      if (u.pathname === '/api/estado') return r.fulfill({ json: dados });
      return u.pathname.startsWith('/api/') && r.request().method() === 'POST' ? r.fulfill({ json: { ok: true } }) : r.fulfill({ status: 404, body: '' }); });
    try {
      await p.goto('http://teste.local/');
      if (qualPagina === 'PAGINA') await p.waitForFunction('!!est', null, { timeout: 8000 });
      if (acao) await p.evaluate(acao);
      await p.waitForTimeout(350);
      erros.push(...await p.evaluate(conferir));
      await p.screenshot({ path: path.join(saida, id + '.png'), fullPage: arquivo !== 'controle-lg.py' });
      // No Controle de Casa quem rola e o <main>: mais um print, do fim da tela.
      if (await p.evaluate(() => { const m = document.querySelector('main'); if (!m || m.scrollHeight <= m.clientHeight + 4) return false; m.scrollTop = m.scrollHeight; return true; })) {
        await p.waitForTimeout(100);
        await p.screenshot({ path: path.join(saida, id + '--fim.png') });
      }
    } catch (e) { erros.push('NÃO ABRIU: ' + e.message.split('\n')[0]); }
    await ctx.close();
    return { id, erros };
  }
  let vez = 0;
  await Promise.all(Array.from({ length: Math.min(4, os.cpus().length) }, async () => {
    while (vez < fila.length) { const f = fila[vez++]; prontas[f.i] = await abrir(f); }
  }));
  await navegador.close();
  // Cada aviso aparece uma vez, com as telas em que acontece.
  const avisos = new Map();
  for (const { id, erros } of prontas) for (const e of erros) avisos.set(e, [...(avisos.get(e) || []), id]);
  for (const [e, ids] of avisos) console.log(`${e}\n    em: ${ids.join(', ')}`);
  console.log(`\n${prontas.length} telas abertas, ${prontas.filter(x => x.erros.length).length} com aviso, ${avisos.size} avisos diferentes. Prints em ${path.resolve(saida)}`);
  process.exit(avisos.size ? 1 : 0);
})();
