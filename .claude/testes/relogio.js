// Testa o aviso do relogio em um Chrome de verdade: ligar nos ajustes, responder, apagar e voltar.
// O programa e de mentira: nenhum pedido chega a aparelhos. Nao prova como o relogio mostra o aviso.
//
// Uso: node .claude/testes/relogio.js
const { execFileSync } = require('child_process');
const http = require('http'), path = require('path');
const { chromium } = require('playwright');
const ARQUIVO = path.resolve(__dirname, '..', '..', 'controle-lg.py');
const py = 'import importlib.util as u,sys,json,base64\nsys.dont_write_bytecode=True\ns=u.spec_from_file_location("m",sys.argv[1])\n' +
  'm=u.module_from_spec(s);s.loader.exec_module(m);b=lambda x:base64.b64encode(x).decode()\n' +
  'print(json.dumps({"/":m.PAGINA,"/avisos.js":m.AVISOS,"png":[b(m.figura(False)),b(m.figura(True))]}))';
const P = JSON.parse(execFileSync('python3', ['-c', py, ARQUIVO], { maxBuffer: 1 << 26 }));
const estado = { versao: '9.99', aparelhos: [], ativo: null, tipo: '', casa: '', procurando: false, achadas: [], tv: null, ar: null, ir: null,
  lg: false, hs: false, el: false, internet: 0, fora: '', ajustes: { favoritos: null, cor: 'areia', grande: false, vibrar: false } };
const pedidos = [];
const servidor = http.createServer((q, r) => {
  const manda = (c, tipo, d) => { r.writeHead(c, { 'Content-Type': tipo }); r.end(d); };
  if (q.url === '/') return manda(200, 'text/html; charset=utf-8', P['/']);
  if (q.url === '/avisos.js') return manda(200, 'text/javascript; charset=utf-8', P['/avisos.js']);
  if (q.url.endsWith('.png')) return manda(200, 'image/png', Buffer.from(P.png[+(q.url === '/marca.png')], 'base64'));
  if (q.url === '/api/estado') return manda(200, 'application/json', JSON.stringify(estado));
  if (q.url !== '/api/falar') return manda(200, 'application/json', '{"ok":true}');
  let b = ''; q.on('data', x => b += x).on('end', () => { const d = JSON.parse(b); pedidos.push([q.headers['x-controle'], d]);
    if (/erro/.test(d.texto)) return manda(400, 'application/json', '{"erro":"Qual ar? Diga o cômodo."}');
    setTimeout(() => manda(200, 'application/json', '{"aviso":"Ar da sala ligado"}'), /demora/.test(d.texto) ? 2500 : 0); });
});
let ruim = 0;
const ok = (nome, v, x) => { console.log((v ? '  ok    ' : '  FALHOU ') + nome + (v ? '' : ' -> ' + JSON.stringify(x))); if (!v) ruim++; };
const dorme = ms => new Promise(r => setTimeout(r, ms));

