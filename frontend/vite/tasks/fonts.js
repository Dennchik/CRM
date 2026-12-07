import fs from 'node:fs';
import path from 'node:path';

import ttf2woff from 'ttf2woff';
import ttf2woff2 from 'ttf2woff2';

export function fonts(fontsDir) {
   if (!fs.existsSync(fontsDir)) {
      return;
   }

   const items = fs
      .readdirSync(fontsDir)
      .filter((file) => path.extname(file).toLowerCase() === '.ttf');

   items.forEach((file) => {
      const ttfPath = path.join(fontsDir, file);
      const baseName = path.basename(file, path.extname(file));
      const woffPath = path.join(fontsDir, `${baseName}.woff`);
      const woff2Path = path.join(fontsDir, `${baseName}.woff2`);
      const sourceTime = fs.statSync(ttfPath).mtimeMs;

      const woffIsCurrent =
         fs.existsSync(woffPath) && fs.statSync(woffPath).mtimeMs >= sourceTime;
      const woff2IsCurrent =
         fs.existsSync(woff2Path) && fs.statSync(woff2Path).mtimeMs >= sourceTime;

      if (woffIsCurrent && woff2IsCurrent) {
         return;
      }

      const ttfData = fs.readFileSync(ttfPath);

      if (!woffIsCurrent) {
         const woffData = Buffer.from(ttf2woff(ttfData).buffer);
         fs.writeFileSync(woffPath, woffData);
      }

      if (!woff2IsCurrent) {
         const woff2Data = ttf2woff2(ttfData);
         fs.writeFileSync(woff2Path, woff2Data);
      }
   });
}
