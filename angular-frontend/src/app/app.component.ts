import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AnalysisService } from './features/analyze/analysis.service';
import { AnalysisResult } from './features/analyze/analyze.models';
import { HistoryEntry, HistoryService } from './features/analyze/history.service';
import { ReadinessReportComponent } from './features/analyze/readiness-report/readiness-report.component';
import { RoadmapComponent } from './features/analyze/roadmap/roadmap.component';
import { DiffReviewComponent } from './features/analyze/diff-review/diff-review.component';
import { UpgradeRunComponent } from './features/analyze/upgrade-run/upgrade-run.component';

type LoadState = 'idle' | 'loading' | 'error' | 'success';
type Tab = 'report' | 'roadmap' | 'diffs' | 'upgrade';
type InputMode = 'url' | 'zip';

const PROGRESS_MESSAGES = [
  'Fetching repository…',
  'Detecting Angular/TypeScript/RxJS versions…',
  'Scanning for deprecated APIs…',
  'Checking dependency compatibility…',
  'Building the migration roadmap…',
];

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [FormsModule, ReadinessReportComponent, RoadmapComponent, DiffReviewComponent, UpgradeRunComponent],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css',
})
export class AppComponent {
  private analysisService = inject(AnalysisService);
  private historyService = inject(HistoryService);

  inputMode = signal<InputMode>('url');
  repoUrl = signal('https://github.com/bezkoder/angular-13-crud-example');
  selectedFile = signal<File | null>(null);
  targetMajor = signal(18);

  state = signal<LoadState>('idle');
  errorMessage = signal<string | null>(null);
  result = signal<AnalysisResult | null>(null);
  // Only GitHub URL analyses can be verified: ZIP uploads aren't kept server-side.
  resultRepoUrl = signal<string | null>(null);
  activeTab = signal<Tab>('report');
  progressMessage = signal(PROGRESS_MESSAGES[0]);

  history = this.historyService.entries;

  readonly targetOptions = [14, 15, 16, 17, 18, 19, 20];

  private progressTimer?: ReturnType<typeof setInterval>;

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.selectedFile.set(input.files?.[0] ?? null);
  }

  runAnalysis(): void {
    const target = this.targetMajor();
    const mode = this.inputMode();

    if (mode === 'url' && !this.repoUrl().trim()) return;
    if (mode === 'zip' && !this.selectedFile()) return;

    this.state.set('loading');
    this.errorMessage.set(null);
    this.result.set(null);
    this.activeTab.set('report');
    this.startProgressCycle();

    const label = mode === 'url' ? this.repoUrl().trim() : this.selectedFile()!.name;
    const request$ =
      mode === 'url'
        ? this.analysisService.analyze(label, target)
        : this.analysisService.analyzeZip(this.selectedFile()!, target);

    request$.subscribe({
      next: (res) => {
        this.result.set(res.result);
        this.resultRepoUrl.set(mode === 'url' ? label : null);
        this.state.set('success');
        this.stopProgressCycle();
        this.historyService.add(label, target, res.result);
      },
      error: (err) => {
        this.errorMessage.set(
          err?.error?.detail ?? 'Analysis failed. Check the input and that the API is running.',
        );
        this.state.set('error');
        this.stopProgressCycle();
      },
    });
  }

  viewHistoryEntry(entry: HistoryEntry): void {
    this.result.set(entry.result);
    this.resultRepoUrl.set(entry.label.startsWith('https://github.com/') ? entry.label : null);
    this.state.set('success');
    this.activeTab.set('report');
  }

  private startProgressCycle(): void {
    let i = 0;
    this.progressMessage.set(PROGRESS_MESSAGES[0]);
    this.progressTimer = setInterval(() => {
      i = Math.min(i + 1, PROGRESS_MESSAGES.length - 1);
      this.progressMessage.set(PROGRESS_MESSAGES[i]);
    }, 1500);
  }

  private stopProgressCycle(): void {
    clearInterval(this.progressTimer);
  }
}
