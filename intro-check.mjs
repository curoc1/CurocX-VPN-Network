import { chromium } from '@playwright/test';
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';

const url = (process.env.STUDIO_URL||'http://127.0.0.1:4390');
const screenshotDir = process.env.INTRO_SCREENSHOTS;
const options = { timeout: 12_000 };
const filmUrl = '**/curox-ignition.webp';
const browser = await chromium.launch({
  channel: process.env.STUDIO_BROWSER || 'msedge',
  headless: true,
  ignoreDefaultArgs: ['--disable-back-forward-cache'],
});

if (screenshotDir) await mkdir(screenshotDir, { recursive: true });

function opening(page) {
  return page.locator('.identity.opening');
}

function mark(page) {
  return page.locator('.top .brand img');
}

function pixelSample() {
  const film = document.querySelector('.identity.opening canvas');
  if (!film || Number(getComputedStyle(film).opacity) < 0.2) return null;
  const pixels = film.getContext('2d').getImageData(300, 115, 200, 90).data;
  let hash = 0;
  let intensity = 0;
  for (let index = 0; index < pixels.length; index += 16) {
    intensity += pixels[index] + pixels[index + 1] + pixels[index + 2];
    hash = ((hash << 5) - hash + pixels[index] + 3 * pixels[index + 1] + 7 * pixels[index + 2]) | 0;
  }
  return intensity > 0 ? hash : null;
}

async function verifyFilm(page) {
  const firstFrame = await page.waitForFunction(pixelSample, undefined, options);
  const first = await firstFrame.jsonValue();
  assert.equal(typeof first, 'number');
  // Pass the sampler as code to Playwright so the very same canvas region is checked twice.
  const secondFrame = await page.waitForFunction(`(${pixelSample.toString()})() !== null && (${pixelSample.toString()})() !== ${first}`, undefined, options);
  await firstFrame.dispose();
  await secondFrame.dispose();
}

async function verifyDock(page) {
  await page.waitForFunction(() => {
    const source = document.querySelector('.identity.opening .signature')?.getBoundingClientRect();
    const target = document.querySelector('.top .brand img')?.getBoundingClientRect();
    if (!source || !target) return false;
    const sourceY = source.top + source.height / 2;
    const targetY = target.top + target.height / 2;
    const travel = (sourceY - targetY) / (innerHeight / 2 - targetY);
    return travel > 0.15 && travel < 0.8;
  }, undefined, options);
  await page.locator('.identity').waitFor({ state: 'detached', ...options });
  await mark(page).waitFor({ state: 'visible', ...options });
  const result = await mark(page).boundingBox();
  assert(result && result.x < 80 && result.y < 60 && result.width > 80, JSON.stringify(result));
  assert.equal(await page.locator('.identity canvas, .identity video').count(), 0);
  assert.equal(await page.locator('.studioHost[inert]').count(), 0);
}

async function verifyCentered(page) {
  await opening(page).waitFor(options);
  const signature = await opening(page).locator('.signature').boundingBox();
  const viewport = page.viewportSize();
  assert(signature && viewport);
  assert(Math.abs(signature.x + signature.width / 2 - viewport.width / 2) < 3);
  assert(Math.abs(signature.y + signature.height / 2 - viewport.height / 2) < 3);
  assert.equal(await opening(page).locator('.signature').evaluate((element) => getComputedStyle(element).opacity), '1');
}

async function closeStudio(page) {
  const close = page.getByRole('button', { name: 'Studio’yu kapat' });
  await close.click(options);
  const reopen = page.getByRole('button', { name: 'Yeniden aç' });
  await reopen.waitFor(options);
  assert.equal(await page.locator('.studioHost').count(), 0);
  assert(await reopen.evaluate((element) => element === document.activeElement));
  return reopen;
}

async function usePage(pageOptions, test) {
  const page = await browser.newPage(pageOptions);
  try {
    await test(page);
  } finally {
    await page.close();
  }
}

try {
  for (const width of [1280, 380]) {
    await usePage({ viewport: { width, height: 760 }, reducedMotion: 'no-preference' }, async (page) => {
      await page.goto(url, { waitUntil: 'domcontentloaded' });
      await verifyCentered(page);
      await verifyFilm(page);
      if (screenshotDir) await page.screenshot({ path: join(screenshotDir, `intro-${width}.png`) });
      await verifyDock(page);
      const reopen = await closeStudio(page);
      await reopen.click();
      await verifyCentered(page);
      await verifyFilm(page);
      await page.keyboard.press('Escape');
      await mark(page).waitFor({ state: 'visible', ...options });
      console.log(`${width}px: merkez, film kareleri, köşeye hareket, yeniden oynatma ve Escape`);
    });
  }

  await usePage({ viewport: { width: 900, height: 700 }, reducedMotion: 'no-preference' }, async (page) => {
    await page.route(filmUrl, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 750));
      await route.continue();
    });
    await page.addInitScript(() => {
      const request = window.requestAnimationFrame.bind(window);
      window.requestAnimationFrame = (callback) => request((time) => callback(time + (window.__introClockJump ?? 0)));
    });
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    await verifyCentered(page);
    await page.evaluate(() => { window.__introClockJump = 10_000; });
    await verifyFilm(page);
    await verifyDock(page);
    await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
    await verifyCentered(page);
    await verifyFilm(page);
    await page.getByRole('button', { name: 'Atla' }).click();
    await mark(page).waitFor({ state: 'visible', ...options });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await verifyCentered(page);
    await page.getByRole('button', { name: 'Atla' }).click();
    await mark(page).waitFor({ state: 'visible', ...options });
    console.log('Geç gelen film, kare zamanında sıçrama, BFCache dönüş olayı ve sayfa yenileme');
  });

  await usePage({ viewport: { width: 900, height: 700 } }, async (page) => {
    await page.route(filmUrl, (route) => route.abort());
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    await verifyCentered(page);
    await verifyDock(page);
    console.log('Film dosyası erişilemezken logo açılışı ve köşeye hareket');
  });

  await usePage({ viewport: { width: 900, height: 700 }, reducedMotion: 'reduce' }, async (page) => {
    let spriteRequests = 0;
    page.on('request', (request) => { if (request.url().endsWith('/curox-ignition.webp')) spriteRequests++; });
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    await mark(page).waitFor({ state: 'visible', ...options });
    const reopen = await closeStudio(page);
    await reopen.press('Enter');
    await mark(page).waitFor({ state: 'visible', ...options });
    await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
    await mark(page).waitFor({ state: 'visible', ...options });
    assert.equal(spriteRequests, 0);
    assert.equal(await page.locator('.identity canvas').count(), 0);
    console.log('Azaltılmış hareket, klavyeyle yeniden açma ve film isteği yapılmaması');
  });
} finally {
  await browser.close();
}
