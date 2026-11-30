---
title: Upgrade one major version at a time
rule_id: general
since: 2
source: https://angular.dev/update-guide
---
Angular supports updating one major version at a time with ng update @angular/core@N @angular/cli@N, running the automatic migrations for each step before moving on. Each major also raises the minimum TypeScript, Node.js and RxJS versions, so dependency blockers should be cleared before code changes. Skipping majors skips their migrations, which is why a multi-major jump carries more risk than the number of findings alone suggests.
