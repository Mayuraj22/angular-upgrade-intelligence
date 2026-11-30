---
title: Removed rxjs-compat and patch-style imports
rule_id: rx-deep-imports
since: 6
source: https://rxjs.dev/6-to-7-change-summary
---
Imports such as rxjs/Rx, rxjs/add/operator/map or rxjs/operator/map belong to the RxJS 5 patch-operator style. They only worked in RxJS 6 through the rxjs-compat package, which does not exist for RxJS 7. Each usage must move to pipeable operators imported from rxjs/operators (or directly from rxjs since 7.2) and chained with .pipe(); patched prototype calls like obs.map(...) must be rewritten as obs.pipe(map(...)).
