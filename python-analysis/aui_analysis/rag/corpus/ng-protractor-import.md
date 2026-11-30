---
title: Protractor end of life
rule_id: ng-protractor-import
since: 12
source: https://angular.dev/tools/cli/end-to-end
---
Protractor was deprecated by the Angular team and reached end of life in 2023. Since Angular 12 new projects no longer include an e2e setup, and Protractor's dependencies do not track new Angular or Node versions. Upgrading Angular does not migrate Protractor tests; teams move them to a maintained runner such as Playwright, Cypress or WebdriverIO, which plug into ng e2e through community builders.
