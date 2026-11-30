---
title: HttpClientModule deprecated in favor of provideHttpClient
rule_id: ng-http-module
since: 18
source: https://angular.dev/guide/http
---
Angular 18 deprecated HttpClientModule in favor of provideHttpClient(), configured in application or module providers. Existing class-based HTTP interceptors registered through the HTTP_INTERCEPTORS token keep working only if withInterceptorsFromDi() is passed to provideHttpClient(); omitting it silently disables them, which can break authentication headers or error handling. Functional interceptors are added with withInterceptors().
