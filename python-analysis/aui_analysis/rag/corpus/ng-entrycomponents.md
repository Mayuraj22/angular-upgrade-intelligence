---
title: entryComponents is unnecessary under Ivy
rule_id: ng-entrycomponents
since: 9
source: https://angular.dev/reference/migrations
---
Under the Ivy compiler (the default since Angular 9) any component can be created dynamically without being listed in entryComponents. The option was deprecated in v9 and later dropped from the NgModule and Component metadata types, so leftover entries become dead configuration and eventually a type error. The fix is to delete the entryComponents property; nothing else needs to change because Ivy resolves components on demand.
