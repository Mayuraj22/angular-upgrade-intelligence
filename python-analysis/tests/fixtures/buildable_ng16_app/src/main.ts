import { Component, importProvidersFrom } from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';
import { SharedModule } from './shared.module';

@Component({
  selector: 'app-root',
  standalone: true,
  template: '<h1>AUI sandbox fixture</h1>',
})
class AppComponent {}

bootstrapApplication(AppComponent, {
  providers: [importProvidersFrom(SharedModule.forRoot())],
});
