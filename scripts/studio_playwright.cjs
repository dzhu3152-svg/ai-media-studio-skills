// Collect only rendered public search results and details using an isolated Chrome session.
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const douyinStateName = '.studio-douyin-session.json';
const xiaohongshuStateName = '.studio-xiaohongshu-session.json';
const verificationWaitMs = 5 * 60_000;

function platformSessionCookie(cookie, domain) {
  const host = cookie.domain.replace(/^\./, '');
  return cookie.expires === -1 && (host === domain || host.endsWith('.' + domain));
}

async function savePlatformSession(context, directory, filename, domain) {
  const state = await context.storageState();
  const file = path.join(directory, filename);
  const pending = file + '.new';
  fs.writeFileSync(pending, JSON.stringify(state.cookies.filter(cookie => platformSessionCookie(cookie, domain))), { mode: 0o600, flag: 'wx' });
  fs.renameSync(pending, file);
}

const saveDouyinSession = (context, directory) => savePlatformSession(context, directory, douyinStateName, 'douyin.com');
const saveXiaohongshuSession = (context, directory) => savePlatformSession(context, directory, xiaohongshuStateName, 'xiaohongshu.com');

async function restorePlatformSession(context, directory, filename, domain) {
  const file = path.join(directory, filename);
  if (!fs.existsSync(file)) return;
  const key = cookie => JSON.stringify([cookie.name, cookie.domain, cookie.path, cookie.partitionKey]);
  const existing = new Set((await context.cookies()).map(key));
  const missing = JSON.parse(fs.readFileSync(file, 'utf8')).filter(cookie =>
    platformSessionCookie(cookie, domain) && !existing.has(key(cookie)));
  if (missing.length) await context.addCookies(missing);
}

const nativeLinks = {
  douyin: { works: 'a[href*="/video/"],a[href*="/note/"]', creators: 'a[href*="/user/"]' },
  xiaohongshu: { works: 'a[href*="/explore/"],a[href*="/discovery/item/"],a[href*="/search_result/"]', creators: 'a[href*="/user/profile/"]' },
};
const searchEngines = {
  Bing: { cards: '#b_results .b_algo', link: 'h2 a', summary: '.b_caption p, p' },
  Google: { cards: '#search .MjjYud, #search .g', link: 'a:has(h3)', summary: '.VwiC3b, [data-sncf]' },
};
const detailTitle = { douyin: 'h1', xiaohongshu: '#detail-title, #detail-desc, main h1', web: 'article h1, main h1, h1' };
const blockedPage = /验证码中间页|安全验证|异常流量|请输入验证码|请完成验证|此验证码用于|访问受限|设备登录超限|请先登录后|登录后查看完整|unusual traffic|verify you are human|checking your browser|captcha/i;

function accessIssue(http, shown) {
  shown = shown.replace(/请先登录后(?:发表评论|发布评论|留言|互动)/g, '');
  if (/验证码中间页|安全验证|请输入验证码|请完成验证|此验证码用于|verify you are human|captcha/i.test(shown)) {
    return '页面要求完成验证码或安全验证。';
  }
  if (/异常流量|unusual traffic/i.test(shown)) return '搜索引擎检测到异常流量并要求验证。';
  if (http === 401 || /请先登录后|登录后查看(?:完整|搜索结果)|设备登录超限/.test(shown)) return '页面要求平台登录。';
  if (http === 429 || http === 403) return `网页返回 HTTP ${http}，当前访问受限。`;
  if (/当前网络存在风险|请登录小红书/.test(shown)) return '平台要求在网页确认访问。';
  return blockedPage.test(shown) ? '网页提示当前访问受限。' : null;
}

function playwright() {
  try {
    return require('playwright');
  } catch (error) {
    if (error.code !== 'MODULE_NOT_FOUND') throw error;
  }
  // GUI hosts can start Node without the login shell's npm or NODE_PATH.
  const moduleRoots = [
    path.resolve(path.dirname(process.execPath), '..', 'lib', 'node_modules'),
    ...(process.platform === 'darwin' ? ['/opt/homebrew/lib/node_modules', '/usr/local/lib/node_modules'] : []),
  ];
  for (const root of new Set(moduleRoots)) {
    const installed = path.join(root, 'playwright');
    if (fs.existsSync(path.join(installed, 'package.json'))) return require(installed);
  }
  try {
    const globalModules = execFileSync('npm', ['root', '-g'], { encoding: 'utf8', timeout: 4000 }).trim();
    return require(path.join(globalModules, 'playwright'));
  } catch {
    throw new Error('没有找到 Node.js Playwright');
  }
}

