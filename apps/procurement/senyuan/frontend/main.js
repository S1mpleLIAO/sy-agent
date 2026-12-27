import { assignPlan } from './forms/assignment.js';
import { ui } from './state.js';
import { boot, render, go, collapse } from './workspace/navigation.js';
import { logout, refresh, downloadPlan, dlContract } from './api/workbench.js';
import { exportPlanLines, exportRows } from './export/spreadsheet.js';
import { newPlan, upload, generate, detail, tally, editLine, resolvePlan, addLine } from './plans/details.js';
import { edit, batch, quick } from './ledger/edit.js';
import { toggleFilteredReview, archiveSelected, reviewView, auditView, switchTab } from './ledger/review.js';
import { findEntry, refine, datePreset, planView } from './filters/search.js';
import { downloadExt, findExt } from './forms/extra-fields.js';
import { tick, tickAll, move, drawList } from './tables/list.js';
import { preview } from './plans/workbook.js';
// Compatibility surface for the existing inline HTML actions. Module dependencies use imports.
Object.assign(window, {
  render,
  assignPlan,
  go,
  logout,
  collapse,
  refresh,
  exportPlanLines,
  newPlan,
  upload,
  exportRows,
  edit,
  generate,
  batch,
  toggleFilteredReview,
  archiveSelected,
  findEntry,
  refine,
  datePreset,
  planView,
  downloadExt,
  findExt,
  tick,
  tickAll,
  detail,
  preview,
  quick,
  reviewView,
  move,
  drawList,
  tally,
  editLine,
  resolvePlan,
  downloadPlan,
  addLine,
  dlContract,
  auditView,
  switchTab,
});
for (const k of [
  'page',
  'q',
  'filters',
  'idx',
  'selected',
  'range',
  'riskTab',
  'catMode',
  'expanded',
  'byLine',
  'dates',
  'slice',
  'previewIndex',
  'section',
])
  Object.defineProperty(window, k, {
    configurable: true,
    get: () => ui[k],
    set: (v) => {
      ui[k] = v;
    },
  });
boot();
