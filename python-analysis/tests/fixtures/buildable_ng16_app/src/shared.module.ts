import { ModuleWithProviders, NgModule } from '@angular/core';

// Deliberately pre-Angular-10 style: no type argument, so this does not
// compile on Angular 16. The ModuleWithProviders codemod should fix it.
@NgModule({})
export class SharedModule {
  static forRoot(): ModuleWithProviders {
    return { ngModule: SharedModule };
  }
}