async function openBrowser(headed, storage, contextOptions = {}) {
  const { chromium } = playwright();
  const options = { headless: !headed, timeout: 9000 };
  const start = channel => storage
    ? chromium.launchPersistentContext(storage, { ...options, ...channel, locale: 'zh-CN', acceptDownloads: false, ...contextOptions })
    : chromium.launch({ ...options, ...channel });
  let browser;
  try {
    browser = await start({ channel: 'chrome' });
  } catch (error) {
    if (!/executable doesn.t exist|distribution.+not found/i.test(error.message)) throw error;
    browser = await start({});
  }
  if (storage) {
    try {
      await restorePlatformSession(browser, storage, douyinStateName, 'douyin.com');
      await restorePlatformSession(browser, storage, xiaohongshuStateName, 'xiaohongshu.com');
    }
    catch (error) { await browser.close(); throw error; }
  }
  return browser;
}

async function openDragCheck(context) {
  const page = context.pages().find(tab => tab.url() === 'about:blank') || await context.newPage();
  await page.setContent(`<!doctype html>
    <html lang="zh-CN">
    <meta charset="utf-8">
    <title>拖动检测</title>
    <style>
      :root { color-scheme: light dark; }
      body { font: 17px system-ui, sans-serif; padding: 8vh 5vw; }
      main { max-width: 32rem; margin: auto; }
      input { display: block; width: 100%; margin: 24px 0; }
      output { font-variant-numeric: tabular-nums; }
    </style>
    <main>
      <h1>拖动检测</h1>
      <p>如果抖音拼图的箭头不跟手，按住这里的圆点拖动，看看数字是否跟着变化。</p>
      <label for="drag">浏览器拖动测试</label>
      <input id="drag" type="range" min="0" max="100" value="10">
      <output for="drag" id="value">10</output>
    </main>
    <script>
      const slider = document.querySelector('#drag');
      slider.addEventListener('input', () => { document.querySelector('#value').value = slider.value; });
    </script>
    </html>`, { waitUntil: 'domcontentloaded' });
  return page;
}

function activateVerificationBrowser() {
  if (process.platform !== 'darwin') return;
  try {
    const children = execFileSync('/bin/ps', ['-axo', 'pid=,ppid=,comm='], { encoding: 'utf8', timeout: 3000 });
    const browser = children.split('\n').map(line => line.match(/^\s*(\d+)\s+(\d+)\s+(.+)$/)).find(entry =>
      entry && Number(entry[2]) === process.pid &&
      /\/(?:Google Chrome(?: for Testing)?|Chromium)\.app\/Contents\/MacOS\/[^/]+$/.test(entry[3]));
    if (browser) execFileSync('/usr/bin/swift', [path.join(__dirname, 'studio_activate_browser.swift'), browser[1]], { timeout: 8000 });
  } catch { /* The normal Playwright window remains available if AppKit cannot activate it. */ }
}

function directIndexLink(raw) {
  try {
    const url = new URL(raw);
    if (url.hostname.endsWith('.bing.com') && url.pathname === '/ck/a') {
      const trackingLink = url.searchParams.get('u');
      return trackingLink?.startsWith('a1') ? Buffer.from(trackingLink.slice(2), 'base64url').toString('utf8') : null;
    }
    return raw;
  } catch {
    return null;
  }
}

async function searchCards(page, selector, limit, engine, topic = false) {
  const cards = await page.locator(selector).evaluateAll((elements, options) => {
    const clean = value => value?.replace(/\s+/g, ' ').trim() || '';
    return elements.filter(element => element.checkVisibility()).flatMap(element => {
      const link = options.engine ? element.querySelector(options.engine.link) : element;
      if (!link || !link.checkVisibility()) return [];
      const tile = options.engine ? element : link.closest('section.note-item, article, li');
      const heading = tile?.querySelector('h2, h3, [data-e2e*="title"], .title');
      const title = clean(heading?.checkVisibility() ? heading.innerText : null) ||
        clean(link.getAttribute('title')) || clean(link.innerText) ||
        clean(link.getAttribute('aria-label')) || clean(link.querySelector('img')?.alt);
      if (!title || title === '我的' || title === '登录') return [];
      if (options.topic && /^\d+(?::\d\d){1,2}$/.test(title)) return [];
      const summary = options.engine ? clean(tile.querySelector(options.engine.summary)?.innerText) : '';
      return [{ url: link.href, title: title.slice(0, 320), summary: summary.slice(0, 140) }];
    }).slice(0, options.limit * 3);
  }, { engine, limit, topic });
  if (engine) {
    return cards.map(card => ({ ...card, url: directIndexLink(card.url) })).filter(card => card.url);
  }
  return cards;
}

