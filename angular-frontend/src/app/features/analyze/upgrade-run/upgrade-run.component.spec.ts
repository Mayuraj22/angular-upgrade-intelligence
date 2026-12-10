import { TestBed, fakeAsync, tick } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { UpgradeRunComponent } from './upgrade-run.component';

const KEY = 'aui-upgrade-job:https://github.com/a/b|14';
const API = 'http://localhost:8000';

describe('UpgradeRunComponent', () => {
  let http: HttpTestingController;

  function create() {
    const fixture = TestBed.createComponent(UpgradeRunComponent);
    fixture.componentRef.setInput('repoUrl', 'https://github.com/a/b');
    fixture.componentRef.setInput('currentMajor', 13);
    fixture.componentRef.setInput('targetMajor', 14);
    fixture.detectChanges();
    return fixture;
  }

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => localStorage.clear());

  it('picks a saved run up again after a reload', fakeAsync(() => {
    localStorage.setItem(KEY, 'job1');
    const fixture = create();
    tick(0);
    http.expectOne(`${API}/upgrade/job1`).flush({ id: 'job1', status: 'done', report: null, error: null });
    expect(fixture.componentInstance.job()?.status).toBe('done');
  }));

  it('forgets a saved run the server no longer knows', fakeAsync(() => {
    localStorage.setItem(KEY, 'gone');
    create();
    tick(0);
    http.expectOne(`${API}/upgrade/gone`).flush({ detail: 'expired' }, { status: 404, statusText: 'Not Found' });
    expect(localStorage.getItem(KEY)).toBeNull();
  }));

  it('remembers the job it starts', fakeAsync(() => {
    const fixture = create();
    fixture.componentInstance.run();
    http.expectOne(`${API}/upgrade`).flush({ job_id: 'job2' });
    tick(0);
    http.expectOne(`${API}/upgrade/job2`).flush({ id: 'job2', status: 'done', report: null, error: null });
    expect(localStorage.getItem(KEY)).toBe('job2');
  }));

  it('writes every duration the same way', () => {
    const component = TestBed.createComponent(UpgradeRunComponent).componentInstance;
    expect(component.duration(27.5)).toBe('28s');
    expect(component.duration(60.7)).toBe('1m 1s');
    expect(component.duration(141.3)).toBe('2m 21s');
  });

  it('says how many runs are ahead while waiting', () => {
    const component = TestBed.createComponent(UpgradeRunComponent).componentInstance;
    expect(component.waitingText(0)).toBe('Waiting for a free sandbox…');
    expect(component.waitingText(1)).toBe('Waiting for a free sandbox: 1 run is ahead of yours.');
    expect(component.waitingText(3)).toBe('Waiting for a free sandbox: 3 runs are ahead of yours.');
  });
});
