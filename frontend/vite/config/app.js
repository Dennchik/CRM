export const app = {
	autoprefixer: {
		cascade: false,
		grid: /** @type {'autoplace'} */ ('autoplace'),
		overrideBrowserslist: [
			'last 2 versions',
			'ie >= 10',
			'> 1%',
			'not dead',
		],
	},

	postcssMediaMinMax: {},

	postcssSortMediaQueries: {
		sort: /** @type {'mobile-first'} */ ('mobile-first'),
	},

	webp: {
		inputDir: 'public/img',
		quality: 100,
	},
};