async function douyinSearchCards(page, selector, limit) {
  const collected = new Map();
  for (let pass = 0; pass < 4; pass += 1) {
    const previous = collected.size;
    for (const card of await searchCards(page, selector, limit, null)) {
      const url = new URL(card.url);
      if (url.origin === 'https://www.douyin.com' && /^\/(?:video|note)\/\d+\/?$/.test(url.pathname)) {
        collected.set(url.origin + url.pathname.replace(/\/$/, ''), card);
      }
    }
    if (collected.size >= limit || collected.size === previous || pass === 3) break;
    await page.locator(selector).last().evaluate(link => {
      let container = link.parentElement;
      while (container && container !== document.body) {
        const canScroll = /auto|scroll/.test(getComputedStyle(container).overflowY)
          && container.scrollHeight > container.clientHeight;
        if (canScroll) {
          container.scrollBy(0, container.clientHeight);
          return;
        }
        container = container.parentElement;
      }
      window.scrollBy(0, window.innerHeight);
    }, undefined, { timeout: 1200 }).catch(() => {});
    await page.waitForTimeout(600).catch(() => {});
  }
  return [...collected.values()].slice(0, limit);
}

const ownWorkLinks = '[data-e2e="user-post-list"] a[href*="/video/"], [data-e2e="user-post-list"] a[href*="/note/"]';

async function ownWorkCards(page, limit) {
  return page.locator(ownWorkLinks).evaluateAll((links, max) => links.filter(link => link.checkVisibility())
    .flatMap(link => {
      const url = new URL(link.href);
      if (url.origin !== 'https://www.douyin.com' || !/^\/(?:video|note)\/\d{5,24}\/?$/.test(url.pathname)) return [];
      const lines = link.innerText.split('\n').map(line => line.trim()).filter(Boolean);
      const pinned = lines[0] === '置顶';
      const title = link.querySelector('p')?.innerText || link.getAttribute('title') || link.querySelector('img[alt]')?.alt
        || lines.filter(line => line !== '置顶' && !/^\d+(?:\.\d+)?[万亿]?$/.test(line)).join(' ');
      const likes = lines.map(line => line.replace(/[,，]/g, '')).find(line => /^\d+(?:\.\d+)?[万亿]?\+?$/.test(line));
      return [{ url: url.origin + url.pathname.replace(/\/$/, ''), pinned,
        metrics: likes ? { likes } : {},
        title: title?.replace(/\s+/g, ' ').trim().slice(0, 1500) || null }];
    }).slice(0, max), limit);
}

