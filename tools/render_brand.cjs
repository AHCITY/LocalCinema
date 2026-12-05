// Design-time only. Regenerates the archived cinema-ticket icon.
const fs = require('node:fs/promises');
const path = require('node:path');
const sharp = require('sharp');

const root = path.resolve(__dirname, '..');
const assets = path.join(root, 'desktop', 'assets', 'cinema-ticket');
const res = path.join(assets, 'android');

async function render() {
  const master = await fs.readFile(path.join(assets, 'master.svg'), 'utf8');
  const raster = (source, size) => sharp(Buffer.from(source), {density: 144})
    .resize(size, size).png().toBuffer();
  const icon = await raster(master, 256);
  await fs.writeFile(path.join(assets, 'icon.png'), icon);
  const sizes = [16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256];
  const images = await Promise.all(sizes.map(size => raster(master, size)));
  const header = Buffer.alloc(6 + 16 * sizes.length);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(sizes.length, 4);
  let offset = header.length;
  sizes.forEach((size, i) => {
    const entry = 6 + 16 * i;
    header[entry] = header[entry + 1] = size === 256 ? 0 : size;
    header.writeUInt16LE(1, entry + 4);
    header.writeUInt16LE(32, entry + 6);
    header.writeUInt32LE(images[i].length, entry + 8);
    header.writeUInt32LE(offset, entry + 12);
    offset += images[i].length;
  });
  await fs.writeFile(path.join(assets, 'icon.ico'), Buffer.concat([header, ...images]));
  for (const [density, size] of [['mdpi', 80], ['hdpi', 120], ['xhdpi', 160], ['xxhdpi', 240], ['xxxhdpi', 320]]) {
    const folder = path.join(res, 'mipmap-' + density);
    await fs.mkdir(folder, {recursive: true});
    await fs.writeFile(path.join(folder, 'icon.png'), await raster(master, size));
  }
  const shapes = master.match(/<path[^>]+\/>/g).join('');
  const foreground = `<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256"><g transform="translate(35.84 35.84) scale(.72)">${shapes}</g></svg>`;
  await fs.mkdir(path.join(res, 'drawable-nodpi'), {recursive: true});
  await fs.writeFile(path.join(res, 'drawable-nodpi', 'icon_foreground.png'), await raster(foreground, 432));
  const banner = `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" viewBox="0 0 320 180">
    <path fill="#1b171e" d="M0 0h320v180H0z"/>
    <g transform="translate(29 49) scale(.32)">${shapes}</g>
    <text x="119" y="100" fill="#fff4f6" font-family="sans-serif" font-size="28" font-weight="700">LocalCinema</text>
  </svg>`;
  await fs.mkdir(path.join(res, 'drawable-xhdpi'), {recursive: true});
  await sharp(Buffer.from(banner)).png().toFile(path.join(res, 'drawable-xhdpi', 'banner.png'));
}

render().catch(error => { console.error(error); process.exitCode = 1; });
