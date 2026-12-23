// Testlar uchun: Python'dan kelgan qatorlarni haqiqiy Chromium'da bajaradi. Har javobda sahifadagi xatolar ham qaytadi.
const { chromium } = require('playwright');
const Step = Object.getPrototypeOf(async () => {}).constructor;

(async () => {
  const browser = await chromium.launch();
  const lines = require('readline').createInterface({ input: process.stdin }); // brauzerdan keyin: aks holda birinchi qator yo'qoladi
  let context, page, problems = [];
  const open = async (options) => {
    if (context) await context.close();
    problems = [];
    context = await browser.newContext(options);
    context.setDefaultTimeout(5000);
    page = await context.newPage();
    page.on('console', (m) => ['error', 'warning'].includes(m.type()) && problems.push(m.text()));
    page.on('pageerror', (e) => problems.push(String(e)));
  };
  for await (const line of lines) {
    const { options, code, arg } = JSON.parse(line);
    const out = {};
    try {
      if (options) await open(options);
      else out.value = (await new Step('page', 'require', 'arg', code)(page, require, arg)) ?? null;
    } catch (e) {
      out.error = String(e.message || e);
    }
    out.problems = problems.splice(0);
    console.log(JSON.stringify(out));
  }
  await browser.close();
})();
