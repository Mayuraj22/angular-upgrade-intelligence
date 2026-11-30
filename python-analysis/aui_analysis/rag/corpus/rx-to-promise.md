---
title: toPromise replaced by firstValueFrom and lastValueFrom
rule_id: rx-to-promise
since: 7
source: https://rxjs.dev/deprecations/to-promise
---
RxJS 7 deprecated Observable.toPromise() and plans to remove it in v8. The replacements are lastValueFrom(obs), which matches toPromise's "wait for completion" behavior, and firstValueFrom(obs), which resolves on the first emission. One behavior change matters: toPromise resolves with undefined when the observable completes without emitting, while lastValueFrom and firstValueFrom reject with EmptyError unless a defaultValue is passed in the config argument. Code that awaited an empty stream must handle that.
