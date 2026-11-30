---
title: TestBed.get replaced by TestBed.inject
rule_id: ng-testbed-get
since: 9
source: https://angular.dev/reference/migrations
---
TestBed.get was deprecated in Angular 9 because it returns any, which hides type errors in tests. TestBed.inject(Token) returns the token's real type. The replacement is mechanical for class tokens. For InjectionToken or abstract-class tokens the stricter typing can surface previously hidden mismatches in tests, so a changed spec may need a cast or a corrected mock.
