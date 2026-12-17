// Use Douyin's visible site sign-in and read only pages available in that browser session.
const fs = require('node:fs');
const { openBrowser, creatorProfile, detailCard, accessIssue, saveDouyinSession } = require('./studio_playwright.cjs');

const CREATOR = 'https://creator.douyin.com';
const SITE = 'https://www.douyin.com';
const loginSurface = '#douyin_login_comp_scan_code_qrcode, #douyin_login_comp_scan_code_container, [data-e2e="login-panel"]';
const expiryPattern = /二维码.{0,6}(已失效|过期)|刷新二维码|二维码失效/;
const scopedNavigation = {
  management: /^(内容管理|作品管理)$/,
  works: /^(作品管理|内容管理|作品数据|作品分析)$/,
  data: /^(数据中心|数据分析|账号数据)$/,
  items: /^(作品数据|作品分析|视频数据|作品列表)$/,
  account: /^(账号设置|我的账号|账号资料|个人资料)$/,
};
const limits = { login: 280000, synchronize: 71000, check: 23000 };
const metrics = {
  views: ['播放', '播放量', '播放次数', '播放数', '浏览量', '观看量', '总播放量', '累计播放量', '作品播放量', '视频播放量'],
  reads: ['阅读', '阅读量', '阅读次数'],
  likes: ['点赞量', '点赞数', '点赞', '获赞数', '获赞量', '累计获赞', '总点赞数'],
  comments: ['评论量', '评论数', '评论', '总评论数'],
  shares: ['分享量', '分享数', '分享', '转发量', '转发数', '转发', '总分享数'],
  favorites: ['收藏量', '收藏数', '收藏', '总收藏数'],
  followers: ['粉丝总量', '粉丝总数', '粉丝数', '粉丝量'],
  new_followers: ['新增粉丝', '新增粉丝数', '净增粉丝', '吸粉量'],
  completion_rate: ['完播率', '播放完成率'],
  two_second_bounce_rate: ['2秒跳出率', '2s跳出率', '2秒划走率'],
  five_second_completion_rate: ['5秒完播率', '5s完播率', '5秒播放完成率'],
  average_watch_seconds: ['平均播放时长', '平均观看时长'],
  click_through_rate: ['封面点击率', '点击率'],
  videoCount: ['视频总数', '已发布视频', '视频作品数', '已发布视频数', '视频数'],
  publicCount: ['已发布作品', '已发布作品数', '作品总数', '作品数量'],
};

function origin(url) {
  try { return new URL(url).origin; } catch { return ''; }
}

function officialPortal(page) {
  return origin(page.url()) === CREATOR && /^\/creator-micro(?:\/|$)/.test(new URL(page.url()).pathname);
}

function workId(address, dashboard = false) {
  if (origin(address) !== (dashboard ? CREATOR : SITE)) return null;
  const path = new URL(address).pathname;
  const pattern = dashboard ? /^\/creator-micro\/work-management\/work-detail\/(\d{5,24})\/?$/ : /^\/(?:video|note)\/(\d{5,24})\/?$/;
  return path.match(pattern)?.[1] || null;
}

function report(status, fields = {}) {
  process.stdout.write(JSON.stringify({ status, ...fields }) + '\n');
}

async function portalIsReady(page) {
  if (!officialPortal(page)) return false;
  return page.evaluate(({ works, data }) => {
    const exact = (elements, pattern) => [...elements].some(el => el.checkVisibility()
      && pattern.test(el.innerText?.trim() || el.getAttribute('aria-label') || ''));
    const nav = document.querySelectorAll('a, button, [role=menuitem], [role=tab], [class*="menu-item"], [class*="menuItem"]');
    const needsLogin = [...document.querySelectorAll('input[type=password], #douyin_login_comp_scan_code_container')]
      .some(el => el.checkVisibility());
    const portalLinks = (document.body?.innerText || '').split('\n').slice(0, 110)
      .map(line => line.trim()).filter(line => /^(作品管理|内容管理|数据中心|数据分析|发布作品|创作首页|互动管理)$/.test(line));
    return !needsLogin && (exact(nav, works) || exact(nav, data) || new Set(portalLinks).size >= 2);
  }, { works: scopedNavigation.works, data: scopedNavigation.data }).catch(() => false);
}

function classifyWebState({ challenge, login, text = '', accountControl = false }) {
  if (challenge) return 'verification';
  if (login) {
    if (/扫码成功|已扫码|请在手机.*确认|请回到.*确认/.test(text)) return 'confirm';
    if (expiryPattern.test(text)) return 'refresh_code';
    return 'scan';
  }
  return accountControl ? 'account_visible' : 'window';
}

function hasWebSession(cookies) {
  const names = new Set(cookies.filter(cookie => cookie.value
    && (cookie.expires === -1 || cookie.expires * 1000 > Date.now())).map(cookie => cookie.name));
  return (names.has('sessionid') || names.has('sessionid_ss'))
    && (names.has('uid_tt') || names.has('uid_tt_ss') || names.has('sid_tt') || names.has('sid_guard'));
}

