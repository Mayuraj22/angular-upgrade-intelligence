import { Component, computed, input } from '@angular/core';
import { UpperCasePipe } from '@angular/common';
import { AnalysisResult, Finding, Severity } from '../analyze.models';

@Component({
  selector: 'app-readiness-report',
  standalone: true,
  imports: [UpperCasePipe],
  templateUrl: './readiness-report.component.html',
  styleUrl: './readiness-report.component.css',
})
export class ReadinessReportComponent {
  result = input.required<AnalysisResult>();

  riskPercent = computed(() => this.result().risk.score);

  findingsBySeverity = computed(() => {
    const groups: Record<Severity, Finding[]> = { breaking: [], deprecated: [] };
    for (const f of this.result().findings) {
      groups[f.severity].push(f);
    }
    return groups;
  });

  dependencyIssuesSorted = computed(() => {
    const order = { blocker: 0, warning: 1, info: 2 };
    return [...this.result().dependency_issues].sort(
      (a, b) => order[a.severity] - order[b.severity],
    );
  });
}
