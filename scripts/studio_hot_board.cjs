// Read the rendered first-party Douyin billboard without an account session.
const { openBrowser, accessIssue } = require('./studio_playwright.cjs');

const source = 'https://www.douyin.com/share/billboard';

async function capture() {
  const browser = await openBrowser(false);
  try {
    const page = await browser.newPage();
    const response = await page.goto(source, { waitUntil: 'domcontentloaded', timeout: 16000 });
    const here = new URL(page.url());
    if (here.origin !== new URL(source).origin || here.pathname.replace(/\/$/, '') !== '/share/billboard') {
      return { error: '抖音没有打开公开热点榜。' };
    }
    await page.locator('.left-block .index').filter({ visible: true }).first()
      .waitFor({ timeout: 12000 }).catch(() => {});
    const result = await page.evaluate(() => {
      const text = document.body.innerText;
      const stamp = text.match(/更新于\s*[:：]\s*(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})/);
      const rows = [...document.querySelectorAll('.left-block')].flatMap(block => {
        if (!block.checkVisibility()) return [];
        const rank = Number(block.querySelector('.index')?.innerText.trim().replace(/[.．]$/, ''));
        const title = block.querySelector('.sentence')?.innerText.trim();
        const heat = block.parentElement.innerText.split('\n').map(line => line.trim())
          .find(line => /^(?:\d[\d,]*)(?:\.\d+)?(?:[万亿])\+?$/.test(line));
        return Number.isInteger(rank) && rank >= 1 && rank <= 100 && title
          ? [{ rank, title, heat: heat || null }] : [];
      });
      return { at: stamp ? stamp[1] + 'T' + stamp[2] + '+08:00' : null, rows, text: text.slice(0, 700) };
    });
    if (!result.at || !result.rows.length) {
      return { error: accessIssue(response?.status(), result.text) || '抖音热点榜暂未返回有效排名。' };
    }
    return { at: result.at, rows: result.rows };
  } finally {
    await browser.close();
  }
}

capture().then(result => process.stdout.write(JSON.stringify(result))).catch(() => {
  process.stdout.write(JSON.stringify({ error: '公开热点榜没有完成加载。' }));
});
