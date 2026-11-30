---
title: Shadow-piercing /deep/ and >>> combinators
rule_id: ng-deep-combinator
since: 15
source: https://angular.dev/guide/components/styling
---
The /deep/ and >>> combinators were dropped by browsers and are not supported by modern CSS tooling. In Angular's emulated view encapsulation the remaining escape hatch is ::ng-deep, which is itself deprecated but still supported. Replacing the combinator with a descendant selector keeps the selector valid, but styles that relied on piercing a child component's encapsulation will stop applying; those need ::ng-deep, a global stylesheet, or CSS custom properties exposed by the child.