async function creatorProfile(page, limit, own = false) {
  const initial = new URL(page.url());
  if (!/(^|\.)douyin\.com$/.test(initial.hostname) || !/^\/user\/[a-zA-Z0-9_-]+\/?$/.test(initial.pathname)
    || (!own && /^\/user\/self\/?$/.test(initial.pathname))) return null;
  const profile = await page.evaluate((isOwn) => {
    const clean = value => value?.replace(/\s+/g, ' ').trim() || '';
    const info = document.querySelector('[data-e2e="user-info"]');
    const heading = [...document.querySelectorAll('h1, [data-e2e="user-info"] h2, [data-e2e="user-title"]')]
      .find(node => node.checkVisibility() && clean(node.innerText) && (!isOwn || info?.contains(node)));
    if (!heading) return null;
    const headerNodes = [info, heading.closest('section, header')];
    for (let node = heading.parentElement, depth = 0; node && depth < 5; node = node.parentElement, depth += 1) {
      if (node !== document.body) headerNodes.push(node);
    }
    const headers = headerNodes.map(node => clean(node?.innerText)).filter(value => value && value.length <= 1200);
    const header = headers.find(value => value.includes('抖音号')) || headers[0] || '';
    const handle = header.match(/抖音号\s*[：:]?\s*([A-Za-z0-9_.-]{2,64})(?![A-Za-z0-9_.-])/)?.[1] || null;
    let url = location.href;
    if (isOwn && /^\/user\/self\/?$/.test(location.pathname)) {
      const canonical = document.querySelector('link[rel="canonical"]')?.href;
      if (!canonical || !handle) return null;
      const owner = new URL(canonical);
      if (owner.origin !== location.origin || !/^\/user\/(?!self(?:\/|$))[A-Za-z0-9_-]+\/?$/.test(owner.pathname)) return null;
      url = owner.origin + owner.pathname.replace(/\/$/, '');
    }
    const token = '[0-9][0-9,，]*(?:\\.[0-9]+)?(?:\\s*[万亿kKmM])?\\+?';
    const number = value => clean(value).replace(/[,， ]/g, '').match(/^\d+(?:\.\d+)?[万亿kKmM]?\+?$/)?.[0];
    const labeledCounter = (selector, label) => [...document.querySelectorAll(selector)]
      .filter(node => node.checkVisibility() && headerNodes.some(parent => parent?.contains(node)))
      .flatMap(node => [node.getAttribute('aria-label'), ...(node.innerText || '').split('\n'), clean(node.innerText)])
      .map(value => number(value) || number(clean(value).match(new RegExp('^' + label + '\\s*[：:]?\\s*(' + token + ')$'))?.[1])
        || number(clean(value).match(new RegExp('^(' + token + ')\\s*' + label + '$'))?.[1])).find(Boolean);
    const stats = headers.map(value => value.match(new RegExp('关注\\s*(' + token + ')\\s*粉丝\\s*(' + token +
      ')\\s*获赞\\s*(' + token + ')')) || value.match(new RegExp('(' + token + ')\\s*关注\\s*(' + token +
      ')\\s*粉丝\\s*(' + token + ')\\s*获赞'))).find(Boolean);
    const workCount = [...document.querySelectorAll('[role="tab"], [data-e2e="user-tab-count"], [data-e2e="user-tab-item"]')].filter(
      node => node.checkVisibility()).map(node => {
      const tab = node.closest('[role="tab"]') || (node.dataset.e2e === 'user-tab-count' ? node.parentElement : node);
      return number(clean(tab?.innerText).match(new RegExp('^作品\\s*[（(]?\\s*(' + token + ')\\s*[）)]?$'))?.[1]);
    }).find(Boolean);
    const accountHeader = info || heading.closest('section, header');
    const avatar = accountHeader && [...accountHeader.querySelectorAll('[data-e2e*="avatar"] img, img[data-e2e*="avatar"], [class*="avatar" i] img, img[class*="avatar" i]')]
      .find(img => img.checkVisibility());
    const pageImage = document.querySelector('meta[property="og:type"][content="profile"]') &&
      document.querySelector('meta[property="og:image"]')?.content;
    const avatarUrl = avatar?.currentSrc || avatar?.src || pageImage;
    return { url, author: clean(heading.innerText).slice(0, 150), handle, ...(avatarUrl ? { avatar_url: avatarUrl } : {}),
      followers: labeledCounter('[data-e2e="user-info-fans"], [aria-label^="粉丝"]', '粉丝') || number(stats?.[2]),
      totalLikes: labeledCounter('[data-e2e="user-info-like"], [aria-label^="获赞"]', '获赞') || number(stats?.[3]),
      publicCount: workCount || headers.map(value => number(value.match(new RegExp('(?:^|\\s)作品\\s*[（(]?\\s*(' + token +
        ')(?=[）)\\s]|$)'))?.[1])).find(Boolean) };
  }, own);
  if (!profile) return null;
  if (limit && profile.publicCount !== '0') {
    await page.locator(ownWorkLinks).filter({ visible: true }).first().waitFor({ timeout: 5500 }).catch(() => {});
  }
  const known = new Map();
  let stalled = 0;
  const maxPasses = Math.min(65, Math.max(10, Math.ceil(limit / 10) + 4));
  for (let pass = 0; pass < maxPasses && stalled < 3 && known.size < limit; pass += 1) {
    const cards = await ownWorkCards(page, limit);
    const last = known.size;
    for (const card of cards) known.set(card.url, card);
    stalled = last === known.size ? stalled + 1 : 0;
    const count = /^\d+$/.test(profile.publicCount) ? Number(profile.publicCount) : null;
    if (known.size >= limit || stalled >= 3 || (count != null && known.size >= count)) break;
    await page.evaluate(() => {
      const container = document.scrollingElement;
      container?.scrollTo(0, container.scrollHeight);
    });
    await page.waitForTimeout(550);
  }
  const rows = [...known.values()].slice(0, limit);
  return { profile, rows, status: rows.length ? 'available' : 'empty',
    detail: rows.length ? `读取到 ${rows.length} 条当前页面可见作品；覆盖范围以平台显示为准`
      : '已读取主页名称，页面未提供可读取的公开作品列表' };
}