async function webState(page) {
  if (page.isClosed() || origin(page.url()) !== SITE) return 'window';
  const title = await page.title().catch(() => '');
  const challenge = /验证码中间页|安全验证|访问受限/.test(title)
    || page.frames().some(frame => origin(frame.url()) === 'https://rmc.bytedance.com');
  if (challenge) return 'verification';
  const observed = await page.evaluate((selector) => {
    const visible = el => el.checkVisibility({ checkVisibilityCSS: true, checkOpacity: true });
    const scan = [...document.querySelectorAll(selector)].find(visible);
    const dialog = scan?.closest('[role=dialog], #douyin_login_comp_scan_code_login_content, #douyin_login_comp_scan_code') || scan;
    const exact = new Set(['扫码登录', '扫码成功', '已扫码']);
    const label = [...document.querySelectorAll('[role=dialog] button,[role=dialog] span, [class*="login"] span, [class*="login"] button')]
      .find(node => visible(node) && exact.has(node.innerText?.trim()));
    const user = [...document.querySelectorAll('header a[href*="/user/"], [data-e2e="user-avatar"], [data-e2e="top-user-avatar"], [data-e2e="user-info"]')]
      .some(visible);
    return { login: Boolean(scan || label), text: dialog?.innerText || label?.innerText || '', accountControl: user };
  }, loginSurface).catch(() => ({ login: false }));
  return classifyWebState({ challenge, ...observed });
}

async function openWebLogin(page) {
  if (page.isClosed() || origin(page.url()) !== SITE) return false;
  const label = /^(登录|立即登录|去登录|登录抖音|点击登录)$/;
  const control = page.getByRole('button', { name: label }).or(page.getByRole('link', { name: label }))
    .or(page.locator('[data-e2e="login-button"],[data-e2e="top-login-button"],header [role=button]').filter({ hasText: label }))
    .or(page.getByText(label)).filter({ visible: true }).first();
  return control.click({ timeout: 1100 }).then(() => true).catch(() => false);
}

async function loggedInMenu(page) {
  if (page.isClosed() || origin(page.url()) !== SITE) return false;
  const logout = page.getByRole('menuitem', { name: /^(退出登录|退出账号)$/ })
    .or(page.getByRole('button', { name: /^(退出登录|退出账号)$/ }))
    .or(page.locator('header,[data-e2e="top-user-menu"],[data-e2e="web-nav-user-info"]')
      .getByText(/^(退出登录|退出账号)$/, { exact: true })).filter({ visible: true }).first();
  if (await logout.isVisible().catch(() => false)) return true;
  const avatar = page.locator('[data-e2e="top-user-avatar"],[data-e2e="web-nav-user-info"],header [aria-haspopup="menu"]')
    .filter({ visible: true }).first();
  if (!await avatar.isVisible().catch(() => false)) return false;
  await avatar.hover({ timeout: 1100 }).catch(() => {});
  return logout.waitFor({ state: 'visible', timeout: 1400 }).then(() => true).catch(() => false);
}

async function accountMenu(page) {
  const trigger = page.getByRole('button', { name: /^(用户菜单|个人菜单|账号菜单|个人中心|账号设置)$/ })
    .or(page.locator('header [aria-haspopup=menu],[role=banner] [aria-haspopup=menu]')).filter({ visible: true }).first();
  if (await trigger.isVisible().catch(() => false)) {
    await trigger.click({ timeout: 3000 }).catch(() => {});
  }
}

