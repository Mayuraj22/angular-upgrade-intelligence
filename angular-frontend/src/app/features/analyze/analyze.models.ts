export interface DetectedVersions {
  angular: string | null;
  typescript: string | null;
  rxjs: string | null;
  zone_js: string | null;
  angular_cli: string | null;
  is_standard_cli_app: boolean;
  is_nx: boolean;
  notes: string[];
}

export type Severity = 'breaking' | 'deprecated' | 'recommended';

export interface Finding {
  rule_id: string;
  title: string;
  severity: Severity;
  file: string;
  line: number;
  snippet: string;
  introduced_in: number;
  codemod: string | null;
  source: string;
}

export type DepSeverity = 'blocker' | 'warning' | 'info';

export interface DependencyIssue {
  package: string;
  severity: DepSeverity;
  message: string;
  current: string | null;
  required: string | null;
}

export type RiskLevel = 'low' | 'medium' | 'high';

export interface RiskReport {
  score: number;
  level: RiskLevel;
  breakdown: {
    breaking_findings: number;
    deprecated_findings: number;
    dependency_blockers: number;
    dependency_warnings: number;
    major_version_jumps: number;
  };
  weights: Record<string, number>;
}

export type RoadmapKind = 'dependency' | 'breaking' | 'deprecated' | 'recommended';

export interface RoadmapStep {
  order: number;
  kind: RoadmapKind;
  id: string;
  title: string;
  file_count: number;
  occurrence_count: number;
  effort: 'small' | 'medium' | 'large';
  codemod: string | null;
  source: string | null;
}

export interface DiffSuggestion {
  rule_id: string;
  file: string;
  line: number;
  auto_fixable: boolean;
  before: string;
  after: string | null;
  note: string | null;
  source: string;
  required_by?: string | null;
}

export interface AnalysisResult {
  versions: DetectedVersions;
  current_major: number;
  target_major: number;
  in_mvp_scope: boolean;
  risk: RiskReport;
  dependency_issues: DependencyIssue[];
  findings: Finding[];
  roadmap: RoadmapStep[];
  diffs: DiffSuggestion[];
}

export interface Citation {
  id: string;
  title: string;
  source: string;
}

export interface Explanation {
  grounded: boolean;
  explanation: string;
  migration_hint: string;
  citations: Citation[];
}

export type VerifyStepName = 'install' | 'baseline' | 'build' | 'test';
export type VerifyStepStatus = 'pending' | 'running' | 'passed' | 'failed' | 'skipped';
export type VerifyVerdict =
  | 'passed'
  | 'fixed_build'
  | 'broke_build'
  | 'tests_failed'
  | 'inconclusive'
  | 'install_failed'
  | 'nothing_to_apply';

export interface VerifyStep {
  name: VerifyStepName;
  status: VerifyStepStatus;
  seconds: number;
  log_tail: string;
}

export interface ChangeRef {
  rule_id: string;
  file: string;
  line: number;
}

export interface VerifyReport {
  steps: VerifyStep[];
  applied: ChangeRef[];
  skipped: (ChangeRef & { reason: string })[];
  verdict: VerifyVerdict | null;
  message: string | null;
}

export interface VerifyJob {
  id: string;
  status: 'queued' | 'running' | 'done' | 'error';
  report: VerifyReport | null;
  error: string | null;
}

export type UpgradeStepName = 'install' | 'baseline' | 'baseline_test' | 'update' | 'build' | 'test';
export type UpgradeVerdict =
  | 'upgraded'
  | 'stopped'
  | 'tests_failed'
  | 'tests_already_failing'
  | 'baseline_failed'
  | 'install_failed';

export interface UpgradeStep {
  name: UpgradeStepName;
  status: VerifyStepStatus;
  seconds: number;
  log_tail: string;
}

export interface UpgradeHop {
  from_major: number;
  to_major: number;
  steps: UpgradeStep[];
}

export interface UpgradeReport {
  start_major: number;
  target_major: number;
  reached_major: number;
  setup: UpgradeStep[];
  hops: UpgradeHop[];
  failed: { from: number; to: number; step: UpgradeStepName } | null;
  tests_passed_before: boolean | null;
  verdict: UpgradeVerdict | null;
  message: string | null;
  patch: string | null;
  patch_files: string[];
}

export interface UpgradeJob {
  id: string;
  status: 'queued' | 'running' | 'done' | 'error';
  ahead?: number; // while queued: how many runs must finish first
  report: UpgradeReport | null;
  error: string | null;
}

export interface AnalyzeResponse {
  repo_url: string;
  result: AnalysisResult;
}