async function detailCard(page, job) {
  return page.evaluate(({ platform, headingSelector }) => {
    const clean = value => value?.replace(/\s+/g, ' ').trim() || '';
    const visible = selector => [...document.querySelectorAll(selector)].find(node => node.checkVisibility());
    const heading = platform === 'xiaohongshu' ? visible('#detail-title') || visible(headingSelector) : visible(headingSelector);
    if (!heading || !clean(heading.innerText)) return null;
    const area = heading.closest('article, main, section') || heading.parentElement?.parentElement;
    const body = clean(platform === 'douyin' ? document.body?.innerText : area?.parentElement?.innerText);
    const authorPanel = platform === 'douyin' ? visible('[data-e2e="user-info"]') : null;
    const author = platform === 'xiaohongshu'
      ? visible('.author-container a.username[href*="/user/profile/"], .author-container a.name[href*="/user/profile/"], .author-wrapper a.username[href*="/user/profile/"]')
      : [...(authorPanel?.querySelectorAll('a[href*="/user/"]') || [])]
        .find(node => node.checkVisibility() && !node.href.includes('/user/self') && clean(node.innerText));
    const findDates = text => [...text.matchAll(/(?:发布时间|发布于)\s*[：:]?\s*(20\d\d[-/.年]\d{1,2}[-/.月]\d{1,2})(?:日)?(?:\s+(\d\d:\d\d)(?::\d\d)?)?/g)];
    const primaryDate = platform === 'douyin' ? clean(visible('[data-e2e="detail-video-publish-time"]')?.innerText) : '';
    const dates = primaryDate ? findDates('发布时间：' + primaryDate.replace(/^(?:发布时间|发布于)\s*[：:]?\s*/, ''))
      : findDates(body);
    const published = dates.length === 1 ? dates[0] : null;
    let dateParts = published?.[1]?.match(/\d+/g) || null;
    let localTime = published?.[2] || null;
    const counters = { '点赞': 'likes', '评论': 'comments', '收藏': 'favorites', '分享': 'shares', '粉丝': 'followers' };
    const metrics = {};
    const count = text => text.replace(/(?<=\d)[,，](?=\d{3}(?:[,，]|$))/g, '')
      .match(/^\d+(?:(?:\.\d+)?[万亿kKmM])?\+?$/)?.[0];
    const controls = document.querySelectorAll('button[aria-label], [role="button"][aria-label]');
    for (const node of controls) {
      if (!node.checkVisibility()) continue;
      const label = clean(node.getAttribute('aria-label'));
      const match = label.match(/^(点赞|评论|收藏|分享)(?:数)?\s*[：:]?\s*(\d+(?:(?:\.\d+)?[万亿kKmM])?\+?)$/);
      if (match) metrics[counters[match[1]]] = match[2];
    }
    if (platform === 'douyin') {
      const markers = { likes: 'video-player-digg', comments: 'feed-comment-icon',
        favorites: 'video-player-collect', shares: 'video-player-share' };
      const field = marker => clean(visible(`[data-e2e="${marker}"]`)?.innerText);
      for (const [metric, marker] of Object.entries(markers)) {
        const value = count(field(marker));
        if (value) metrics[metric] = value;
      }
      // The current detail layout shows four icon counters beside the publication date.
      // Read this layout only when its share anchor, peer wrappers and SVGs all match.
      const share = visible('[data-e2e="detail-video-info"] [data-e2e="video-share-icon-container"]');
      const actions = share ? [...share.parentElement.children] : [];
      const actionClass = share && [...share.classList].find(name => actions.every(action => action.classList.contains(name)));
      if (actions.length === 4 && actions.at(-1) === share && actionClass &&
          actions.every(action => action.checkVisibility() && action.querySelector('svg'))) {
        ['likes', 'comments', 'favorites', 'shares'].forEach((metric, index) => {
          const value = count(clean(actions[index].innerText));
          if (value !== undefined) metrics[metric] ??= value;
        });
      }
      if (!metrics.comments && field(markers.comments) === '抢首评' && field('comment-list') === '暂无评论') {
        metrics.comments = '0';
      }
      const profileText = clean(authorPanel?.innerText);
      const creatorProfile = /^\/user\/(?!self(?:\/|$))/.test(location.pathname);
      const followerCount = (profileText || (creatorProfile ? body.slice(0, 500) : ''))
        .match(/粉丝\s*[：:]?\s*(\d+(?:(?:\.\d+)?[万亿kKmM])?\+?)/);
      if (followerCount) metrics.followers = followerCount[1];
    }
    if (platform === 'xiaohongshu') {
      const dateText = clean(visible('.note-content .publish-date, .note-content .bottom-container .date, #noteContainer .bottom-container .date')?.innerText);
      const exact = dateText.match(/^(?:发布于\s*)?(20\d\d)[-/.年](\d{1,2})[-/.月](\d{1,2})(?:日)?(?:\s+(\d{2}:\d{2}))?/);
      const relative = dateText.match(/^(?:发布于\s*)?(今天|昨天)(?:\s+(\d{2}:\d{2}))?/);
      if (exact) {
        dateParts = exact.slice(1, 4);
        localTime = exact[4] || null;
      } else if (relative) {
        const observed = Date.now() - (relative[1] === '昨天' ? 86400000 : 0);
        const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', year: 'numeric', month: 'numeric', day: 'numeric' }).formatToParts(observed);
        dateParts = ['year', 'month', 'day'].map(name => parts.find(part => part.type === name).value);
        localTime = relative[2] || null;
      }
      const actions = { likes: 'like-wrapper', favorites: 'collect-wrapper', comments: 'chat-wrapper', shares: 'share-wrapper' };
      for (const [metric, action] of Object.entries(actions)) {
        const value = count(clean(visible(`.interact-container .${action} .count, .interact-container .${action} .count-text`)?.innerText));
        if (value !== undefined) metrics[metric] ??= value;
      }
    }
    const visibleTitle = clean(heading.innerText);
    const pageTitle = clean(document.title).replace(/\s*[|｜–—-]\s*抖音$/, '');
    const title = pageTitle && visibleTitle.startsWith(pageTitle) ? pageTitle : visibleTitle;
    return {
      url: location.href,
      title: title.slice(0, 1500),
      author: author ? clean(author.innerText).replace(/\s+认证徽章$/, '').slice(0, 150) : null,
      author_url: author?.href || null,
      date: dateParts,
      time: localTime,
      metrics,
    };
  }, { platform: job.platform, headingSelector: detailTitle[job.platform] });
}

