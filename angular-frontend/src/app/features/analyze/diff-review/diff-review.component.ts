import { Component, computed, input, signal } from '@angular/core';
import { DiffSuggestion } from '../analyze.models';

type ReviewState = 'pending' | 'accepted' | 'rejected';

export interface DiffRow {
  kind: 'ctx' | 'del' | 'add';
  text: string;
  oldNo: number | null;
  newNo: number | null;
}

/**
 * Minimal LCS-based line diff, GitHub-style: unchanged lines get a
 * line number on both sides, removed lines get a left-only number and a
 * "-" gutter, added lines get a right-only number and a "+" gutter.
 */
function diffLines(before: string, after: string): DiffRow[] {
  const a = before.split('\n');
  const b = after.split('\n');
  const n = a.length;
  const m = b.length;

  // LCS table
  const lcs: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }

  const rows: DiffRow[] = [];
  let i = 0;
  let j = 0;
  let oldNo = 1;
  let newNo = 1;
  while (i < n && j < m) {
    if (a[i] === b[j]) {
      rows.push({ kind: 'ctx', text: a[i], oldNo: oldNo++, newNo: newNo++ });
      i++;
      j++;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
      rows.push({ kind: 'del', text: a[i], oldNo: oldNo++, newNo: null });
      i++;
    } else {
      rows.push({ kind: 'add', text: b[j], oldNo: null, newNo: newNo++ });
      j++;
    }
  }
  while (i < n) {
    rows.push({ kind: 'del', text: a[i], oldNo: oldNo++, newNo: null });
    i++;
  }
  while (j < m) {
    rows.push({ kind: 'add', text: b[j], oldNo: null, newNo: newNo++ });
    j++;
  }
  return rows;
}

@Component({
  selector: 'app-diff-review',
  standalone: true,
  templateUrl: './diff-review.component.html',
  styleUrl: './diff-review.component.css',
})
export class DiffReviewComponent {
  diffs = input.required<DiffSuggestion[]>();

  autoFixableCount = computed(() => this.diffs().filter((d) => d.auto_fixable).length);
  manualCount = computed(() => this.diffs().length - this.autoFixableCount());

  // Auto-fixable diffs first, so they aren't buried under a long list of
  // manual-review-only findings (which, depending on the repo, can be all of them).
  sortedDiffs = computed(() =>
    [...this.diffs()].sort((a, b) => Number(b.auto_fixable) - Number(a.auto_fixable)),
  );

  // UI-only review state, keyed by file:line:rule_id. Nothing here is ever
  // written back to the repo - there's no apply step yet (by design: see
  // CLAUDE.md's "no code change without human approval, and only to an
  // isolated branch" rule - that branch/apply flow doesn't exist yet).
  private reviewState = signal<Record<string, ReviewState>>({});

  // Memoize per-diff line rows so the LCS diff isn't recomputed every CD cycle.
  private rowsCache = new Map<string, DiffRow[]>();

  keyOf(d: DiffSuggestion): string {
    return `${d.file}:${d.line}:${d.rule_id}`;
  }

  stateOf(d: DiffSuggestion): ReviewState {
    return this.reviewState()[this.keyOf(d)] ?? 'pending';
  }

  accept(d: DiffSuggestion): void {
    this.reviewState.update((s) => ({ ...s, [this.keyOf(d)]: 'accepted' }));
  }

  reject(d: DiffSuggestion): void {
    this.reviewState.update((s) => ({ ...s, [this.keyOf(d)]: 'rejected' }));
  }

  rowsOf(d: DiffSuggestion): DiffRow[] {
    const key = this.keyOf(d);
    let rows = this.rowsCache.get(key);
    if (!rows) {
      rows = diffLines(d.before, d.after ?? d.before);
      this.rowsCache.set(key, rows);
    }
    return rows;
  }

  // "before" is shown as a plain removed block when there's no auto-fix
  // (nothing to diff against yet) - these are manual-review findings.
  beforeLines(d: DiffSuggestion): string[] {
    return d.before.split('\n');
  }
}
