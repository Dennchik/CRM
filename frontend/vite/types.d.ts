declare module 'postcss-media-minmax' {
   import type { Plugin } from 'postcss';

   const postcssMediaMinMax: (options?: Record<string, unknown>) => Plugin;
   export default postcssMediaMinMax;
}
