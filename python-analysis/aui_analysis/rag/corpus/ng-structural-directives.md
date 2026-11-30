---
title: Built-in control flow replaces *ngIf, *ngFor and *ngSwitch
rule_id: ng-structural-directives
since: 17
source: https://angular.dev/reference/migrations/control-flow
---
Angular 17 added built-in template control flow (@if, @for, @switch), stable since v18; later versions deprecate the *ngIf, *ngFor and *ngSwitch directives. The schematic ng generate @angular/core:control-flow converts templates automatically. The main behavioral difference is that @for requires a track expression, so lists that relied on default identity tracking need a stable key chosen, which affects DOM reuse and performance.
