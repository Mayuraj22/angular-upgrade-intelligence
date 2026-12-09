import { Component, DestroyRef, computed, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { switchMap, takeWhile, timer } from 'rxjs';
import {
  UpgradeHop,
  UpgradeJob,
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

const STATUS_ICONS: Record<VerifyStepStatus, string> = {
  pending: '○',
  running: '◌',
  passed: '✓',
  failed: '✗',
  skipped: '–',
};

const GOOD_VERDICTS: UpgradeVerdict[] = ['upgraded'];
const BAD_VERDICTS: UpgradeVerdict[] = ['stopped', 'tests_failed', 'install_failed'];

@Component({
  selector: 'app-upgrade-run',
  standalone: true,
  templateUrl: './upgrade-run.component.html',
  styleUrl: './upgrade-run.component.css',
})
export class UpgradeRunComponent {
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

  run(): void {
    this.error.set(null);
    this.job.set(null);

    this.analysis
      .startUpgrade(this.repoUrl()!, this.targetMajor())
      .pipe(
        switchMap(({ job_id }) => timer(0, POLL_MS).pipe(switchMap(() => this.analysis.getUpgradeJob(job_id)))),
        takeWhile((job) => job.status === 'queued' || job.status === 'running', true),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (job) => this.job.set(job),
        error: (err: HttpErrorResponse) =>
          this.error.set(
            err.status === 0 ? 'Could not reach the analysis server.' : (err.error?.detail ?? 'The upgrade run failed.'),
          ),
      });
  }

  hopStatus(hop: UpgradeHop): VerifyStepStatus {
    const states = hop.steps.map((s) => s.status);
    if (states.includes('failed')) return 'failed';
    if (states.every((s) => s === 'passed' || s === 'skipped')) {
      return states.includes('passed') ? 'passed' : 'skipped';
    }
    return states.includes('running') || states.includes('passed') ? 'running' : 'pending';
  }

  verdictTone(verdict: UpgradeVerdict): 'good' | 'bad' | 'neutral' {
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
