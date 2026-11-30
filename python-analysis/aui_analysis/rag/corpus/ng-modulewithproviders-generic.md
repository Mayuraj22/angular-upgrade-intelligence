---
title: ModuleWithProviders requires a type argument
rule_id: ng-modulewithproviders-generic
since: 10
source: https://angular.dev/reference/migrations
---
Since Angular 10, ModuleWithProviders must be written with a generic argument naming the NgModule it returns, for example forRoot(): ModuleWithProviders<SharedModule>. Without it the compiler cannot type the returned module and the build fails. ng update runs a migration that adds the argument to code inside the project, but it cannot fix third-party libraries; an outdated library that still returns a bare ModuleWithProviders must be upgraded.