function xiaohongshuNote(url) {
  const target = new URL(url);
  if (target.origin !== 'https://www.xiaohongshu.com') return null;
  return target.pathname.match(/^\/(?:explore|search_result|discovery\/item)\/([a-f0-9]{24})\/?$/i)?.[1]?.toLowerCase();
}

async function xiaohongshuProfile(page, limit) {
  const address = new URL(page.url());
  if (address.origin !== 'https://www.xiaohongshu.com' || !/^\/user\/profile\/[a-f0-9]{24}\/?$/i.test(address.pathname)) return null;
  const name = page.locator('.user-info h1, .user-info .user-name, .user-profile .user-name').filter({ visible: true }).first();
  await name.waitFor({ timeout: 4500 }).catch(() => {});
  const author = await name.innerText({ timeout: 1000 }).catch(() => '');
  if (!author.trim()) return null;
  const works = '#userPageContainer .feeds-container a[href], .user-page .feeds-container section.note-item a[href]';
  await page.locator(works).filter({ visible: true }).first().waitFor({ timeout: 5500 }).catch(() => {});
  const cards = await searchCards(page, works, limit, null);
  const notes = new Map();
  for (const card of cards) {
    const id = xiaohongshuNote(card.url);
    if (id) notes.set(id, { ...card, url: 'https://www.xiaohongshu.com/explore/' + id });
  }
  const rows = [...notes.values()].slice(0, limit);
  return { profile: { author: author.trim().slice(0, 150), url: address.origin + address.pathname }, rows,
    status: rows.length ? 'available' : 'empty', detail: rows.length ? '已读取主页可见笔记' : '主页未返回可读取的公开笔记' };
}

