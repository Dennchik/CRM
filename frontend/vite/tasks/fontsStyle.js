import fs from 'node:fs';
import path from 'node:path';
import { paths } from '../config/path.js';

import { fonts } from './fonts.js';

function generateFontsScss() {
	const fontsDir = paths.fonts.src;
	const targetFile = paths.fonts.dest;

	const fontFiles = fs.existsSync(fontsDir)
		? fs.readdirSync(fontsDir).filter(
			(file) => path.extname(file).toLowerCase() === '.ttf')
		: [];

	let content = `@use "variables.scss" as *;
@use "mixins.scss" as *;

`;

	for (const file of fontFiles) {
		const fontName = path.basename(file, path.extname(file));

		content += `@font-face {
   font-family: "${fontName}";
   src: url("/fonts/${fontName}.woff2") format("woff2"),
        url("/fonts/${fontName}.woff") format("woff"),
        url("/fonts/${fontName}.ttf") format("truetype");
   font-weight: 400;
   font-style: normal;
   font-display: swap;
}

`;
	}

	fs.mkdirSync(path.dirname(targetFile), {recursive: true});
	fs.writeFileSync(targetFile, content);
}

function generateFontAssets() {
	fonts(paths.fonts.src);
	generateFontsScss();
}

export function fontStyle() {
	return {
		name: 'fonts-style-plugin',

		buildStart() {
			generateFontAssets();
		},

		configureServer(server) {
			const fontsPath = paths.fonts.src;

			generateFontAssets();

			if (!fs.existsSync(fontsPath)) {
				return;
			}

			fs.watch(fontsPath, {persistent: true}, (_eventType, filename) => {
				if (!filename || path.extname(filename).toLowerCase() !== '.ttf') {
					return;
				}

				generateFontAssets();

				server.ws.send({
					type: 'full-reload',
				});
			});
		},
	};
}
