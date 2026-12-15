// Run: node tests/test_civitai_buzz.cjs
// Headless Chrome with local fixtures and mocked Buzz APIs; no Civitai access.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const http = require('node:http');
const { spawn } = require('node:child_process');
const assert = require('node:assert/strict');
const source = fs.readFileSync(path.join(__dirname, '../civitai_top_corner_yellow_buzz_only.user.js'));
const fixture = fs.readFileSync(path.join(__dirname, 'civitai_buzz_fixture.html'));
const server = http.createServer((req, res) => {
  if (req.url === '/gallery-image.svg') {
    res.setHeader('Content-Type', 'image/svg+xml');
    res.end('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>');
    return;
  }
  if (req.url === '/api/v1/model-versions/42') {
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ modelId: 5, name: 'Fixture version' }));
    return;
  }
  res.setHeader('Content-Type', req.url === '/userscript.js' ? 'text/javascript' : 'text/html');
  res.end(req.url === '/userscript.js' ? source : fixture);
});

(async () => {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'civitai-buzz-test-'));
  const chrome = spawn(process.env.CHROME || 'google-chrome', [
    '--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
    '--no-first-run', '--disable-background-networking', '--remote-debugging-pipe',
    '--disable-background-timer-throttling',
    `--user-data-dir=${profile}`, 'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'] });
  let seq = 0, buffer = '', stderr = '';
  const pending = new Map();
  chrome.stderr.on('data', data => { stderr += data; });
  chrome.stdio[4].on('data', data => {
    buffer += data;
    let end;
    while ((end = buffer.indexOf('\0')) >= 0) {
      const message = JSON.parse(buffer.slice(0, end));
      buffer = buffer.slice(end + 1);
      if (!pending.has(message.id)) continue;
      const { resolve, reject, timer } = pending.get(message.id);
      pending.delete(message.id);
      clearTimeout(timer);
      if (message.error) reject(new Error(JSON.stringify(message.error)));
      else resolve(message.result);
    }
  });
  function cdp(method, params = {}, sessionId) {
    return new Promise((resolve, reject) => {
      const id = ++seq;
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error(`${method} timed out: ${stderr.slice(-500)}`));
      }, 10000);
      pending.set(id, { resolve, reject, timer });
      chrome.stdio[3].write(JSON.stringify({ id, method, params, sessionId }) + '\0');
    });
  }
  async function openTab(browserContextId, scenario) {
    const { targetId } = await cdp('Target.createTarget', {
      url: `http://127.0.0.1:${server.address().port}/?${scenario}`, browserContextId,
    });
    const { sessionId } = await cdp('Target.attachToTarget', { targetId, flatten: true });
    const evaluate = async expression => {
      const data = await cdp('Runtime.evaluate', {
        expression, returnByValue: true, awaitPromise: true,
      }, sessionId);
      assert(!data.exceptionDetails, JSON.stringify(data.exceptionDetails));
      return data.result?.value;
    };
    const until = async expression => {
      assert(await evaluate(`new Promise(resolve => {
        const deadline = Date.now() + 5000;
        const poll = () => {
          if (${expression}) return resolve(true);
          if (Date.now() >= deadline) return resolve(false);
          setTimeout(poll, 25);
        }; poll();
      })`), `Timed out: ${expression}`);
    };
    await until('typeof renderHeader === "function"');
    return { evaluate, until };
  }

  try {
    for (const scenario of ['animated', 'static']) {
      const { browserContextId } = await cdp('Target.createBrowserContext');
      const { evaluate, until } = await openTab(browserContextId, scenario);
      const verify = async (formatted, exact, yellow, green) => {
        await until(`document.querySelector('[data-tm-combined-buzz-value]')?.textContent === '${formatted}'`);
        await until(`getComputedStyle(document.querySelector('.UserBuzz__buzzText')).display === 'none'`);
        const result = await evaluate(`(() => {
          const root = document.querySelector('.UserBuzz__userBuzz');
          const text = root.querySelector('[data-tm-combined-buzz-value]');
          const native = root.querySelector('.UserBuzz__buzzText');
          const link = text.closest('a');
          return {
            nativeHidden: getComputedStyle(native).display === 'none',
            visible: text.getBoundingClientRect().width > 0 && text.getBoundingClientRect().height > 0,
            count: root.querySelectorAll('[data-tm-combined-buzz-value]').length,
            title: text.title, label: link.getAttribute('aria-label'), href: link.href,
            backgroundImage: getComputedStyle(text).backgroundImage,
            color: getComputedStyle(text).color,
            textFillColor: getComputedStyle(text).webkitTextFillColor,
            sales: !!root.querySelector('[data-tm-sales-badge]'),
          };
        })()`);
        assert.equal(result.nativeHidden, true, 'The native digits and suffix must all be hidden');
        assert.equal(result.visible, true, 'The combined balance must occupy visible space');
        assert.equal(result.count, 1, 'Repairs must not duplicate the counter');
        assert.equal(result.title, `Combined Buzz: ${exact}\nYellow Buzz: ${yellow}\nGreen Buzz: ${green}`);
        assert.equal(result.label, `Combined Yellow and Green Buzz: ${exact}`);
        assert.equal(result.href, 'https://civitai.red/user/buzz-dashboard');
        assert.equal(result.backgroundImage, 'none');
        assert.equal(result.color, 'rgb(245, 159, 0)');
        assert.equal(result.textFillColor, 'rgb(245, 159, 0)');
        assert.equal(result.sales, true);
      };
      await verify('971k', '970,513', '570,026', '400,487');
      assert.equal(await evaluate('buzzRequests'), 1);
      if (scenario === 'animated') {
        assert.equal(await evaluate(`document.querySelectorAll('.CustomNumberFlow__digit').length`), 4,
          'Keep the native animation DOM intact');
      }
      // A route change can replace the entire account contents.
      await evaluate('renderHeader()');
      await verify('971k', '970,513', '570,026', '400,487');
      // A live balance update can replace only the native number wrapper.
      await evaluate(`document.querySelector('.UserBuzz__buzzText').outerHTML = nativeNumber()`);
      await verify('971k', '970,513', '570,026', '400,487');
      // Spending can reset styles and update the existing native number even
      // while the API cache is fresh. Repair the display and refetch the total.
      await evaluate(`balances.yellow -= 5000;
        document.querySelector('.UserBuzz__userBuzz').style.cssText = '--buzz-gradient: blue; color: blue';
        document.querySelector('.UserBuzz__buzzText').style.cssText = 'display: inline !important';
        changeNativeBalance('953.2k')`);
      await verify('966k', '965,513', '565,026', '400,487');
      assert.equal(await evaluate('buzzRequests'), 2, 'A spend must bypass the fresh cache');
      // Animated digits can change attributes without touching text nodes.
      await evaluate(`balances.green -= 20000;
        const digit = document.querySelector('[data-digit]');
        if (digit) digit.setAttribute('data-digit', '1');
        else changeNativeBalance('933.2k')`);
      await verify('946k', '945,513', '565,026', '380,487');
      assert.equal(await evaluate('buzzRequests'), 3);
      // A second spend during a slow request must queue a new request after
      // the old response, rather than leaving the earlier balance on screen.
      await evaluate(`holdNextBuzzRequest = true; balances.yellow = 500000;
        changeNativeBalance('900k')`);
      await until('buzzRequests === 4 && typeof releaseBuzzRequest === "function"');
      await evaluate(`balances.yellow = 490000; changeNativeBalance('890k');
        new Promise(resolve => setTimeout(resolve, 450))`);
      await evaluate('releaseBuzzRequest()');
      await verify('870k', '870,487', '490,000', '380,487');
      assert.equal(await evaluate('buzzRequests'), 5, 'A spend during a request must not be lost');
      // Animation/style updates alone must repair the UI without polling API.
      await evaluate(`document.querySelector('.UserBuzz__buzzText').style.display = 'inline';
        const stack = document.querySelector('[class*="stack"]');
        if (stack) stack.style.setProperty('--cnf-n', '8')`);
      await verify('870k', '870,487', '490,000', '380,487');
      await evaluate('new Promise(resolve => setTimeout(resolve, 450))');
      assert.equal(await evaluate('buzzRequests'), 5, 'Style repairs must not cause API loops');
      // Fetch fresh balances through the normal visibility refresh, including
      // the serializer variants already supported by the transaction client.
      for (const [format, yellow, green, blue, formatted, exact] of [
        ['devalue', 1200000, 345678, 9000000, '1.546m', '1,545,678'],
        ['plain', 0, 0, 999999, '0', '0'],
      ]) {
        await evaluate(`apiFormat = '${format}'; balances = { yellow: ${yellow}, green: ${green}, blue: ${blue} };
          localStorage.clear();
          Object.defineProperty(document, 'hidden', { configurable: true, value: false });
          document.dispatchEvent(new Event('visibilitychange'))`);
        await verify(formatted, exact, yellow.toLocaleString('en-US'), green.toLocaleString('en-US'));
      }
      // Repeated observer repairs must settle instead of mutating every frame.
      await until(`document.querySelector('[data-tm-sales-number]')?.textContent === '0'`);
      assert.deepEqual(await evaluate(`new Promise(resolve => {
        const changes = [];
        const observer = new MutationObserver((records) => changes.push(...records.map(record => [
          record.type, record.attributeName, record.target.nodeName, record.target.outerHTML?.slice(0, 140),
        ])));
        observer.observe(document.querySelector('.UserBuzz__userBuzz'), { childList: true, subtree: true, attributes: true });
        setTimeout(() => { observer.disconnect(); resolve(changes); }, 200);
      })`), []);
      await cdp('Target.disposeBrowserContext', { browserContextId });
      console.log(`PASS ${scenario}: API sums, solid yellow, rerenders, spending, in-flight spending, zero balance, stable DOM`);
    }

    const refresh = `document.dispatchEvent(new Event('visibilitychange'))`;
    const count = `document.querySelector('[data-tm-sales-number]')?.textContent`;
    const salesStatus = `document.querySelector('[data-tm-sales-badge]')?.title`;
    const salesKey = 'civitai-yellow-green-buzz-sales-v1';
    const requestsKey = `${salesKey}-requests`;
    const requestState = `JSON.parse(localStorage.getItem('${requestsKey}'))`;
    const markStale = `
      const salesCache = JSON.parse(localStorage.getItem('${salesKey}'));
      salesCache.entries.daily.savedAt = 0;
      localStorage.setItem('${salesKey}', JSON.stringify(salesCache));
    `;
    const salePage = `(id, cursor = null) => Response.json({
      result: { data: { json: { cursor, transactions: [{
        date: new Date().toISOString(), amount: 10, toAccountType: 'yellow',
        description: 'Gain access to model: Fixture model', toAccountId: 1, fromAccountId: id,
      }] } } },
    })`;
    const cycle = `document.querySelector('[data-tm-sales-badge]').dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })
    )`;

    const { browserContextId } = await cdp('Target.createBrowserContext');
    const [first, second] = await Promise.all([
      openTab(browserContextId, 'first&keep-visible'),
      openTab(browserContextId, 'second&keep-visible'),
    ]);
    for (const tab of [first, second]) {
      await tab.evaluate(`historyResponse = async () => {
        await new Promise(resolve => setTimeout(resolve, 400));
        return (${salePage})(1);
      }; ${refresh}`);
    }
    await Promise.all([first, second].map(tab => tab.until(`${count} === '1'`)));
    assert.equal((await first.evaluate('historyRequests.length')) +
      (await second.evaluate('historyRequests.length')), 1, 'Concurrent tabs share one history refresh');
    assert.equal((await first.evaluate('buzzRequests')) + (await second.evaluate('buzzRequests')), 1);

    await first.evaluate(`{
      ${markStale}
      historyResponse = async ({ cursor }) => cursor
        ? new Response('<html>Rate limited</html>', { status: 429, headers: { 'Retry-After': '90' } })
        : (${salePage})(2, 'page-2');
      ${refresh};
    }`);
    await first.until(`${salesStatus}?.includes('limited Buzz history')`);
    await second.until(`${salesStatus}?.includes('limited Buzz history')`);
    assert.equal(await first.evaluate(count), '1', 'Keep the last complete count after page two fails');
    assert.equal(await first.evaluate(`${requestState}.attempts.length`), 3);
    assert(await first.evaluate(`${requestState}.retryAt - Date.now() > 85000`));
    assert.deepEqual(await first.evaluate(`historyRequests.slice(-2).map(page => page.cursor ?? null)`),
      [null, 'page-2']);

    const third = await openTab(browserContextId, 'new-tab&keep-visible');
    await third.evaluate(refresh);
    await third.until(`${salesStatus}?.includes('limited Buzz history') && ${count} === '1'`);
    await second.evaluate(cycle);
    await second.until(`${count} === '!' && ${salesStatus}?.includes('limited Buzz history')`);
    assert.equal(await third.evaluate('historyRequests.length'), 0, 'A new tab respects the shared cooldown');
    assert.equal((await first.evaluate('historyRequests.length')) +
      (await second.evaluate('historyRequests.length')), 3, 'Switching periods respects the shared cooldown');
    assert.equal(await first.evaluate(`Promise.all([
      fetch('/api/v1/model-versions/42').then(response => response.json()).then(model => model.modelId === 5),
      document.querySelector('img').decode().then(() => document.querySelector('img').naturalWidth === 10),
    ]).then(results => results.every(Boolean))`), true);
    assert.deepEqual(await first.evaluate('pageErrors'), []);
    await second.evaluate(`${cycle}; ${cycle}`);
    await first.until(`localStorage.getItem('civitai-yellow-buzz-sales-period-v1') === 'daily'`);

    await first.evaluate(`{
      const realNow = Date.now.bind(Date);
      Date.now = () => realNow() + 120000;
      historyResponse = async () => (${salePage})(3);
      ${refresh};
    }`);
    await first.until(`${count} === '2'`);
    assert.equal(await first.evaluate('historyRequests.at(-1).cursor'), 'page-2',
      'Resume a rate-limited scan with its saved cursor and first page');
    await second.until(`${count} === '2'`);

    await first.evaluate(`{
      ${markStale}
      localStorage.setItem('${requestsKey}', JSON.stringify({ attempts: Array(19).fill(Date.now()) }));
      historyResponse = async () => (${salePage})(4, 'budget-next');
      ${refresh};
    }`);
    await first.until(`${salesStatus}?.includes('read budget')`);
    assert.equal(await first.evaluate(count), '2');
    assert.equal(await first.evaluate(`${requestState}.attempts.length`), 20);
    const sent = await first.evaluate('historyRequests.length');
    await first.evaluate(`${refresh}; ${refresh}`);
    assert.equal(await first.evaluate('historyRequests.length'), sent);

    await first.evaluate(`{
      const previousNow = Date.now;
      Date.now = () => previousNow() + 3600001;
      historyResponse = async () => (${salePage})(5);
      ${refresh};
    }`);
    await first.until(`${count} === '2' && historyRequests.at(-1).cursor === 'budget-next' && !${salesStatus}`);
    assert.equal(await first.evaluate(`${requestState}.attempts.length`), 1,
      'Budget recovers after the rolling hour');
    await cdp('Target.disposeBrowserContext', { browserContextId });
    console.log('PASS shared history: concurrent tabs, cached sales on 429, new tabs, period changes, pagination and rolling budget');

    for (const [name, response, seconds] of [
      ['tRPC error', `Response.json({ error: { json: {
        data: { code: 'TOO_MANY_REQUESTS', rateLimit: { retryAfterSeconds: 137 } },
      } } })`, 137],
      ['Retry-After date', `new Response('', { status: 429, headers: {
        'Retry-After': new Date(Date.now() + 240000).toUTCString(),
      } })`, 240],
      ['headerless 429', `new Response('rate limited', { status: 429 })`, 3600],
      ['network failure', `Promise.reject(new TypeError('Network error'))`, 600],
    ]) {
      const { browserContextId } = await cdp('Target.createBrowserContext');
      const tab = await openTab(browserContextId, 'failure&keep-visible');
      await tab.evaluate(`
        window.writtenCooldowns = {};
        window.GM_setValue = (key, value) => { writtenCooldowns[key] = value; };
        historyResponse = async () => ${response};
        ${refresh}
      `);
      await tab.until(`${count} === '!' && ${requestState}?.retryAt > Date.now()`);
      const remaining = await tab.evaluate(`${requestState}.retryAt - Date.now()`);
      assert(remaining > seconds * 1000 - 4000 && remaining <= seconds * 1000, name);
      await tab.evaluate(cycle);
      await tab.until(`${count} === '!'`);
      assert.equal(await tab.evaluate('historyRequests.length'), 1, name);
      assert.equal(await tab.evaluate('buzzRequests'), 1, 'Balance fetch uses its own retry state');
      assert.equal(await tab.evaluate('Object.keys(writtenCooldowns).length'),
        name === 'network failure' ? 0 : 1, 'Only a throttle is published to other domains');
      assert.deepEqual(await tab.evaluate('pageErrors'), [], name);
      await cdp('Target.disposeBrowserContext', { browserContextId });
      console.log(`PASS ${name}`);
    }

    const shared = await cdp('Target.createBrowserContext');
    const tab = await openTab(shared.browserContextId, 'shared-cooldown&keep-visible');
    await tab.evaluate(`
      const remoteRetryAt = Date.now() + 120000;
      window.GM_getValue = (key, fallback) => key === '${requestsKey}:civitai.red' ? remoteRetryAt : fallback;
      ${refresh}
    `);
    await tab.until(`${salesStatus}?.includes('limited Buzz history')`);
    assert.equal(await tab.evaluate('historyRequests.length'), 0);
    assert.equal(await tab.evaluate('buzzRequests'), 1);
    await tab.evaluate(`
      window.GM_getValue = (key, fallback) => fallback;
      const originalSetItem = Storage.prototype.setItem;
      Storage.prototype.setItem = function (key, value) {
        if (key === '${requestsKey}') throw new DOMException('Storage is full', 'QuotaExceededError');
        return originalSetItem.call(this, key, value);
      };
      ${refresh}
    `);
    await tab.until(`${salesStatus}?.includes('storage or locking is unavailable')`);
    assert.equal(await tab.evaluate('historyRequests.length'), 0);
    assert.deepEqual(await tab.evaluate('pageErrors'), []);
    await cdp('Target.disposeBrowserContext', shared);
    console.log('PASS cross-domain cooldown and storage failure');

    const balanceFailure = await cdp('Target.createBrowserContext');
    const balanceTab = await openTab(balanceFailure.browserContextId, 'balance-failure&keep-visible');
    await balanceTab.evaluate(`
      balanceResponse = () => new Response('', { status: 429 });
      ${refresh}
    `);
    await balanceTab.until(`${count} === '0' && buzzRequests === 1`);
    await balanceTab.evaluate(refresh);
    assert.equal(await balanceTab.evaluate(`
      getComputedStyle(document.querySelector('.UserBuzz__buzzText')).display !== 'none' &&
      !document.querySelector('[data-tm-combined-buzz-value]')
    `), true, 'Keep the native balance visible if the first exact balance request fails');
    assert.equal(await balanceTab.evaluate('buzzRequests'), 1);
    assert.equal(await balanceTab.evaluate('historyRequests.length'), 1);
    assert.deepEqual(await balanceTab.evaluate('pageErrors'), []);
    await cdp('Target.disposeBrowserContext', balanceFailure);
    console.log('PASS balance cooldown and native fallback');
  } finally {
    chrome.kill();
    await new Promise(resolve => chrome.once('exit', resolve));
    server.close();
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
