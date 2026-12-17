// Read only decoded output from the normal public video player. Chromium's
// media and canvas access rules apply to every capture.
const fs = require('node:fs');
const { openBrowser, accessIssue } = require('./studio_playwright.cjs');

const exactPost = /^https:\/\/www\.douyin\.com\/video\/\d{5,24}$/;
const xhsVideo = /^https:\/\/www\.xiaohongshu\.com\/(?:explore|discovery\/item)\/[a-f0-9]{24}$/i;
const playerMountTimeout = 45000;

function player() {
  return Array.from(document.querySelectorAll('video')).filter(video => video.clientWidth >= 120 && video.clientHeight >= 100)
    .sort((a, b) => b.clientWidth * b.clientHeight - a.clientWidth * a.clientHeight)[0];
}

async function capture(video, { limit, dense = false }) {
  const duration = video.duration;
  if (!Number.isFinite(duration) || duration < 0.4 || duration > limit) {
    throw new Error('播放器尚未提供可核对的短视频时长。');
  }
  video.pause();
  if (video.currentTime > 0.04) {
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('播放器无法回到开头。')), 6000);
      video.addEventListener('seeked', () => { clearTimeout(timer); resolve(); }, { once: true });
      video.currentTime = 0;
    });
  }
  const stream = video.captureStream();
  const audio = stream.getAudioTracks();
  const hasAudio = audio.length > 0 && audio.some(track => !track.muted);
  if (!hasAudio && !dense) {
    throw new Error('抖音播放器未向浏览器提供可读取的口播音轨。');
  }

  const marks = [0.15, 1.1, 2.55, 3.2, 4.05, 6.8, 10.5, 13].filter(t => t < duration - 0.1);
  for (const ratio of [0.24, 0.30, 0.40, 0.49, 0.56, 0.68, 0.71, 0.74, 0.84, 0.94]) {
    const t = duration * ratio;
    if (marks.every(prior => Math.abs(prior - t) >= Math.min(1.7, duration / 12))) marks.push(t);
  }
  marks.sort((a, b) => a - b);
  const canvas = document.createElement('canvas');
  const scale = Math.min(512 / video.videoWidth, 384 / video.videoHeight, 1);
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  const drawing = canvas.getContext('2d');
  const recorder = hasAudio ? new MediaRecorder(new MediaStream(audio), { mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 48000 }) : null;
  const chunks = [];
  const frames = [];

  return new Promise((resolve, reject) => {
    let handle;
    let lastSlot = -1;
    const deadline = setTimeout(() => reject(new Error('播放器本轮未能完整播放。')), (duration + 18) * 1000);
    const finished = () => {
      clearTimeout(deadline);
      if (!chunks.length) return resolve({ duration, frames, audio: null });
      const file = new FileReader();
      file.onload = () => resolve({ duration, frames, audio: file.result.split(',')[1] });
      file.onerror = () => reject(new Error('播放器音轨采样失败。'));
      file.readAsDataURL(new Blob(chunks, { type: 'audio/webm' }));
    };
    if (recorder) {
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => { if (!dense) reject(new Error('播放器音轨采样失败。')); };
      recorder.onstop = finished;
    }
    video.addEventListener('ended', () => {
      video.cancelVideoFrameCallback(handle);
      if (recorder?.state === 'recording') recorder.stop();
      else finished();
    }, { once: true });
    const next = (_, frame) => {
      const slot = Math.floor(frame.mediaTime * 2 + .0001);
      if (dense ? slot > lastSlot : marks.length && frame.mediaTime >= marks[0]) {
        try {
          drawing.drawImage(video, 0, 0, canvas.width, canvas.height);
          frames.push({ second: frame.mediaTime, ...(dense ? { slot } : {}),
            image: canvas.toDataURL('image/jpeg', dense ? 0.65 : 0.86).split(',')[1] });
          lastSlot = slot;
          while (marks.length && frame.mediaTime >= marks[0]) marks.shift();
        } catch {
          reject(new Error('播放器限制读取画面，请选用本机有权使用的原片。'));
        }
      }
      if (dense || marks.length) handle = video.requestVideoFrameCallback(next);
    };
    handle = video.requestVideoFrameCallback(next);
    recorder?.start();
    video.play().catch(() => reject(new Error('播放器未开始播放。')));
  });
}

async function main() {
  const job = JSON.parse(fs.readFileSync(0, 'utf8'));
  const bareUrl = job.url.split(/[?#]/, 1)[0].replace(/\/$/, '');
  if (!exactPost.test(bareUrl) && !(job.dense && xhsVideo.test(bareUrl))) throw new Error('此作品缺少已核对的视频原帖。');
  const context = await openBrowser(false, job.storage || undefined);
  try {
    const page = await context.newPage();
    const response = await page.goto(job.url, { waitUntil: 'domcontentloaded', timeout: 18000 });
    if (page.url().split(/[?#]/, 1)[0].replace(/\/$/, '') !== bareUrl) {
      throw new Error('原帖已跳转，请检查作品链接或选择本机原片。');
    }
    // The post's shell and title can load before the platform mounts its visible player.
    const target = await page.waitForFunction(player, null, { polling: 350, timeout: playerMountTimeout }).catch(() => null);
    if (!target?.asElement()) {
      const visible = await page.locator('body').innerText({ timeout: 2500 }).catch(() => '');
      const title = await page.title().catch(() => '');
      throw new Error(accessIssue(response?.status(), title + ' ' + visible) || '原帖打开后，网页播放器在等待时间内未就绪。');
    }
    const element = target.asElement();
    await element.evaluate(video => { video.muted = true; video.play().catch(() => {}); });
    await page.waitForFunction(video => video.readyState >= 2 && video.videoWidth > 0, element, { timeout: 14000 })
      .catch(() => { throw new Error('播放器已出现，视频画面在等待时间内未加载完成。'); });
    const result = await element.evaluate(capture, { limit: job.limit, dense: job.dense === true });
    process.stdout.write(JSON.stringify({ status: 'ready', ...result }));
  } finally {
    await context.close();
  }
}

main().catch(error => {
  // Do not expose page contents, browser diagnostics, or session paths.
  const message = String(error.message || '');
  const recognized = /^(?:抖音|此作品|播放器|网页|页面|访问受限|原帖)/.test(message);
  process.stdout.write(JSON.stringify({ status: 'unavailable', detail: recognized
    ? message.split('\n', 1)[0].slice(0, 170) : '抖音网页本轮无法读取完整画面和音轨。' }));
});
