import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { AnalyzeResponse, ChangeRef, Explanation, Finding, UpgradeJob, VerifyJob } from './analyze.models';

const API_BASE = 'http://localhost:8000';

@Injectable({ providedIn: 'root' })
export class AnalysisService {
  private http = inject(HttpClient);

  analyze(repoUrl: string, targetMajor: number): Observable<AnalyzeResponse> {
    return this.http.post<AnalyzeResponse>(`${API_BASE}/analyze`, {
      repo_url: repoUrl,
      target_major: targetMajor,
    });
  }

  analyzeZip(file: File, targetMajor: number): Observable<AnalyzeResponse> {
    const form = new FormData();
    form.append('file', file);
    form.append('target_major', String(targetMajor));
    return this.http.post<AnalyzeResponse>(`${API_BASE}/analyze-zip`, form);
  }

  startVerify(repoUrl: string, targetMajor: number, approved: ChangeRef[]): Observable<{ job_id: string }> {
    return this.http.post<{ job_id: string }>(`${API_BASE}/verify`, {
      repo_url: repoUrl,
      target_major: targetMajor,
      approved,
    });
  }

  getVerifyJob(jobId: string): Observable<VerifyJob> {
    return this.http.get<VerifyJob>(`${API_BASE}/verify/${jobId}`);
  }

  startUpgrade(repoUrl: string, targetMajor: number): Observable<{ job_id: string }> {
    return this.http.post<{ job_id: string }>(`${API_BASE}/upgrade`, {
      repo_url: repoUrl,
      target_major: targetMajor,
    });
  }

  getUpgradeJob(jobId: string): Observable<UpgradeJob> {
    return this.http.get<UpgradeJob>(`${API_BASE}/upgrade/${jobId}`);
  }

  explain(finding: Finding, targetMajor: number): Observable<Explanation> {
    const { rule_id, title, severity, snippet, introduced_in } = finding;
    return this.http.post<Explanation>(`${API_BASE}/explain`, {
      finding: { rule_id, title, severity, snippet, introduced_in },
      target_major: targetMajor,
    });
  }
}