servidor.listen(0, '127.0.0.1', async () => {
  const url = `http://127.0.0.1:${servidor.address().port}/`;
  const nav = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium', args: ['--headless=new'] });
  try {
    const ctx = await nav.newContext({ viewport: { width: 360, height: 750 }, permissions: ['notifications'] });
    const p = await ctx.newPage(), erros = [];
    p.on('pageerror', e => erros.push(e.message));
    await p.goto(url); await p.waitForFunction('!!est'); await p.evaluate("ir('ajustes')");
    ok('a chave aparece desligada', await p.isVisible('#cRel') && await p.getAttribute('#cRel', 'aria-pressed') === 'false');
    await p.click('#cRel'); await p.waitForFunction("$('cRel').getAttribute('aria-pressed')==='true'");
    ok('avisa para bloquear a tela', /Bloqueie a tela/.test(await p.textContent('#pRel')), await p.textContent('#pRel'));
    const sw = ctx.serviceWorkers()[0] || await ctx.waitForEvent('serviceworker');
    const ve = () => sw.evaluate(async () => (await registration.getNotifications()).map(n => [n.title, n.body, n.actions.map(a => a.type + ':' + a.title).join(), n.silent]));
    const responde = (reply, action = 'falar') => sw.evaluate(async ([reply, action]) => { const notification = (await registration.getNotifications())[0];
      dispatchEvent(new NotificationEvent('notificationclick', { notification, action, reply })); }, [reply, action]);
    const esconde = () => p.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden");
    ok('nao aparece antes da hora', !(await ve()).length);
    await dorme(8600);
    let v = await ve(); ok('o aviso aparece com a resposta', v.length === 1 && v[0][0] === 'Controle de Casa' && v[0][2] === 'text:Falar', v);
    await p.close(); const q = await ctx.newPage(); await q.goto('about:blank');      // daqui em diante, com o controle fechado
    await responde('liga o ar da sala, 22°'); await dorme(500); v = await ve();
    ok('a resposta vira um pedido', pedidos.length === 1 && pedidos[0][0] === '1' && pedidos[0][1].texto === 'liga o ar da sala, 22°' && pedidos[0][1].central === true && Number.isInteger(pedidos[0][1].agora), pedidos);
    ok('mostra o que foi feito e da para pedir de novo', v.length === 1 && v[0][1] === 'Ar da sala ligado' && v[0][2] === 'text:Falar' && !v[0][3], v);
    await responde('demora'); await dorme(1700); v = await ve();
    ok('pedido demorado mostra que esta fazendo, sem tocar', v.length === 1 && v[0][1] === 'Fazendo: demora' && v[0][3], v);
    await dorme(1500); v = await ve(); ok('e depois mostra o resultado', v.length === 1 && v[0][1] === 'Ar da sala ligado', v);
    await responde('erro'); await dorme(400); v = await ve(); ok('mostra o que nao deu certo', v[0][1] === 'Qual ar? Diga o cômodo.', v);
    await responde('  '); await dorme(300); v = await ve(); ok('resposta vazia nao vira pedido', pedidos.length === 3 && /^Não ouvi/.test(v[0][1]), v);
    await sw.evaluate(async () => { const notification = (await registration.getNotifications())[0]; notification.close();
      dispatchEvent(new NotificationEvent('notificationclose', { notification })); });
    await dorme(300); const some = (await ve()).length; await dorme(8300); v = await ve();
    ok('apagado pela pessoa, volta sozinho com o controle fechado', !some && v.length === 1 && v[0][2] === 'text:Falar', v);
    await q.close(); const r = await ctx.newPage(); r.on('pageerror', e => erros.push(e.message));
    await r.goto(url); await r.waitForFunction('!!est'); await r.evaluate("ir('ajustes')"); await dorme(300);
    ok('continua ligado ao abrir de novo', await r.getAttribute('#cRel', 'aria-pressed') === 'true');
    await sw.evaluate(async () => (await registration.getNotifications()).forEach(n => n.close()));
    await r.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden");
    await dorme(8600); v = await ve(); ok('apagado, volta depois de sair do controle', v.length === 1, v);
    await r.click('#cRel'); await dorme(8600); v = await ve();
    ok('desligar apaga o aviso e ele nao volta', !v.length && await r.getAttribute('#cRel', 'aria-pressed') === 'false', v);
    const s = await nav.newContext(); const t = await s.newPage(); await t.goto(url); await t.waitForFunction('!!est');
    await t.evaluate("Notification.requestPermission=async()=>'denied';ir('ajustes')"); await t.click('#cRel'); await dorme(300);
    ok('notificacao bloqueada explica o que fazer', /bloqueadas/.test(await t.textContent('#pRel')) && await t.getAttribute('#cRel', 'aria-pressed') === 'false', await t.textContent('#pRel'));
    ok('nenhum erro na pagina', !erros.length, erros);
  } catch (e) { ruim++; console.log('  FALHOU ' + e.message.split('\n')[0]); }
  await nav.close(); servidor.close(); servidor.closeAllConnections?.();
  console.log(ruim ? `\n${ruim} FALHARAM` : '\nTUDO CERTO'); process.exit(ruim ? 1 : 0);
});
