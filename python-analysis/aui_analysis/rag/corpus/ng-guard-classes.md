---
title: Functional router guards
rule_id: ng-guard-classes
since: 15
source: https://angular.dev/guide/routing
---
Angular 14.2 introduced functional guards (CanActivateFn and related types) and v15.2 briefly deprecated the class-based guard interfaces. That deprecation was later reverted, so class guards still work; functional guards are the recommended style rather than a hard requirement. Existing class guards can be bridged with helpers such as mapToCanActivate, so this is a modernization task with low breakage risk, not an upgrade blocker.
