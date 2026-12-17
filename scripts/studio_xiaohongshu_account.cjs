// Open the native login UI. The phone owner confirms sign-in on Xiaohongshu.
const fs = require('node:fs');
const { openBrowser, saveXiaohongshuSession } = require('./studio_playwright.cjs');

const site = 'https://www.xiaohongshu.com';
const navSelector = 'aside, nav, header, [role=navigation], .side-bar-component, .side-bar';
const report = (result) => process.stdout.write(JSON.stringify(result) + '\n');

async function ownProfile(page, address) {
  await page.goto(address, { waitUntil: 'domcontentloaded', timeout: 12000 }).catch(() => {});
  const profile = page.locator('.user-info, .user-profile, [class*="user-info"]').filter({ visible: true });
  const name = profile.locator('h1, .user-name, [class*="user-name"]').filter({ visible: true }).first();
  await name.waitFor({ timeout: 6500 }).catch(() => {});
  const landed = new URL(page.url());
  if (!await name.isVisible() || landed.origin + landed.pathname.replace(/\/$/, '') !== address) return null;
  const author = (await name.innerText()).replace(/\s+/g, ' ').trim();
  if (!author || author.length > 150 || /^(我|我的|个人主页|登录|小红书)$/.test(author)) return null;
  const avatar = profile.locator('.user-avatar img, img.user-avatar, [class*="avatar"] img, img[class*="avatar"]').filter({ visible: true }).first();
  const avatarUrl = await avatar.isVisible() ? await avatar.evaluate(img => img.currentSrc || img.src) : null;
  return { url: address, author, avatar_url: avatarUrl };
}

async function signIn(input) {
  let context;
  try {
    context = await openBrowser(true, input.storage);
  } catch (error) {
    return { status: 'unavailable', detail: '本机 Chrome 未能打开小红书登录窗口。' };
  }
  const close = () => context.close().catch(() => {});
  const cancel = () => { close(); };
  process.once('SIGTERM', cancel);
  let announced = 'starting';
  const update = (status, detail) => {
    if (announced !== status) {
      announced = status;
      report({ status, detail });
    }
  };
  try {
    const page = context.pages()[0] || await context.newPage();
    await page.bringToFront();
    update('window', '请在已打开的小红书网页查看扫码登录入口。');
    const first = await page.goto(site + '/login', { waitUntil: 'commit', timeout: 14000 }).catch(() => null);
    const until = Date.now() + 260000;
    let clicked = false;
    let quiet = 0;
    while (!page.isClosed() && Date.now() < until) {
      const address = page.url();
      if (address.startsWith(site + '/')) {
        const body = await page.locator('body').innerText({ timeout: 2500 }).catch(() => '');
        if (address.includes('/website-login/error') || /当前网络存在风险|访问受限/.test(body)) {
          return { status: 'blocked', detail: '小红书官网返回网络风险或安全限制，当前未提供可用的扫码会话。' };
        }
        const self = await page.locator('a[href*="/user/profile/"]').evaluateAll((links, nav) => links
          .filter(link => link.closest(nav) && link.checkVisibility())
          .find(link => /^(我|我的|个人主页|我的主页)$/.test(link.innerText.trim() || link.getAttribute('aria-label') || ''))?.href || '', navSelector).catch(() => '');
        if (self) {
          const profileUrl = self.match(/^https:\/\/www\.xiaohongshu\.com\/user\/profile\/[0-9a-f]{24}(?=\/|[?#]|$)/i)?.[0];
          if (profileUrl) {
            update('checking', '正在核对小红书个人主页和账号昵称。');
            const profile = await ownProfile(page, profileUrl);
            if (profile) {
              await saveXiaohongshuSession(context, input.storage);
              return { status: 'authenticated', profile };
            }
            return { status: 'unavailable', detail: '已看到小红书个人主页入口，未读到可核对的昵称。请重新扫码。' };
          }
        }
        if (/扫码成功|已扫码|请在手机.*确认/.test(body)) update('confirm', '请在手机小红书 App 上确认登录。');
        else if (/二维码.*(?:过期|失效)|二维码已失效/.test(body)) update('refresh_code', '请在小红书网页刷新二维码。');
        else if (/扫码登录|扫码查看|打开小红书.*扫码|扫一扫/.test(body)) update('scan', '用手机小红书 App 扫描网页内的二维码。');
        else if (/请完成安全验证|请完成验证|请输入验证码/.test(body)) update('verification', '请在小红书网页完成平台要求的验证。');
        else if (!clicked) {
          const control = page.locator('.side-bar-component.login-btn, a[href="/login"]')
            .or(page.getByRole('button', { name: '登录', exact: true })).filter({ visible: true }).first();
          clicked = await control.click({ timeout: 1300 }).then(() => true).catch(() => false);
        }
        quiet = 0;
      } else if (++quiet >= 5) {
        const detail = address.startsWith('https://www.rednote.com/') ? '小红书网页跳转到了 Rednote，当前未找到国内站账号扫码入口。'
          : first?.status() === 403 ? '小红书官网返回 HTTP 403，未提供扫码入口。' : '小红书登录页暂时未能打开。';
        return { status: 'unavailable', detail };
      }
      await new Promise(resolve => setTimeout(resolve, 1100));
    }
    return page.isClosed() ? { status: 'closed' } : { status: 'expired', detail: '等待小红书扫码超时，请重新打开网页。' };
  } catch (error) {
    if (!context.pages().length) return { status: 'closed', detail: '小红书网页窗口已关闭。' };
    return { status: 'unavailable', detail: '小红书网页未返回可读取的扫码或账号界面。' };
  } finally {
    process.removeListener('SIGTERM', cancel);
    await close();
  }
}

signIn(JSON.parse(fs.readFileSync(0, 'utf8'))).then(report).catch(() => report({ status: 'unavailable', detail: '小红书扫码任务中断。' }));