async function creatorSnapshot(page) {
  return page.evaluate((names) => {
    const tidy = text => (text || '').replace(/[\u00a0\s]+/g, ' ').trim();
    const display = el => el?.checkVisibility() || false;
    const count = raw => tidy(raw).replace(/[,，]/g, '')
      .match(/^\d+(?:(?:\.\d+)?[万亿kKmM])?\+?$/)?.[0] || null;
    const metricValue = (key, raw) => {
      const text = tidy(raw).replace(/[,，]/g, '').replace(/％/g, '%');
      if (key === 'average_watch_seconds') return text.match(/^(?:\d+(?:\.\d+)?\s*(?:秒|s)?|\d{1,2}:\d{2})$/)?.[0] || null;
      if (key.endsWith('_rate')) return text.match(/^\d+(?:\.\d+)?\s*%$/)?.[0] || null;
      return count(raw);
    };
    const namesByLabel = Object.fromEntries(Object.entries(names).flatMap(([key, labels]) => labels.map(label => [label, key])));
    const keyOf = label => namesByLabel[tidy(label).replace(/[：:]$/, '')];
    const pageText = document.body?.innerText || '';
    const landing = /抖音创作者的一站式创作与服务平台/.test(pageText);
    if (landing) return { profile: {}, overview: {}, rows: [], period: null };
    const scopes = [...document.querySelectorAll(
      'header, [role=banner], [class*="user-info"], [class*="userInfo"], [class*="accountInfo"], [role=menu]')]
      .filter(display);
    const pageHeading = [...document.querySelectorAll('h1,h2,[role=heading]')].find(el => display(el)
      && /^(账号资料|账号设置|我的账号|个人资料)$/.test(tidy(el.innerText)));
    if (pageHeading) scopes.push(pageHeading.closest('main,section,article') || pageHeading.parentElement);
    const nameSelectors = '[data-e2e*="nickname"], [data-testid*="nickname"], [class*="nickname"], [class*="nickName"], [class*="user-name"], [class*="userName"], [class*="account-name"]';
    const profile = {};
    for (const area of scopes.filter(Boolean)) {
      const text = area.innerText || '';
      const labeledHandle = [...area.querySelectorAll('input')].find(el => display(el)
        && ([el.getAttribute('aria-label'), el.placeholder, ...[...el.labels || []].map(label => label.innerText)]
          .some(label => /^(抖音号|抖音账号)$/.test(tidy(label)))));
      const handle = text.match(/抖音号\s*[：:]?\s*([A-Za-z0-9_.-]{2,64})(?![A-Za-z0-9_.-])/)?.[1] || labeledHandle?.value;
      const named = [...area.querySelectorAll(nameSelectors)].find(el => display(el) && tidy(el.innerText));
      const labeledName = [...area.querySelectorAll('input')].find(el => display(el)
        && ([el.getAttribute('aria-label'), el.placeholder, ...[...el.labels || []].map(label => label.innerText)]
          .some(label => /^(昵称|账号昵称)$/.test(tidy(label)))));
      const labeled = text.match(/(?:昵称|账号昵称)\s*[：:]\s*([^\n]{1,80})/)?.[1] || labeledName?.value;
      const avatar = [...area.querySelectorAll('img')].find(el => display(el)
        && /avatar|head-portrait|portrait|头像/i.test([el.alt, el.className, el.parentElement?.className].join(' ')));
      const avatarName = tidy(avatar?.alt) && !/^(头像|用户头像|抖音|默认头像|avatar)$/.test(tidy(avatar.alt)) ? tidy(avatar.alt) : '';
      const link = [...area.querySelectorAll('a[href*="/user/"]')].find(el => {
        try {
          const u = new URL(el.href);
          return display(el) && u.origin === 'https://www.douyin.com'
            && /^\/user\/(?!self(?:\/|$))[a-zA-Z0-9_-]+\/?$/.test(u.pathname)
            && /^(个人主页|抖音主页|我的主页|查看主页)$/.test(tidy(el.innerText || el.getAttribute('aria-label')));
        } catch { return false; }
      });
      if (named || labeled || avatarName) profile.author ||= tidy(labeled || named?.innerText || avatarName).slice(0, 100);
      if (avatar && (handle || link || named || labeled)) profile.avatar_url ||= avatar.currentSrc || avatar.src;
      if (handle) profile.handle ||= handle;
      if (link) profile.url ||= link.href;
    }

    const overview = {};
    // Pair an exact metric label with a number inside its own card. Ignore tables and charts here.
    const labelNodes = document.querySelectorAll('dt, span, p, div, [data-e2e], [aria-label]');
    for (const node of labelNodes) {
      if (!display(node) || node.closest('table,[role=table],[role=grid],[role=row]')) continue;
      const key = keyOf(node.innerText);
      if (!key || node.childElementCount > 1) continue;
      const nearby = [node.nextElementSibling, node.parentElement?.nextElementSibling,
        ...Array.from(node.parentElement?.children || [])];
      const numbers = [...new Set(nearby.filter(display).map(el => metricValue(key, el.innerText)).filter(Boolean))];
      if (numbers.length === 1) {
        overview[key] ||= numbers[0];
      }
    }
    const explicitFollowers = scopes.filter(Boolean).map(area => (area.innerText || '').match(
      /(?:粉丝总数|粉丝数|粉丝量)\s*[：:]?\s*(\d+(?:\.\d+[万亿])?[万亿]?)/)?.[1]).find(Boolean);
    if (explicitFollowers) profile.followers = explicitFollowers;
    if (overview.videoCount) profile.videoCount = overview.videoCount;
    if (overview.publicCount) profile.publicCount = overview.publicCount;
    const period = [...document.querySelectorAll('[aria-selected=true],[aria-pressed=true],input[readonly]')]
      .filter(display).map(el => tidy(el.value || el.innerText))
      .find(label => /^近?\s*\d{1,2}\s*天$|20\d{2}[-/]\d{1,2}[-/]\d{1,2}.*20\d{2}[-/]\d{1,2}[-/]\d{1,2}/.test(label)) || null;

    function workLink(node) {
      for (const anchor of node.querySelectorAll('a[href]')) {
        try {
          if (!display(anchor)) continue;
          const url = new URL(anchor.href);
          const direct = /^\/(video|note)\/(\d{10,24})\/?$/.exec(url.pathname);
          if (url.origin === 'https://www.douyin.com' && direct) return url.origin + url.pathname.replace(/\/$/, '');
          if (url.origin !== 'https://creator.douyin.com') continue;
          const id = ['item_id', 'aweme_id', 'video_id'].map(key => url.searchParams.get(key))
            .find(value => /^\d{16,24}$/.test(value || ''));
          if (id) return 'https://www.douyin.com/video/' + id;
        } catch { /* Ignore unrelated links. */ }
      }
      return null;
    }
    const datePattern = /20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}(?:日)?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?/;
    const rows = [];
    for (const table of document.querySelectorAll('table,[role=table],[role=grid]')) {
      if (!display(table)) continue;
      const titles = [...table.querySelectorAll('thead th,[role=columnheader]')].filter(display)
        .map(th => tidy(th.innerText));
      const columns = titles.map(keyOf);
      const workColumn = titles.findIndex(label => /^(作品|作品名称|作品信息|作品标题|内容|视频|视频标题)$/.test(label));
      if (workColumn < 0 || !columns.some(Boolean)) continue;
      for (const tr of table.querySelectorAll('tbody tr,[role=row]')) {
        if (!display(tr)) continue;
        const cells = [...tr.querySelectorAll('td,[role=cell],[role=gridcell]')].filter(display);
        if (!cells[workColumn] || cells.length !== titles.length) continue;
        const workCell = cells[workColumn];
        const firstLine = (workCell.innerText || '').split('\n').map(tidy)
          .find(line => line && !datePattern.test(line));
        const title = tidy(workCell.querySelector('[title]')?.getAttribute('title') || firstLine).slice(0, 450);
        const url = workLink(tr);
        const published = (tr.innerText || '').match(datePattern)?.[0]?.replace(/[.]/g, '-') || null;
        if (!url && (!title || !published)) continue;
        const counters = {};
        for (let i = 0; i < columns.length; i += 1) {
          if (!columns[i]) continue;
          const value = metricValue(columns[i], cells[i].innerText);
          if (value != null) counters[columns[i]] = value;
        }
        rows.push({ url, title, published, metrics: counters, period });
        if (rows.length >= 100) break;
      }
      if (rows.length >= 100) break;
    }
    if (!rows.length) {
      for (const card of document.querySelectorAll(
        '[data-e2e*="work-item"],[data-testid*="work-item"],[data-e2e*="video-item"],[class*="workItem"],[class*="videoItem"],[class*="work-card"]')) {
        if (!display(card)) continue;
        const text = card.innerText || '';
        const published = text.match(datePattern)?.[0]?.replace(/[.]/g, '-') || null;
        const titleElement = [...card.querySelectorAll('h2,h3,a[title],[class*="title"],[data-e2e*="title"]')]
          .find(el => display(el) && !el.closest('button'));
        const title = tidy(titleElement?.getAttribute('title') || titleElement?.innerText).slice(0, 450);
        const url = workLink(card);
        if (!url && (!title || !published)) continue;
        const counters = {};
        const lines = text.split('\n').map(tidy).filter(Boolean);
        for (let i = 0; i < lines.length; i += 1) {
          const label = lines[i].match(/^(.{2,12}?)\s*[：:]\s*(.+)$/);
          const key = keyOf(label?.[1] || lines[i]);
          if (!key) continue;
          const value = metricValue(key, label?.[2] || lines[i + 1]);
          if (value != null) counters[key] = value;
        }
        if (Object.keys(counters).length) rows.push({ url, title, published, metrics: counters, period });
        if (rows.length >= 100) break;
      }
    }
    const metricCount = Object.fromEntries(Object.entries(overview).filter(([key]) =>
      !['videoCount', 'publicCount'].includes(key)));
    return { profile, overview: metricCount, rows: rows.slice(0, 100), period };
  }, metrics);
}