async function openNoteCards(context, cards, limit) {
  const links = new Map();
  for (const card of cards) {
    const id = xiaohongshuNote(card.url);
    if (id && !links.has(id)) links.set(id, card);
  }
  const items = [...links].slice(0, limit);
  return Promise.all(items.map(async ([id, card], index) => {
    const url = `https://www.xiaohongshu.com/explore/${id}`;
    const result = { ...card, url };
    if (index >= 8) return result;
    // Follow the same first-party link normally offered in the search card. Only
    // return the canonical note URL, without temporary navigation parameters.
    const page = await inspect(context, { url: card.url, platform: 'xiaohongshu', operation: 'detail' }, 1, false).catch(() => null);
    const opened = page?.rows?.[0];
    return opened && xiaohongshuNote(opened.url) === id ? { ...opened, url, original: true } : result;
  }));
}

async function openDouyinOriginals(context, cards, saved) {
  const links = new Set();
  for (const value of [...cards.map(card => card.url), ...saved]) {
    try {
      const url = new URL(value);
      const work = url.pathname.match(/^\/(?:video|note)\/\d{5,24}/)?.[0];
      if (url.origin === 'https://www.douyin.com' && work && [work, work + '/'].includes(url.pathname)) {
        links.add(url.origin + work);
      }
    } catch { /* Ignore invalid links. */ }
    if (links.size >= 12) break;
  }
  const jobs = [...links].map(url => ({ url, platform: 'douyin', operation: 'detail',
    provider: '抖音原帖 · Playwright', followup: true }));
  const pages = [];
  for (let start = 0; start < jobs.length; start += 4) {
    const batch = await Promise.all(jobs.slice(start, start + 4).map(job =>
      inspect(context, job, 1, false).catch(() => ({ ...job, status: 'unavailable', rows: [] }))));
    pages.push(...batch);
    if (batch.every(page => page.status === 'blocked')) break;
  }
  return pages;
}

async function inspect(context, job, limit, verify) {
  const page = await context.newPage();
  const output = { ...job, status: 'unavailable', rows: [] };
  try {
    if (verify) await page.bringToFront();
    let http;
    try {
      http = (await page.goto(job.url, { waitUntil: 'domcontentloaded', timeout: 9500 }))?.status();
    } catch (error) {
      if (error.name !== 'TimeoutError') {
        return { ...output, detail: 'Playwright 导航失败，未读取页面' };
      }
    }
    const modeLinks = nativeLinks[job.platform];
    const nativeSelector = job.mode === 'both' ? [modeLinks?.works, modeLinks?.creators].join(',') : modeLinks?.[job.mode];
    const engine = job.operation === 'index' ? searchEngines[job.provider || 'Bing'] : null;
    const selector = ['native', 'topic'].includes(job.operation) ? nativeSelector
      : engine ? engine.cards : detailTitle[job.platform];
    const content = page.locator(selector).filter({ visible: true }).first();
    await content.waitFor({ state: 'visible', timeout: 5500 }).catch(() => {});
    const readText = () => page.locator('body').innerText({ timeout: 1500 }).catch(() => '');
    const issue = async (status, text) => accessIssue(status, await page.title().catch(() => '') + ' ' + text.slice(0, 650));
    let visibleText = await readText();
    let restriction = await issue(http, visibleText);
    if (verify && restriction && /验证码|验证/.test(restriction)) {
      await page.bringToFront();
      activateVerificationBrowser();
      const end = Date.now() + verificationWaitMs;
      while (!page.isClosed() && Date.now() < end) {
        await page.waitForTimeout(1300).catch(() => {});
        visibleText = await readText();
        restriction = await issue(undefined, visibleText);
        if (!restriction && (await content.isVisible().catch(() => false) || /没有找到|未找到相关|无搜索结果/.test(visibleText))) break;
      }
      if (page.isClosed()) return { ...output, status: 'blocked', detail: '人工验证窗口已关闭。' };
      if (Date.now() >= end) return { ...output, status: 'blocked', detail: '等待结束，平台未返回可读的页面。' };
    }
    if (restriction) return { ...output, status: 'blocked', detail: restriction };
    if (job.operation === 'profile') {
      const found = job.platform === 'xiaohongshu' ? await xiaohongshuProfile(page, limit) : await creatorProfile(page, limit);
      return found ? { ...output, ...found }
        : { ...output, detail: '未读取到该作者的主页。' };
    }
    if (job.operation === 'detail') {
      if (job.platform === 'douyin') {
        await page.locator('[data-e2e="detail-video-publish-time"], [data-e2e="video-player-digg"]').first()
          .waitFor({ state: 'visible', timeout: 1800 }).catch(() => {});
      }
      const result = await detailCard(page, job);
      return result ? { ...output, status: 'available', rows: [result] }
        : { ...output, detail: '未等到公开作品标题或正文' };
    }
    const cards = job.operation === 'native' && job.mode === 'works' && job.platform === 'douyin'
      ? await douyinSearchCards(page, selector, limit)
      : await searchCards(page, selector, limit, engine, job.operation === 'topic');
    const rows = job.operation === 'native' && job.platform === 'xiaohongshu' && job.mode === 'works'
      ? await openNoteCards(context, cards, limit) : cards;
    // Keep the manually verified search page and its context alive while checking originals.
    const originals = verify && job.operation === 'native' && job.platform === 'douyin' && job.mode === 'works'
      ? await openDouyinOriginals(context, rows, job.savedOriginals || []) : [];
    if (rows.length) return { ...output, status: 'available', rows, originals };
    const empty = /没有找到|未找到相关|没有相关|无搜索结果|未搜索到|no results found/i.test(visibleText);
    return { ...output, status: empty ? 'empty' : 'unavailable', originals,
      detail: empty ? '页面明确显示没有匹配结果' : '页面没有返回可读取的搜索结果卡片' };
  } finally {
    await page.close();
  }
}

