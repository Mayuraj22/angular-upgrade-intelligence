import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { AnalyzeResponse, Explanation, Finding } from './analyze.models';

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

  explain(finding: Finding, targetMajor: number): Observable<Explanation> {
    const { rule_id, title, severity, snippet, introduced_in } = finding;
    return this.http.post<Explanation>(`${API_BASE}/explain`, {
      finding: { rule_id, title, severity, snippet, introduced_in },
      target_major: targetMajor,
    });
  }
}
