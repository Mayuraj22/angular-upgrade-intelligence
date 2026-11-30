import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { AnalyzeResponse } from './analyze.models';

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
}
