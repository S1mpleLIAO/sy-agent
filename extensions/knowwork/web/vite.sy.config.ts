import baseConfig from './vite.config';
import { defineConfig, mergeConfig } from 'vite';
import { resolve } from 'node:path';
export default defineConfig(env => {
  if(typeof baseConfig!=='function') throw Error('请检查上游 Vite 配置');
  return mergeConfig(baseConfig(env), {
    build: { rollupOptions: {input: {main: resolve('index.html'), sy: resolve('sy.html')}} },
  });
});
