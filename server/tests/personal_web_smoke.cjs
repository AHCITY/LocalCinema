// Run against the isolated server/tests/run_ui_server.py fixture.
// Requires Playwright, a Chromium executable and the fixture media directory.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');

async function main() {
  const base = process.env.LC_QA_URL || 'http://127.0.0.1:18868';
  if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(base)) throw Error('Use an isolated loopback fixture.');
  const fixture = process.env.LC_QA_MEDIA;
  if (!fixture || !process.env.LC_QA_OUTPUT) throw Error('Set LC_QA_MEDIA and LC_QA_OUTPUT.');
  const output = process.env.LC_QA_OUTPUT;
  await fs.mkdir(output, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.LC_BROWSER});
  try {
    const page = await browser.newPage({viewport: {width: 1260, height: 780}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const health = await page.request.get(base + '/api/health');
    assert.equal((await health.json()).serverId, 'a'.repeat(32));
    await page.goto(base);
    await page.getByRole('button', { name: process.env.LC_QA_PROFILE || 'QA Amber', exact: true }).click();
    await page.locator('#profile-pin-input').fill('1234');
    await page.locator('#profile-submit').click();
    await page.waitForSelector('[data-play]');
    const origin = await page.evaluate(() => performance.timeOrigin);
    await page.getByRole('link', {name: 'Personal Media'}).click();
    await page.getByRole('button', {name: 'Import Media', exact: true}).waitFor();
    assert.equal(await page.evaluate(() => performance.timeOrigin), origin);
    const media = [
      {name:'Clip 02.mp4', mimeType:'video/mp4', buffer:await fs.readFile(path.join(fixture, 'Wide.mp4'))},
      {name:'Clip 10.mp4', mimeType:'video/mp4', buffer:await fs.readFile(path.join(fixture, 'Classic.mp4'))},
      {name:'Still 2.png', mimeType:'image/png', buffer:await fs.readFile(path.join(__dirname, '..', 'brand.png'))},
      {name:'Still 10.png', mimeType:'image/png', buffer:await fs.readFile(path.join(output, 'still-fixture.png'))},
    ];
    await page.locator('#personal-files').setInputFiles(media);
    await page.getByText('4 saved', {exact: true}).waitFor({timeout: 20000});
    await page.locator('.personal-card').first().waitFor();
    await page.waitForFunction(() => document.querySelectorAll('.personal-thumbnail:not([hidden])').length === 4, {timeout: 25000});
    await page.locator('#personal-files').setInputFiles(media[0]);
    await page.getByText(/1 already in library/).waitFor();
    const nested = path.join(output, 'Trips');
    await fs.mkdir(path.join(nested, 'Lahore'), {recursive:true});
    await fs.copyFile(path.join(fixture, 'Portrait.mp4'), path.join(nested, 'Lahore', 'Trip.mp4'));
    await page.locator('#personal-folder-picker').setInputFiles(nested);
    await page.getByRole('button', {name:'Trips', exact:true}).click();
    await page.getByRole('button', {name:'Lahore', exact:true}).click();
    await page.getByRole('button', {name:'Open Trip', exact:true}).waitFor();
    await page.getByRole('button', {name:'All media', exact:true}).click();
    await page.locator('#personal-mode-all').click();
    await page.locator('#personal-type').selectOption('photo');
    assert.equal(await page.locator('.personal-card').count(), 2);
    await page.locator('#personal-type').selectOption('video');
    assert.equal(await page.locator('.personal-card').count(), 3);
    await page.locator('#personal-type').selectOption('all');
    await page.getByRole('button', {name:'Options for Clip 02', exact:true}).click();
    await page.getByRole('menuitem', {name:'Rename', exact:false}).click();
    await page.getByLabel('Display title').fill('Evening screening');
    await page.getByRole('button', {name:'Save title'}).click();
    await page.getByRole('button', {name:'Open Evening screening'}).waitFor();
    await page.getByRole('checkbox', {name:'Autoplay next video'}).check();
    await page.waitForFunction(() => !document.querySelector('#personal-autoplay').disabled);
    await page.screenshot({path:path.join(output,'Personal Media - Library.png')});
    await page.getByRole('button', {name:'Open Still 2', exact:true}).click();
    await page.locator('.pswp__button--arrow--next').click();
    await page.waitForFunction(() => document.querySelector('.pswp__lc-title')?.textContent === 'Still 10');
    await page.locator('.pswp__button--lc-fullscreen').waitFor({state:'visible'});
    await page.screenshot({path:path.join(output,'Personal Media - Photo Viewer.png')});
    await page.locator('.pswp__button--close').click();
    await page.getByRole('button', {name:'Open Evening screening'}).click();
    const video = page.locator('#video-wrap video');
    await page.waitForFunction(() => document.querySelector('#video-wrap video').readyState >= 2);
    assert.ok(await video.evaluate(node => node.duration > 100));
    await video.evaluate(node => { node.currentTime = 35; });
    await page.waitForFunction(() => document.querySelector('#video-wrap video').currentTime >= 35 && !document.querySelector('#video-wrap video').seeking);
    const source = await video.evaluate(node => node.getAttribute('src'));
    const range = await page.request.get(base + source, {headers:{Range:'bytes=0-63'}});
    assert.equal(range.status(), 206);
    assert.match(range.headers()['content-range'], /^bytes 0-63\//);
    await page.screenshot({path:path.join(output,'Personal Media - Player.png')});
    const finish = () => video.evaluate(node => { node.currentTime = node.duration - 0.13; return node.play(); });
    await finish();
    await page.getByRole('button', {name:'Cancel', exact:true}).click();
    await page.waitForTimeout(5300);
    assert.equal(await video.evaluate(node => node.getAttribute('src')), source);
    await finish();
    await page.locator('#personal-next-video').waitFor({state:'visible'});
    assert.equal(await page.locator('#personal-next-title').textContent(), 'Clip 10');
    await page.screenshot({path:path.join(output,'Personal Media - Up Next.png')});
    await page.waitForFunction(old => document.querySelector('#video-wrap video').getAttribute('src') !== old, source, {timeout: 7000});
    await page.keyboard.press('Escape');
    await page.getByRole('heading', {name:'Personal Media', exact:true}).waitFor();
    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await page.screenshot({path:path.join(output,'Personal Media - Mobile.png')});
    assert.deepEqual(errors, []);
    console.log('PASS Web login, in-place routes, four uploads, thumbnails, duplicate detection, nested import, rename, photo navigation, shared playback, seek/range, autoplay cancellation and next video, mobile layout.');
  } finally { await browser.close(); }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
