import fs from 'node:fs/promises';
import { FileBlob, SpreadsheetFile } from '@oai/artifact-tool';
const wb = await SpreadsheetFile.importXlsx(await FileBlob.load('docs/export-style-verification/week.xlsx'));
const blob = await wb.render({sheetName:'متابعه قوه المقاولين',range:'A1:R19',scale:1.5});
await fs.writeFile('docs/export-style-verification/excel.png',new Uint8Array(await blob.arrayBuffer()));
console.log('Excel preview rendered');
