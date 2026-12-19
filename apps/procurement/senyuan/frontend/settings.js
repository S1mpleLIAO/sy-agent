const meta = (key) => document.querySelector('meta[name=' + key + ']')?.content;
export const kwOrigin = new URL(meta('sy-knowwork')).origin;
export const uploadMB = Number(meta('sy-upload'));
if (!Number.isInteger(uploadMB) || uploadMB < 1 || uploadMB > 10) throw Error('附件配置无效');
export const fileLimit = uploadMB * 1024 ** 2;
