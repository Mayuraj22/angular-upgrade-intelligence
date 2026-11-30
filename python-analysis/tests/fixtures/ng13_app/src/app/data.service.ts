import 'rxjs/add/operator/map';
export class DataService {
  load() { return this.http.get('/x').toPromise(); }
}
