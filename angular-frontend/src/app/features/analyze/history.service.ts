import { Injectable, signal } from '@angular/core';
import { AnalysisResult } from './analyze.models';

export interface HistoryEntry {
  id: string;
  label: string;
  targetMajor: number;
  score: number;
  level: string;
  timestamp: number;
  result: AnalysisResult;
}

const STORAGE_KEY = 'aui-history';
const MAX_ENTRIES = 10;

@Injectable({ providedIn: 'root' })
export class HistoryService {
  entries = signal<HistoryEntry[]>(this.load());

  private load(): HistoryEntry[] {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      return raw ? (JSON.parse(raw) as HistoryEntry[]) : [];
    } catch {
      return [];
    }
  }

  private persist(entries: HistoryEntry[]): void {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(entries));
    } catch {
      // Best-effort only - a full/unavailable localStorage shouldn't break analysis.
    }
  }

  add(label: string, targetMajor: number, result: AnalysisResult): void {
    const entry: HistoryEntry = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      label,
      targetMajor,
      score: result.risk.score,
      level: result.risk.level,
      timestamp: Date.now(),
      result,
    };
    // A newer analysis of the same repo and target replaces the older one.
    const others = this.entries().filter((e) => e.label !== label || e.targetMajor !== targetMajor);
    const next = [entry, ...others].slice(0, MAX_ENTRIES);
    this.entries.set(next);
    this.persist(next);
  }

  clear(): void {
    this.entries.set([]);
    this.persist([]);
  }
}
