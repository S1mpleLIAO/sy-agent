const origin = import.meta.env.VITE_SY_PARENT_ORIGIN as string | undefined;
if (!origin || !/^https?:$/.test(new URL(origin).protocol) || new URL(origin).origin !== origin) {
  throw Error('缺少有效的采购工作台来源地址');
}
export const parentOrigin: string = origin;
export const uploadMB = Number(import.meta.env.VITE_SY_UPLOAD_MB);
if (!Number.isInteger(uploadMB) || uploadMB < 1 || uploadMB > 10) throw Error('上传配置有误');