async function visibleNav(page, pattern) {
  if (!officialPortal(page)) return false;
  const candidates = page.getByRole('link', { name: pattern }).or(page.getByRole('tab', { name: pattern }))
    .or(page.getByRole('menuitem', { name: pattern })).or(page.getByText(pattern)).filter({ visible: true });
  const items = await candidates.all();
  for (const item of items.slice(0, 3)) {
    const href = await item.getAttribute('href').catch(() => null);
    if (href && origin(new URL(href, CREATOR).href) !== CREATOR) continue;
    const clicked = await item.click({ timeout: 2500 }).then(() => true).catch(() => false);
    if (clicked) return true;
  }
  return false;
}

function uniqueRows(groups) {
  const found = new Map();
  for (const row of groups) {
    const key = row.url || [row.title, row.published].join('|');
    if (!found.has(key) || Object.keys(row.metrics).length > Object.keys(found.get(key).metrics).length) {
      found.set(key, row);
    }
  }
  return [...found.values()];
}

async function publicSelf(context, collect = false, foreground = null) {
  const page = await context.newPage();
  try {
    if (foreground && !foreground.isClosed()) await foreground.bringToFront().catch(() => {});
    const response = await page.goto(SITE + '/user/self', {
      waitUntil: 'domcontentloaded', timeout: 14000,
    });
    if (origin(page.url()) !== SITE) return { detail: '抖音站内未打开个人主页。' };
    await page.locator('[data-e2e="user-info"] h1, [data-e2e="user-info"] h2, [data-e2e="user-info"] [data-e2e="user-title"]')
      .or(page.getByText('请先登录', { exact: true })).filter({ visible: true }).first()
      .waitFor({ timeout: collect ? 11500 : 4800 }).catch(() => {});
    const state = await webState(page);
    const access = accessIssue(response?.status(), await page.title());
    if (state === 'verification') return { blocked: true, detail: '抖音个人主页要求安全验证。' };
    if (['scan', 'confirm', 'refresh_code'].includes(state)) {
      return { loginRequired: true, detail: '抖音网页要求重新登录。' };
    }
    if (response?.status() === 401) return { loginRequired: true, detail: '抖音网页会话已失效，请重新扫码。' };
    if (access) return { blocked: true, detail: access };
    if (!hasWebSession(await context.cookies(SITE))) {
      const loginPrompt = await page.getByText(/^(登录|请先登录)$/, { exact: true }).filter({ visible: true }).first().isVisible();
      return { loginRequired: loginPrompt, detail: loginPrompt ? '抖音网页要求重新登录。' : '当前页面未确认抖音登录会话。' };
    }
    const path = new URL(page.url()).pathname;
    if (!/^\/user\/[A-Za-z0-9_-]+\/?$/.test(path)) return { detail: '抖音站内没有返回可确认的个人主页。' };
    if (/^\/user\/self\/?$/.test(path)) {
      await page.waitForFunction(() => {
        const info = document.querySelector('[data-e2e="user-info"]');
        const canonical = document.querySelector('link[rel="canonical"]')?.href;
        return canonical && /^https:\/\/www\.douyin\.com\/user\/(?!self(?:[/?#]|$))[-\w]+/.test(canonical)
          && /抖音号\s*[：:]\s*[-\w.]+/.test(info?.innerText || '');
      }, undefined, { timeout: collect ? 5200 : 3200 }).catch(() => {});
    }
    const result = await creatorProfile(page, collect ? 100 : 0, true);
    const profile = result?.profile;
    if (!profile) return { detail: '抖音网页会话有效，但个人主页尚未返回可核对的账号资料。' };
    if (!collect) return { authenticated: true, profile, rows: [] };
    const rows = (result?.rows || []).map(row => ({ url: row.url, title: row.title, metrics: {} }));
    // Open a small batch of real public works when the dashboard has no corresponding metrics.
    const checked = await Promise.all(rows.slice(0, 6).map(async row => {
      if (!profile.url || origin(row.url) !== SITE || !/^\/(video|note)\/\d+\/?$/.test(new URL(row.url).pathname)) return null;
      const tab = await context.newPage();
      try {
        await tab.goto(row.url, { waitUntil: 'domcontentloaded', timeout: 8000 });
        await tab.locator('[data-e2e="detail-video-publish-time"], [data-e2e="video-player-digg"]')
          .filter({ visible: true }).first().waitFor({ timeout: 6800 }).catch(() => {});
        if (origin(tab.url()) !== SITE) return null;
        const record = await detailCard(tab, { platform: 'douyin' });
        if (!record) return null;
        const cleanUrl = address => origin(address) === SITE && new URL(address).pathname.replace(/\/$/, '');
        if (cleanUrl(record.url) !== cleanUrl(row.url) || cleanUrl(record.author_url) !== cleanUrl(profile.url)) return null;
        const day = record.date?.map((part, i) => String(part).padStart(i ? 2 : 4, '0')).join('-');
        return { ...row, title: record.title, metrics: record.metrics,
          published: day && (record.time ? day + ' ' + record.time : day) };
      } catch { return null; }
      finally { await tab.close().catch(() => {}); }
    }));
    const details = new Map(checked.filter(Boolean).map(row => [row.url, row]));
    return { authenticated: true, profile, rows: rows.map(row => details.get(row.url) || row), notice: result.detail };
  } catch {
    return { detail: '抖音站内个人主页没有完成加载。' };
  } finally {
    await page.close().catch(() => {});
  }
}

async function previewWorkId(page, card) {
  const title = card.locator('button[class*="creator-work-card__title-"]').first();
  const opened = page.waitForEvent('popup', { timeout: 2900 }).catch(() => null);
  await title.click({ timeout: 1750 }).catch(() => {});
  const preview = await opened;
  if (!preview) return null;
  try {
    await preview.waitForURL(url => Boolean(workId(url.href, true)), { waitUntil: 'commit', timeout: 3000 }).catch(() => {});
    return workId(preview.url(), true);
  } finally {
    await preview.close().catch(() => {});
  }
}

async function managedWorks(page, publicRows, deadline) {
  if (!await visibleNav(page, scopedNavigation.management)) return null;
  const cards = page.locator('article[class*="creator-work-card-"]').filter({ visible: true });
  await cards.first().waitFor({ timeout: 8500 }).catch(() => {});
  if (origin(page.url()) !== CREATOR || new URL(page.url()).pathname !== '/creator-micro/content/manage') return null;
  const publicById = new Map(publicRows.map(row => [workId(row.url), row]).filter(([id]) => id));
  const rows = new Map();
  let ownerMatched = false;
  let checked = 0;
  for (let pass = 0; pass < 10 && rows.size < 300; pass += 1) {
    const found = await cards.evaluateAll((elements, names) => {
      const key = Object.fromEntries(Object.entries(names).flatMap(([name, labels]) => labels.map(label => [label, name])));
      const clean = value => (value || '').replace(/\s+/g, ' ').trim();
      return elements.map((card, index) => {
        const title = clean(card.querySelector('[class*="creator-work-card__title-"]')?.innerText).slice(0, 1500);
        const date = card.querySelector('[class*="creator-work-card__publish-"]')?.innerText || '';
        const published = date.match(/20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}(?:日)?\s+\d{1,2}:\d{2}(?::\d{2})?/)?.[0]?.replace(/[.]/g, '-');
        const visibility = date.split('\n').map(clean).find(line => ['私密', '仅自己可见', '公开', '仅朋友可见', '朋友可见'].includes(line));
        const values = {};
        for (const label of card.querySelectorAll('[class*="metric-label-"]')) {
          const name = key[clean(label.innerText)];
          const value = clean(label.parentElement.querySelector('[class*="metric-value-"]')?.innerText).replace(/[,，]/g, '').replace(/％/g, '%');
          if (!name) continue;
          const pattern = name === 'average_watch_seconds' ? /^(?:\d+(?:\.\d+)?\s*(?:秒|s)?|\d{1,2}:\d{2})$/
            : name.endsWith('_rate') ? /^\d+(?:\.\d+)?\s*%$/ : /^[-+]?\d+(?:\.\d+)?(?:[万亿kKmM])?\+?$/;
          if (pattern.test(value)) values[name] = value;
        }
        return { index, title, published, visibility, metrics: values };
      }).filter(row => row.title && row.published);
    }, metrics);
    const before = rows.size;
    for (const { index, ...row } of found) {
      const key = JSON.stringify([row.published, row.title]);
      if (rows.has(key) || rows.size === 300) continue;
      const isPrivate = ['私密', '仅自己可见'].includes(row.visibility);
      if (!isPrivate && checked < 12 && Date.now() + 5000 < deadline) {
        checked += 1;
        row.work_id = await previewWorkId(page, cards.nth(index));
        const publishedWork = publicById.get(row.work_id);
        if (publishedWork) {
          ownerMatched = true;
          row.url = publishedWork.url;
          row.visibility ||= '公开';
        }
      }
      rows.set(key, row);
    }
    const end = await page.getByText('没有更多作品', { exact: true }).filter({ visible: true }).first().isVisible();
    if (end || rows.size === before || Date.now() >= deadline) break;
    const scroll = page.locator('[class*="list-scroll-"]').filter({ visible: true }).first();
    if (await scroll.isVisible()) await scroll.evaluate(el => el.scrollTo(0, el.scrollHeight));
    await page.evaluate(() => document.scrollingElement?.scrollTo(0, document.scrollingElement.scrollHeight));
    await page.waitForTimeout(700);
  }
  return { dashboard: [...rows.values()], ownerMatched };
}

async function creatorMetrics(page, deadline) {
  const profile = {};
  let overview = {};
  let period = null;
  const dashboard = [];
  function merge(snapshot) {
    for (const [key, value] of Object.entries(snapshot.profile)) {
      if (value) profile[key] ||= value;
    }
    if (snapshot.period || !period) {
      if (Object.keys(snapshot.overview).length && (snapshot.period !== period || !Object.keys(overview).length)) {
        overview = snapshot.overview;
        period = snapshot.period;
      }
    }
    for (const row of snapshot.rows) dashboard.push(row);
  }
  await accountMenu(page);
  merge(await creatorSnapshot(page));
  if ((!profile.handle || !profile.author) && await visibleNav(page, scopedNavigation.account)) {
    await page.waitForLoadState('domcontentloaded').catch(() => {});
    await page.getByText(/^(抖音号|昵称|账号昵称)[：:]?$/).first().waitFor({ timeout: 3500 }).catch(() => {});
    if (officialPortal(page)) merge(await creatorSnapshot(page));
  }
  if (await visibleNav(page, scopedNavigation.data)) {
    await page.getByText(/^(数据概览|播放量|作品分析|作品数据)$/).first().waitFor({ timeout: 6500 }).catch(() => {});
    if (officialPortal(page)) merge(await creatorSnapshot(page));
  }
  if (await visibleNav(page, scopedNavigation.items) || await visibleNav(page, scopedNavigation.works)) {
    await page.locator('table,[role=table],[role=grid]').first().waitFor({ timeout: 5500 }).catch(() => {});
    if (officialPortal(page)) {
      for (let pass = 0; pass < 6 && Date.now() < deadline; pass += 1) {
        const snapshot = await creatorSnapshot(page);
        merge(snapshot);
        const next = page.getByRole('button', { name: /^(下一页|Next page)$/i }).filter({ visible: true }).first();
        if (!snapshot.rows.length || pass === 5 || dashboard.length >= 300 || !await next.isEnabled().catch(() => false)) break;
        const title = snapshot.rows[0].title;
        await next.click({ timeout: 2300 }).catch(() => {});
        if (title) await page.getByText(title, { exact: true }).first().waitFor({ state: 'hidden', timeout: 4500 }).catch(() => {});
      }
    }
  }
  return { profile, dashboard: uniqueRows(dashboard), overview, period };
}

function sameWebOwner(website, dashboard) {
  const path = value => {
    try {
      const url = new URL(value);
      return url.origin === SITE && /^\/user\/(?!self(?:\/|$))[-\w]+\/?$/.test(url.pathname)
        ? url.pathname.replace(/\/$/, '') : null;
    } catch {
      return null;
    }
  };
  const left = path(website.url), right = path(dashboard.url);
  if (left && right) return left === right;
  if (website.handle && dashboard.handle) return website.handle.toLowerCase() === dashboard.handle.toLowerCase();
  return null;
}

async function authorizedCreatorMetrics(context, website, publicRows, deadline) {
  if (!(website.url || website.handle)) return null;
  const page = await context.newPage();
  try {
    // This is a read-only check of an already authorized dashboard. Stay on the landing page if authorization is absent.
    await page.goto(CREATOR + '/', { waitUntil: 'domcontentloaded', timeout: 13000 });
    await page.getByText(/^(作品管理|内容管理|数据中心|数据分析)$/).filter({ visible: true }).first()
      .waitFor({ timeout: 8500 }).catch(() => {});
    if (!await portalIsReady(page)) return { reason: '本次浏览器会话未打开已登录的创作者后台。' };
    const portal = await creatorSnapshot(page);
    const match = sameWebOwner(website, portal.profile);
    if (match === false) return { reason: '创作者后台显示了另一个账号。' };
    const works = await managedWorks(page, publicRows, deadline);
    if (works?.dashboard.length && (match || works.ownerMatched)) {
      return { profile: match ? portal.profile : {}, dashboard: works.dashboard };
    }
    if (Date.now() + 9000 < deadline) {
      const values = await creatorMetrics(page, deadline);
      if (sameWebOwner(website, values.profile) === true) return values;
    }
    return { reason: '本次未能核对创作者后台与当前抖音号的归属。' };
  } catch {
    return { reason: '创作者后台未完成加载。' };
  } finally {
    await page.close().catch(() => {});
  }
}

async function synchronize(context, saved) {
  const deadline = Date.now() + limits.synchronize - 4000;
  let own = await publicSelf(context, true);
  if (!own.authenticated && !own.loginRequired && !own.blocked && !saved?.profile && Date.now() + 32000 < deadline) {
    own = await publicSelf(context, true);
  }
  const priorRows = (saved?.workLinks || []).filter(url => workId(url)).map(url => ({ url }));
  if (!own.authenticated && !own.loginRequired && !own.blocked && priorRows.length
    && hasWebSession(await context.cookies(SITE))) {
    const dashboard = await authorizedCreatorMetrics(context, saved.profile, priorRows, deadline);
    if (dashboard?.dashboard?.length) {
      const count = dashboard.dashboard.filter(row => !['私密', '仅自己可见'].includes(row.visibility)).length;
      return { status: 'authenticated', method: 'douyin-web', profile: { ...saved.profile, ...dashboard.profile }, dashboard: dashboard.dashboard,
        detail: `沿用已核对的主页资料，更新了 ${count} 条可展示作品。`, publicNotice: own.detail };
    }
  }
  if (!own.authenticated) {
    return { status: own.loginRequired ? 'expired' : own.blocked ? 'blocked' : 'unavailable',
      detail: own.detail || '当前无法读取抖音个人主页。' };
  }
  const evidence = sameWebOwner(own.profile, saved?.profile || {}) === true ? [...own.rows, ...priorRows] : own.rows;
  const dashboard = await authorizedCreatorMetrics(context, own.profile, evidence, deadline);
  const profile = { ...dashboard?.profile, ...own.profile };
  const backend = (dashboard?.dashboard || []).filter(row => !['私密', '仅自己可见'].includes(row.visibility));
  const backendCount = backend.length;
  const publicCount = own.rows.length;
  const measured = backend.filter(row => Object.keys(row.metrics).length).length;
  const detail = backendCount ? `已同步 ${backendCount} 条发布作品，其中 ${measured} 条有后台指标。`
    : [`已读取抖音账号资料及 ${publicCount} 条主页作品。`, dashboard?.reason,
      '播放等后台指标可通过导入抖音后台导出表补充。'].filter(Boolean).join('');
  return { status: 'authenticated', method: 'douyin-web', profile, publicRows: own.rows,
    dashboard: dashboard?.dashboard, overview: dashboard?.overview, period: dashboard?.period,
    detail, publicNotice: own.notice };
}

async function awaitWebSignIn(context, initial, cancelled) {
  const until = Date.now() + limits.login;
  let notified = 'window';
  let opened = false;
  let sawLogin = false;
  let quietProbes = 0;
  let nextProbe = 0;
  while (!cancelled() && Date.now() < until) {
    const pages = context.pages();
    if (!pages.length) return { status: 'closed', detail: '抖音窗口已关闭。请重新打开后再扫码。' };
    const page = pages.find(p => origin(p.url()) === SITE) || initial;
    const state = await webState(page);
    const activeLogin = ['scan', 'confirm', 'refresh_code'].includes(state);
    sawLogin ||= activeLogin;
    // The fresh, isolated context receives these first-party login cookies only from the website.
    // Keep an authenticated session even if the public profile page is separately restricted.
    const liveCookies = (sawLogin || state === 'account_visible') && origin(page.url()) === SITE
      ? await context.cookies(SITE).catch(() => []) : [];
    if (hasWebSession(liveCookies)) {
      if (notified !== 'checking') report('checking');
      const identity = await publicSelf(context, false, page);
      return { status: 'authenticated', method: 'douyin-web', loginOnly: true,
        profile: identity.authenticated ? identity.profile : {}, publicRows: [],
        detail: '已确认抖音网页会话，联网搜索将复用本次登录。' };
    }
    if (state === 'verification') opened = false;
    if ((!activeLogin || state === 'confirm') && state !== 'verification') {
      if (!opened && !sawLogin && !cancelled() && await openWebLogin(page)) {
        opened = true;
        nextProbe = Date.now() + 5000;
      }
      const due = Date.now() >= nextProbe;
      const hasSignal = state === 'account_visible' || sawLogin;
      if (due && (hasSignal || quietProbes < 2)) {
        if (!hasSignal) quietProbes += 1;
        nextProbe = Date.now() + (hasSignal ? 12500 : 18000);
        if (sawLogin && notified !== 'checking') {
          notified = 'checking';
          report('checking');
        }
        const identity = await publicSelf(context, false, page);
        if (identity.authenticated) {
          return { ...identity, status: 'authenticated', method: 'douyin-web', loginOnly: true,
            detail: '抖音网页已登录，联网搜索将复用此会话。', publicRows: [] };
        }
        if (hasSignal && await loggedInMenu(page)) {
          return { status: 'authenticated', method: 'douyin-web', loginOnly: true, profile: {},
            detail: '站内账号菜单已确认登录。联网搜索可以复用当前会话。', publicRows: [] };
        }
      }
    }
    const status = !activeLogin && sawLogin && state !== 'verification' ? 'checking'
      : state === 'account_visible' ? 'window' : state;
    if (status !== notified) {
      notified = status;
      report(status);
    }
    await new Promise(resolve => setTimeout(resolve, 950));
  }
  return cancelled() ? { status: 'cancelled' }
    : { status: 'expired', detail: '本次抖音窗口等待结束。请重新打开网页并用手机确认。' };
}

async function run(input) {
  const isLogin = input.mode === 'login';
  const context = await openBrowser(isLogin, input.storage);
  const close = () => context.close().catch(() => {});
  let cancelled = false;
  const cancel = () => { cancelled = true; close(); };
  process.once('SIGTERM', cancel);
  try {
    if (!isLogin) {
      const checking = input.mode === 'check';
      const deadline = setTimeout(close, checking ? limits.check : limits.synchronize);
      try {
        if (!checking) return await synchronize(context, input.knownOwner);
        const own = await publicSelf(context);
        return { status: own.authenticated ? 'authenticated' : own.loginRequired ? 'expired' : own.blocked ? 'blocked' : 'unavailable' };
      }
      finally { clearTimeout(deadline); }
    }
    const page = context.pages()[0] || await context.newPage();
    page.setDefaultTimeout(4000);
    await page.bringToFront();
    await page.goto(SITE + '/user/self', { waitUntil: 'domcontentloaded', timeout: 17000 }).catch(() => {});
    report('window');
    const result = await awaitWebSignIn(context, page, () => cancelled);
    if (result.status === 'authenticated' && !cancelled) await saveDouyinSession(context, input.storage);
    return result;
  } finally {
    await close();
    process.removeListener('SIGTERM', cancel);
  }
}

if (require.main === module) {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  run(input).then(result => report(result.status, result)).catch(() => {
    report('unavailable', { detail: 'Playwright 抖音窗口未完成登录或读取，请稍后重试。' });
    process.exitCode = 1;
  });
}

module.exports = { creatorSnapshot, classifyWebState, hasWebSession };
