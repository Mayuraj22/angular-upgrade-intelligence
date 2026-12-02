import { Component, computed, inject, input, signal } from '@angular/core';
import { NgTemplateOutlet, UpperCasePipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { AnalysisResult, Explanation, Finding, Severity } from '../analyze.models';
import { AnalysisService } from '../analysis.service';

export interface FileFindings {
  file: string;
  findings: Finding[];
}

/** All occurrences of one rule, shown as a single card. */
export interface RuleGroup {
  ruleId: string;
  title: string;
  codemod: string | null;
  source: string;
  introducedIn: number;
  count: number;
  files: FileFindings[];
  example: Finding;
}

interface ExplainState {
  status: 'loading' | 'done' | 'error';
  data?: Explanation;
  message?: string;
}

@Component({
  selector: 'app-readiness-report',
  standalone: true,
  imports: [UpperCasePipe, NgTemplateOutlet],
  templateUrl: './readiness-report.component.html',
  styleUrl: './readiness-report.component.css',
})
export class ReadinessReportComponent {
  private analysis = inject(AnalysisService);

  result = input.required<AnalysisResult>();

  readonly severities: Severity[] = ['breaking', 'deprecated', 'recommended'];

  readonly severityTitles: Record<Severity, string> = {
    breaking: 'Breaking changes',
    deprecated: 'Deprecated usages',
    recommended: 'Recommended (optional, no upgrade risk)',
  };

  // Keyed by rule id: one explanation covers every occurrence of a rule.
  explanations = signal<Record<string, ExplainState>>({});

  riskPercent = computed(() => this.result().risk.score);

  groupsBySeverity = computed(() => {
    const groups: Record<Severity, RuleGroup[]> = { breaking: [], deprecated: [], recommended: [] };
    for (const severity of this.severities) {
      const findings = this.result().findings.filter((f) => f.severity === severity);
      groups[severity] = groupByRule(findings);
    }
    return groups;
  });

  findingCount(severity: Severity): number {
    return this.groupsBySeverity()[severity].reduce((sum, g) => sum + g.count, 0);
  }

  dependencyIssuesSorted = computed(() => {
    const order = { blocker: 0, warning: 1, info: 2 };
    return [...this.result().dependency_issues].sort(
      (a, b) => order[a.severity] - order[b.severity],
    );
  });

  explain(group: RuleGroup): void {
    const key = group.ruleId;
    this.setExplanation(key, { status: 'loading' });
    this.analysis.explain(group.example, this.result().target_major).subscribe({
      next: (data) => this.setExplanation(key, { status: 'done', data }),
      error: (err: HttpErrorResponse) =>
        this.setExplanation(key, { status: 'error', message: this.errorMessage(err) }),
    });
  }

  private setExplanation(key: string, state: ExplainState): void {
    this.explanations.update((all) => ({ ...all, [key]: state }));
  }

  private errorMessage(err: HttpErrorResponse): string {
    if (err.status === 0) {
      return 'Could not reach the analysis server.';
    }
    return err.error?.detail ?? 'Could not generate an explanation.';
  }
}

/** Most frequent rule first; within a rule, files and lines in order. */
function groupByRule(findings: Finding[]): RuleGroup[] {
  const byRule = new Map<string, Finding[]>();
  for (const f of findings) {
    byRule.set(f.rule_id, [...(byRule.get(f.rule_id) ?? []), f]);
  }

  const groups: RuleGroup[] = [];
  for (const [ruleId, items] of byRule) {
    const byFile = new Map<string, Finding[]>();
    for (const f of items) {
      byFile.set(f.file, [...(byFile.get(f.file) ?? []), f]);
    }
    const first = items[0];
    groups.push({
      ruleId,
      title: first.title,
      codemod: first.codemod,
      source: first.source,
      introducedIn: first.introduced_in,
      count: items.length,
      files: [...byFile].map(([file, list]) => ({
        file,
        findings: list.sort((a, b) => a.line - b.line),
      })),
      example: first,
    });
  }
  return groups.sort((a, b) => b.count - a.count || a.title.localeCompare(b.title));
}
