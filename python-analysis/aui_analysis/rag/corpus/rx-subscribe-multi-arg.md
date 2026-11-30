---
title: subscribe with multiple callbacks
rule_id: rx-subscribe-multi-arg
since: 7
source: https://rxjs.dev/deprecations/subscribe-arguments
---
Passing separate next, error and complete callbacks to subscribe() is deprecated in favor of a single observer object: subscribe({ next, error, complete }). Passing only a next callback is still fine. The rewrite is behavior-preserving; the deprecation exists because positional callbacks, especially with null placeholders, were easy to misorder.
