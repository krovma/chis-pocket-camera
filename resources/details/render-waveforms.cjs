// Dependencies: wavedrom@3 and puppeteer. Set PUPPETEER_EXECUTABLE_PATH
// when using an existing Chromium installation.
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const wavedrom = require('wavedrom');
const { stringify } = wavedrom.onml;
const skin = require('wavedrom/skins/default.js');
const puppeteer = require('puppeteer');

async function main() {
  const browser = await puppeteer.launch({
    headless: true,
    ...(process.env.PUPPETEER_EXECUTABLE_PATH
      ? { executablePath: process.env.PUPPETEER_EXECUTABLE_PATH } : {}),
  });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 2400, height: 1200, deviceScaleFactor: 2 });
    for (const dir of [__dirname, path.join(__dirname, 'en')]) {
      const files = fs.readdirSync(dir).filter(name => name.endsWith('.wave.json')).sort();
      for (const file of files) {
        const input = path.join(dir, file);
        const source = JSON.parse(fs.readFileSync(input, 'utf8'));
        let svg = stringify(wavedrom.renderAny(0, source, skin));
        svg = svg.replace('font-family:Helvetica', 'font-family:Arial,"Microsoft YaHei",sans-serif');
        const base = input.slice(0, -'.wave.json'.length);
        await page.setContent('<!doctype html><meta charset="utf-8"><style>body{margin:0;background:white}svg{display:block}</style>' + svg);
        await page.evaluate(() => document.fonts.ready);
        await page.evaluate(() => {
          // Expand reusable glyphs so constant levels retain their strokes on export.
          for (const use of document.querySelectorAll('use')) {
            const href = use.getAttribute('href') || use.getAttribute('xlink:href');
            const target = href && document.getElementById(href.slice(1));
            if (!target) throw new Error('Missing SVG glyph: ' + href);
            const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
            for (const attribute of use.attributes) {
              if (attribute.localName !== 'href') group.setAttribute(attribute.name, attribute.value);
            }
            for (const child of target.children) group.append(child.cloneNode(true));
            use.replaceWith(group);
          }
        });
        // Size the canvas using the actual installed fonts, including CJK labels.
        svg = await page.evaluate(() => {
          const root = document.querySelector('svg');
          const bounds = root.viewBox.baseVal;
          const texts = [...root.querySelectorAll('text')].map(text => text.getBoundingClientRect());
          const x = Math.floor(Math.min(0, ...texts.map(b => b.left))) - 8;
          const y = Math.floor(Math.min(0, ...texts.map(b => b.top))) - 8;
          const right = Math.ceil(Math.max(bounds.width, ...texts.map(b => b.right))) + 8;
          const bottom = Math.ceil(Math.max(bounds.height, ...texts.map(b => b.bottom))) + 8;
          root.setAttribute('viewBox', `${x} ${y} ${right-x} ${bottom-y}`);
          root.setAttribute('width', right-x);
          root.setAttribute('height', bottom-y);
          const background = root.querySelector('g > rect');
          background.setAttribute('x', x);
          background.setAttribute('y', y);
          background.setAttribute('width', right-x);
          background.setAttribute('height', bottom-y);
          return root.outerHTML;
        });
        const overflow = await page.evaluate(() => {
          const root = document.querySelector('svg');
          const bounds = root.viewBox.baseVal;
          return [...root.querySelectorAll('text')].flatMap(text => {
            const b = text.getBoundingClientRect();
            return b.left < -1 || b.top < -1 || b.right > bounds.width + 1 || b.bottom > bounds.height + 1
              ? [{ text: text.textContent, x: b.x, y: b.y, width: b.width }] : [];
          });
        });
        if (overflow.length) throw new Error(file + ': clipped text ' + JSON.stringify(overflow));
        fs.writeFileSync(base + '.svg', svg);
        const element = await page.$('svg');
        await element.screenshot({ path: base + '.png' });
        const { width, height } = await element.boundingBox();
        console.log(path.relative(__dirname, base) + `: ${width} x ${height}`);
      }
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
