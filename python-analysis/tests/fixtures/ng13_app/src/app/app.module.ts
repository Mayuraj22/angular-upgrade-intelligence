import { NgModule } from '@angular/core';
import { HttpClientModule } from '@angular/common/http';
// entryComponents: [Ignored]  <- comment, must not match
@NgModule({
  imports: [HttpClientModule],
  entryComponents: [DialogComponent],
})
export class AppModule {}