async function main() {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  if (input.connect) {
    const context = await openBrowser(true, input.storage);
    const closed = context.waitForEvent('close', { timeout: 0 });
    const page = context.pages()[0] || await context.newPage();
    const finish = () => context.close().catch(() => {});
    const windowCheck = setInterval(() => {
      if (!context.pages().length) finish();
    }, 400);
    process.once('SIGTERM', finish);
    await page.goto('https://www.douyin.com/', { waitUntil: 'domcontentloaded', timeout: 15000 }).catch(() => {});
    const expiration = setTimeout(finish, 10 * 60 * 1000);
    try {
      await closed;
    } finally {
      clearTimeout(expiration);
      clearInterval(windowCheck);
      process.removeListener('SIGTERM', finish);
    }
    return { closed: true };
  }
  const contextOptions = input.verify ? { viewport: null } : {};
  let browser;
  try {
    browser = await openBrowser(input.headed, input.storage, contextOptions);
  } catch (error) {
    const failure = error.message.split('\n')[0].slice(0, 190);
    return { pages: input.jobs.map(job => ({ ...job, rows: [], status: 'unavailable', detail: failure })) };
  }
  try {
    const context = input.storage ? browser : await browser.newContext({ locale: 'zh-CN', acceptDownloads: false, ...contextOptions });
    if (input.verify) await openDragCheck(context).catch(() => {});
    const pages = await Promise.all(input.jobs.map(job => inspect(context, job, input.limit, input.verify)
      .catch(() => ({ ...job, rows: [], status: 'unavailable', detail: 'Playwright 未能读取页面' }))));
    if (input.verify && input.storage) {
      const opened = pages.filter(page => ['available', 'empty'].includes(page.status));
      if (opened.some(page => page.platform === 'douyin')) await saveDouyinSession(context, input.storage).catch(() => {});
      if (opened.some(page => page.platform === 'xiaohongshu')) await saveXiaohongshuSession(context, input.storage).catch(() => {});
    }
    return { pages: pages.flatMap(({ originals, ...opened }) => [opened, ...(originals || [])]) };
  } finally {
    await browser.close();
  }
}

if (require.main === module) {
  main().then(result => process.stdout.write(JSON.stringify(result))).catch(error => {
    process.stderr.write(error.message.split('\n')[0]);
    process.exitCode = 1;
  });
}

module.exports = { openBrowser, openDragCheck, creatorProfile, detailCard, accessIssue, saveDouyinSession, saveXiaohongshuSession };
