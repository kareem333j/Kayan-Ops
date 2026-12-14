import chromium from '@sparticuz/chromium';
import puppeteer from 'puppeteer-core';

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
      args: puppeteer.defaultArgs({ args: chromium.args, headless: 'shell' }),
      defaultViewport: chromium.defaultViewport,
      executablePath,
      headless: 'shell',
    });

    const page = await browser.newPage();
    await page.setContent(html, { waitUntil: 'load' });
    await page.evaluate(async () => {
      await document.fonts.ready;
      return true;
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
    res.status(200).send(Buffer.from(pdfBuffer));
  } catch (err) {
    console.error('PDF generation error:', err);
    res.status(500).json({ error: `فشل توليد PDF: ${err.message}` });
  } finally {
    if (browser) {
      await browser.close().catch(() => {});
    }
  }
}
