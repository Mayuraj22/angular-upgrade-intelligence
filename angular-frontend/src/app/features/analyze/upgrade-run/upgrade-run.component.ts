import { Component, DestroyRef, OnInit, computed, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { switchMap, takeWhile, timer } from 'rxjs';
import {
  UpgradeHop,
  UpgradeJob,
  UpgradeReport,
  UpgradeStep,
  UpgradeStepName,
  UpgradeVerdict,
  VerifyStepStatus,
} from '../analyze.models';
import { AnalysisService } from '../analysis.service';

const POLL_MS = 2000;

const STEP_LABELS: Record<UpgradeStepName, string> = {
  install: 'Install dependencies (install scripts disabled)',
  baseline: 'Build the project as it is today',
  baseline_test: 'Run unit tests as the project is today',
  update: 'ng update',
  build: 'Build',
  test: 'Run unit tests',
};

// A failed step is shown as a warning, not an error, when it is not the upgrade's fault.
type StepView = VerifyStepStatus | 'warned';

const STATUS_ICONS: Record<StepView, string> = {
  pending: '○',
  running: '◌',
  passed: '✓',
  failed: '✗',
  skipped: '–',
  warned: '⚠',
};

const GOOD_VERDICTS: UpgradeVerdict[] = ['upgraded'];
const BAD_VERDICTS: UpgradeVerdict[] = ['stopped', 'tests_failed', 'install_failed'];

@Component({
  selector: 'app-upgrade-run',
  standalone: true,
  templateUrl: './upgrade-run.component.html',
  styleUrl: './upgrade-run.component.css',
})
export class UpgradeRunComponent implements OnInit {
  private analysis = inject(AnalysisService);
  private destroyRef = inject(DestroyRef);

  repoUrl = input<string | null>(null);
  currentMajor = input.required<number>();
  targetMajor = input.required<number>();

  job = signal<UpgradeJob | null>(null);
  error = signal<string | null>(null);

  readonly stepLabels = STEP_LABELS;
  readonly statusIcons = STATUS_ICONS;

  running = computed(() => {
    const status = this.job()?.status;
    return status === 'queued' || status === 'running';
  });

  canRun = computed(() => !!this.repoUrl() && !this.running());

  // The job id is kept per repo and target, so a reload or a visit to another tab
  // picks the run up again instead of losing it (or starting a second one).
  private get storageKey(): string {
    return `aui-upgrade-job:${this.repoUrl()}|${this.targetMajor()}`;
  }

  ngOnInit(): void {
    const savedJobId = this.repoUrl() ? localStorage.getItem(this.storageKey) : null;
    if (savedJobId) this.watch(savedJobId);
  }

  run(): void {
    this.error.set(null);
    this.job.set(null);

    this.analysis.startUpgrade(this.repoUrl()!, this.targetMajor()).subscribe({
      next: ({ job_id }) => {
        localStorage.setItem(this.storageKey, job_id);
        this.watch(job_id);
      },
      error: (err: HttpErrorResponse) => this.showError(err),
    });
  }

  private watch(jobId: string): void {
    timer(0, POLL_MS)
      .pipe(
        switchMap(() => this.analysis.getUpgradeJob(jobId)),
        takeWhile((job) => job.status === 'queued' || job.status === 'running', true),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (job) => this.job.set(job),
        error: (err: HttpErrorResponse) => {
          if (err.status === 404) {
            localStorage.removeItem(this.storageKey); // the server forgot it (restart or expired)
          } else {
            this.showError(err);
          }
        },
      });
  }

  private showError(err: HttpErrorResponse): void {
    this.error.set(
      err.status === 0 ? 'Could not reach the analysis server.' : (err.error?.detail ?? 'The upgrade run failed.'),
    );
  }

  waitingText(ahead: number | undefined): string {
    if (!ahead) return 'Waiting for a free sandbox…';
    return `Waiting for a free sandbox: ${ahead === 1 ? '1 run is' : `${ahead} runs are`} ahead of yours.`;
  }

  // Unit tests that already failed before the upgrade are a warning, not something the upgrade broke.
  stepStatus(report: UpgradeReport, step: UpgradeStep): StepView {
    const alreadyFailing =
      step.name === 'baseline_test' || (step.name === 'test' && report.tests_passed_before === false);
    return step.status === 'failed' && alreadyFailing ? 'warned' : step.status;
  }

  stepLabel(report: UpgradeReport, step: UpgradeStep): string {
    if (this.stepStatus(report, step) !== 'warned') return STEP_LABELS[step.name];
    return step.name === 'baseline_test'
      ? `Unit tests already fail on Angular ${report.start_major} (not caused by the upgrade)`
      : 'Unit tests still fail, as they did before the upgrade';
  }

  hopStatus(report: UpgradeReport, hop: UpgradeHop): StepView {
    const states = hop.steps.map((s) => this.stepStatus(report, s));
    if (states.includes('failed')) return 'failed';
    if (states.every((s) => s === 'passed' || s === 'skipped' || s === 'warned')) {
      return states.includes('passed') || states.includes('warned') ? 'passed' : 'skipped';
    }
    return states.includes('running') || states.includes('passed') ? 'running' : 'pending';
  }

  verdictTone(verdict: UpgradeVerdict): 'good' | 'bad' | 'neutral' | 'warn' {
    if (verdict === 'tests_already_failing') return 'warn';
    if (GOOD_VERDICTS.includes(verdict)) return 'good';
    if (BAD_VERDICTS.includes(verdict)) return 'bad';
    return 'neutral';
  }

  downloadPatch(patch: string): void {
    const url = URL.createObjectURL(new Blob([patch], { type: 'text/plain' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'angular-upgrade.patch';
    link.click();
    URL.revokeObjectURL(url);
  }
}
