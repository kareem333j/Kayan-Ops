import chromium from '@sparticuz/chromium';
import puppeteer from 'puppeteer-core';

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const assets = new Map();
function inlineAssets(html) {
  for (const [path, type] of [
    ['/assets/fonts/Dubai-Regular.ttf', 'font/ttf'],
    ['/assets/fonts/Dubai-Bold.ttf', 'font/ttf'],
    ['/assets/company-logo.png', 'image/png'],
  ]) {
    const marker = type === 'image/png' ? 'src="' + path + '"' : 'url(' + path + ')';
    if (!html.includes(marker)) continue;
    if (!assets.has(path)) {
      const bytes = readFileSync(join(process.cwd(), path));
      assets.set(path, 'data:' + type + ';base64,' + bytes.toString('base64'));
    }
    html = html.replaceAll(marker, marker.replace(path, assets.get(path)));
  }
  return html;
}

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    res.status(405).json({ error: 'Method not allowed' });
    return;
  }

  let browser;
  try {
    const body = typeof req.body === 'string' ? JSON.parse(req.body) : (req.body || {});
    const {
      html,
      format = 'A4',
      landscape = true,
      displayHeaderFooter = true,
    } = body;

    if (!html || typeof html !== 'string') {
      res.status(400).json({ error: 'HTML content is required' });
      return;
    }

    if (!process.env.AWS_EXECUTION_ENV) {
      process.env.AWS_EXECUTION_ENV = 'AWS_Lambda_nodejs20.x';
    }
    chromium.setGraphicsMode = false;

    const executablePath = await chromium.executablePath();
    browser = await puppeteer.launch({
      args: chromium.args,
      executablePath,
      headless: 'shell',
      timeout: 10000,
    });

    const page = await browser.newPage();
    await page.setJavaScriptEnabled(false);
    await page.setRequestInterception(true);
    page.on('request', request => request.url().startsWith('data:')
      ? request.continue() : request.abort());
    await page.emulateMediaType('print');
    await page.setContent(inlineAssets(html), { waitUntil: 'load', timeout: 8000 });
    await page.evaluate(async () => {
      await Promise.all([document.fonts.load('12px Dubai'), document.fonts.load('bold 12px Dubai'),
        ...Array.from(document.images, image => image.decode())]);
      await document.fonts.ready;
    });

    const pdfBuffer = await page.pdf({
      format,
      landscape: Boolean(landscape),
      preferCSSPageSize: true,
      printBackground: true,
      displayHeaderFooter: Boolean(displayHeaderFooter),
      headerTemplate: '<span></span>',
      footerTemplate:
        '<div style="width:100%;text-align:center;font-size:9px"><span class="pageNumber"></span> / <span class="totalPages"></span></div>',
    });

    res.setHeader('Content-Type', 'application/pdf');
    res.setHeader('Cache-Control', 'no-store');
    res.status(200).end(Buffer.from(pdfBuffer));
  } catch (err) {
    console.error('PDF generation error:', err);
    res.status(500).json({ error: `فشل توليد PDF: ${err.message}` });
  } finally {
    if (browser) {
      await browser.close().catch(() => {});
    }
  }
}
